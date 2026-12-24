"""End-to-end flows over HTTP. Each test names the pattern(s) it exercises."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
import time

import pytest

from tests.conftest import PAYMENTS
from app import database
from app.models.booking_builder import BookingBuilder
from app.models.errors import NoAvailabilityError
from app.models.facade import HotelBookingFacade
from app.models.observers import build_default_event_bus
from app.models.repositories import RoomRepository

API = "/api/v1"


def create(client, payload):
    r = client.post(f"{API}/bookings", json=payload)
    assert r.status_code == 201, r.text
    return r.json()["booking"]


@pytest.mark.parametrize("method", ["cash_on_delivery", "card", "online"])
def test_full_lifecycle_for_each_payment_method(client, booking_payload, method):
    """[Strategy x3] + [State] PENDING->CONFIRMED->CHECKED_IN->CHECKED_OUT + [Observer] events + [Facade]."""
    b = create(client, booking_payload())
    bid = b["id"]
    assert b["state"] == "PENDING" and b["payment"]["status"] == "UNPAID"
    assert b["pricing"]["total"] == round((3 * 12000 + 3 * 1200) * 1.10, 2)

    r = client.post(f"{API}/bookings/{bid}/payments", json=PAYMENTS[method]).json()
    assert r["booking"]["state"] == "CONFIRMED"
    if method == "cash_on_delivery":
        assert r["booking"]["payment"]["status"] == "PENDING_COLLECTION"
        assert r["events_published"] == ["booking_confirmed"]     # no money moved yet
    else:
        assert r["booking"]["payment"]["status"] == "PAID"
        assert r["events_published"] == ["payment_received", "booking_confirmed"]

    # check-in is blocked until housekeeping marks the room ready ([State] guard)
    assert client.post(f"{API}/bookings/{bid}/check-in").status_code == 409
    assert client.post(f"{API}/bookings/{bid}/room-ready").json()["events_published"] == ["room_ready"]

    r = client.post(f"{API}/bookings/{bid}/check-in").json()
    assert r["booking"]["state"] == "CHECKED_IN"
    assert r["booking"]["payment"]["status"] == "PAID"           # COD cash settled at check-in
    if method == "cash_on_delivery":
        assert r["events_published"] == ["payment_received", "checked_in"]

    r = client.post(f"{API}/bookings/{bid}/check-out").json()
    assert r["booking"]["state"] == "CHECKED_OUT"
    assert r["booking"]["allowed_actions"] == []

    # [Observer] email + in_app got every event; SMS only the subset it subscribed to
    notes = client.get(f"{API}/bookings/{bid}/notifications").json()
    by_channel = {}
    for n in notes:
        by_channel.setdefault(n["channel"], []).append(n["event"])
    assert set(by_channel["email"]) == set(by_channel["in_app"])
    assert set(by_channel["sms"]) == {"booking_confirmed", "room_ready"}
    assert "checked_out" in by_channel["email"] and "checked_out" not in by_channel["sms"]


def test_invalid_transitions_are_rejected(client, booking_payload):
    """[State] illegal moves raise 409 and leave the booking unchanged."""
    bid = create(client, booking_payload())["id"]
    for action in ("check-in", "check-out", "room-ready"):
        assert client.post(f"{API}/bookings/{bid}/{action}").status_code == 409
    client.post(f"{API}/bookings/{bid}/payments", json=PAYMENTS["card"])
    assert client.post(f"{API}/bookings/{bid}/payments", json=PAYMENTS["card"]).status_code == 409  # already paid
    client.post(f"{API}/bookings/{bid}/room-ready")
    client.post(f"{API}/bookings/{bid}/check-in")
    assert client.post(f"{API}/bookings/{bid}/cancel").status_code == 409      # no cancel after check-in
    assert client.get(f"{API}/bookings/{bid}").json()["state"] == "CHECKED_IN"


def test_cancel_pending_and_confirmed_with_refund(client, booking_payload):
    """[State] cancellation from PENDING / CONFIRMED + [Strategy] refund + [Observer] cancelled event."""
    pending = create(client, booking_payload())["id"]
    r = client.post(f"{API}/bookings/{pending}/cancel").json()
    assert r["booking"]["state"] == "CANCELLED" and r["booking"]["payment"]["status"] == "UNPAID"

    confirmed = create(client, booking_payload())["id"]
    client.post(f"{API}/bookings/{confirmed}/payments", json=PAYMENTS["online"])
    r = client.post(f"{API}/bookings/{confirmed}/cancel").json()
    assert r["booking"]["state"] == "CANCELLED" and r["booking"]["payment"]["status"] == "REFUNDED"
    assert client.post(f"{API}/bookings/{confirmed}/cancel").status_code == 409   # terminal state
    msgs = [n["message"] for n in client.get(f"{API}/bookings/{confirmed}/notifications").json()]
    assert any("refunded" in m.lower() for m in msgs)


def test_payment_failures_do_not_change_state(client, booking_payload):
    """[Strategy] declines/validation errors leave the booking PENDING (transaction rolled back)."""
    bid = create(client, booking_payload())["id"]
    declined = dict(PAYMENTS["card"], card_number="4000 0000 0000 0002")
    assert client.post(f"{API}/bookings/{bid}/payments", json=declined).status_code == 402
    assert client.post(f"{API}/bookings/{bid}/payments", json=dict(PAYMENTS["card"], card_number="1234")).status_code == 422
    assert client.post(f"{API}/bookings/{bid}/payments", json=dict(PAYMENTS["online"], token="fail")).status_code == 402
    assert client.post(f"{API}/bookings/{bid}/payments", json=dict(PAYMENTS["online"], provider="x")).status_code == 422
    b = client.get(f"{API}/bookings/{bid}").json()
    assert b["state"] == "PENDING" and b["payment"]["status"] == "UNPAID"
    assert client.get(f"{API}/bookings/{bid}/notifications").json() == []


def test_builder_validation_and_director_package(client, booking_payload):
    """[Builder] rejects bad input; Director package adds its add-ons."""
    assert client.post(f"{API}/bookings", json=booking_payload(add_ons=["jetski"])).status_code == 422
    p = booking_payload()
    p["check_out"] = p["check_in"]
    assert client.post(f"{API}/bookings", json=p).status_code == 422
    b = create(client, booking_payload(package="honeymoon", add_ons=["breakfast"]))   # breakfast de-duplicated
    assert b["add_ons"] == ["breakfast", "spa", "late_checkout"]
    assert b["pricing"]["total"] == round((36000 + 3600 + 6000 + 2000) * 1.10, 2)


def test_availability_and_allocation(client, booking_payload):
    """[Facade] allocation: only 2 suites exist; the third booking fails, then cancelling frees one."""
    ids = [create(client, booking_payload(room_type="suite"))["id"] for _ in range(2)]
    p = booking_payload(room_type="suite")
    assert client.post(f"{API}/bookings", json=p).status_code == 409
    q = {"room_type": "suite", "check_in": p["check_in"], "check_out": p["check_out"]}
    assert client.get(f"{API}/rooms/availability", params=q).json()["available_count"] == 0
    client.post(f"{API}/bookings/{ids[0]}/cancel")
    assert client.get(f"{API}/rooms/availability", params=q).json()["available_count"] == 1
    assert client.get(f"{API}/bookings/999").status_code == 404


def test_room_lifecycle_state_is_persisted(client, booking_payload):
    """[Room State] reservation -> occupied -> needs cleaning -> available."""
    b = create(client, booking_payload())
    room_id = b["room"]["id"]

    def room_status():
        rooms = client.get(f"{API}/rooms").json()
        return next(r["status"] for r in rooms if r["id"] == room_id)

    assert room_status() == "RESERVED"
    client.post(f"{API}/bookings/{b['id']}/payments", json=PAYMENTS["card"])
    client.post(f"{API}/bookings/{b['id']}/room-ready")
    client.post(f"{API}/bookings/{b['id']}/check-in")
    assert room_status() == "OCCUPIED"

    client.post(f"{API}/bookings/{b['id']}/check-out")
    assert room_status() == "NEEDS_CLEANING"

    r = client.post(f"{API}/rooms/{room_id}/cleaned")
    assert r.status_code == 200 and r.json()["status"] == "AVAILABLE"
    assert room_status() == "AVAILABLE"


def test_checkout_publishes_housekeeping_notification(client, booking_payload):
    """[Observer] checkout creates a dedicated housekeeping update."""
    b = create(client, booking_payload())
    bid = b["id"]
    client.post(f"{API}/bookings/{bid}/payments", json=PAYMENTS["card"])
    client.post(f"{API}/bookings/{bid}/room-ready")
    client.post(f"{API}/bookings/{bid}/check-in")

    checkout = client.post(f"{API}/bookings/{bid}/check-out")
    assert checkout.status_code == 200
    assert checkout.json()["events_published"] == [
        "checked_out",
        "housekeeping_update",
    ]

    queue = client.get(f"{API}/housekeeping/notifications").json()
    assert queue
    assert queue[0]["event"] == "housekeeping_update"
    assert queue[0]["channel"] == "housekeeping"
    assert queue[0]["recipient"] == "housekeeping"


def test_weekend_pricing_is_exposed_by_api(client, booking_payload):
    """[Pricing Strategy] weekend rule is persisted and returned in the booking."""
    today = date.today()
    check_in = today + timedelta(days=(4 - today.weekday()) % 7)
    check_out = check_in + timedelta(days=2)
    b = create(client, booking_payload(
        check_in=check_in.isoformat(),
        check_out=check_out.isoformat(),
        add_ons=[],
    ))

    assert b["pricing"]["rule"] == "weekend"
    assert b["pricing"]["surcharge"] == 3600.0
    assert b["pricing"]["tax"] == 2760.0
    assert b["pricing"]["total"] == 30360.0


def test_modify_pending_booking_rebuilds_validated_draft(client, booking_payload):
    """[Facade + Builder] PATCH updates details and recalculates pricing."""
    original = create(client, booking_payload())
    update = {
        "guest": {
            "name": "Updated Guest",
            "email": "updated@example.com",
            "phone": "+923009876543",
        },
        "room_type": "suite",
        "adults": 3,
        "add_ons": ["spa"],
        "special_requests": "High floor",
    }
    r = client.patch(f"{API}/bookings/{original['id']}", json=update)
    assert r.status_code == 200, r.text
    modified = r.json()["booking"]

    assert modified["guest"]["name"] == "Updated Guest"
    assert modified["room"]["room_type"] == "suite"
    assert modified["adults"] == 3
    assert modified["add_ons"] == ["spa"]
    assert modified["special_requests"] == "High floor"
    assert modified["pricing"]["total"] > original["pricing"]["total"]
    assert modified["state"] == "PENDING"
    assert modified["payment"]["status"] == "UNPAID"


def test_modify_rejects_paid_or_invalid_booking(client, booking_payload):
    """Only PENDING bookings can be modified; invalid add-ons stay rejected."""
    pending = create(client, booking_payload())
    assert client.patch(
        f"{API}/bookings/{pending['id']}", json={"add_ons": ["jetski"]}
    ).status_code == 422

    client.post(
        f"{API}/bookings/{pending['id']}/payments",
        json=PAYMENTS["card"],
    )
    assert client.patch(
        f"{API}/bookings/{pending['id']}", json={"adults": 3}
    ).status_code == 409


def test_concurrent_bookings_cannot_double_allocate(
    client, booking_payload, monkeypatch,
):
    """BEGIN IMMEDIATE makes the availability check and allocation atomic."""
    payload = booking_payload(room_type="suite")
    create(client, payload)
    draft = (BookingBuilder()
             .for_guest(**payload["guest"])
             .room_type(payload["room_type"])
             .check_in(date.fromisoformat(payload["check_in"]))
             .check_out(date.fromisoformat(payload["check_out"]))
             .adults(payload["adults"])
             .build())
    original = RoomRepository.list_available

    def slow_available(self, *args, **kwargs):
        time.sleep(0.20)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(RoomRepository, "list_available", slow_available)

    def allocate():
        conn = database.connect()
        try:
            facade = HotelBookingFacade(conn, build_default_event_bus(conn))
            facade.create_booking(draft)
            return "created"
        except NoAvailabilityError:
            return "no_availability"
        finally:
            conn.close()

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: allocate(), range(2)))

    assert results.count("created") == 1
    assert results.count("no_availability") == 1


def test_admin_analytics_snapshot(client, booking_payload):
    """[Analytics] occupancy, revenue, and top room type come from SQLite."""
    first = create(client, booking_payload(room_type="double"))
    second = create(client, booking_payload(room_type="double"))
    client.post(
        f"{API}/bookings/{first['id']}/payments",
        json=PAYMENTS["card"],
    )

    analytics = client.get(f"{API}/analytics").json()
    assert analytics["room_count"] == 8
    assert analytics["booking_count"] == 2
    assert analytics["most_booked_room_type"] == "double"
    assert analytics["most_booked_room_count"] == 2
    assert analytics["revenue"] == first["pricing"]["total"]
    assert analytics["occupied_count"] == 0
    assert analytics["occupancy_rate"] == 0.0


def test_room_amenities_are_persisted_and_exposed(client):
    """Room amenities are stored as JSON and returned by the room API."""
    rooms = client.get(f"{API}/rooms").json()
    assert rooms
    assert rooms[0]["amenities"] == ["Wi-Fi", "Air conditioning"]


def test_room_crud_and_safe_delete(client, booking_payload):
    """Admin can create/update rooms; delete is blocked after booking history."""
    created = client.post(f"{API}/rooms", json={
        "number": "401",
        "room_type": "suite",
        "price_per_night": 30000,
        "amenities": ["Wi-Fi", "Ocean view"],
    })
    assert created.status_code == 201, created.text
    room_id = created.json()["id"]

    updated = client.patch(f"{API}/rooms/{room_id}", json={
        "price_per_night": 32500,
        "amenities": ["Wi-Fi", "Balcony"],
    })
    assert updated.status_code == 200
    assert updated.json()["price_per_night"] == 32500
    assert updated.json()["amenities"] == ["Wi-Fi", "Balcony"]

    assert client.delete(f"{API}/rooms/{room_id}").status_code == 204
    assert client.get(f"{API}/rooms").json()[-1]["number"] != "401"

    in_use = client.post(f"{API}/rooms", json={
        "number": "402",
        "room_type": "suite",
        "price_per_night": 30000,
        "amenities": [],
    }).json()
    booking = create(client, booking_payload(room_type="suite"))
    assert client.delete(f"{API}/rooms/{booking['room']['id']}").status_code == 409


def test_staff_crud(client):
    """Admin can create, update, list, and delete staff records."""
    created = client.post(f"{API}/staff", json={
        "name": "Maya Khan",
        "email": "maya@example.com",
        "role": "housekeeping",
    })
    assert created.status_code == 201, created.text
    staff_id = created.json()["id"]

    updated = client.patch(f"{API}/staff/{staff_id}", json={
        "role": "receptionist",
        "active": False,
    })
    assert updated.status_code == 200
    assert updated.json()["role"] == "receptionist"
    assert updated.json()["active"] is False

    staff = client.get(f"{API}/staff").json()
    assert any(item["id"] == staff_id for item in staff)

    assert client.delete(f"{API}/staff/{staff_id}").status_code == 204


def test_pricing_rules_can_be_configured(client, booking_payload):
    """Admin can change surcharge/tax and the next booking uses the config."""
    rules = client.get(f"{API}/pricing-rules").json()
    assert {r["rule"] for r in rules} == {
        "standard", "weekend", "peak_occupancy"
    }

    r = client.patch(f"{API}/pricing-rules/weekend", json={
        "surcharge_rate": 0.20,
        "tax_rate": 0.12,
    })
    assert r.status_code == 200
    assert r.json()["surcharge_rate"] == 0.20

    today = date.today()
    check_in = today + timedelta(days=(4 - today.weekday()) % 7)
    booking = create(client, booking_payload(
        check_in=check_in.isoformat(),
        check_out=(check_in + timedelta(days=2)).isoformat(),
        add_ons=[],
    ))
    assert booking["pricing"]["rule"] == "weekend"
    assert booking["pricing"]["surcharge"] == 4800.0
    assert booking["pricing"]["tax"] == 3456.0
    assert booking["pricing"]["total"] == 32256.0


def test_guest_request_queue_and_status_update(client, booking_payload):
    """Special requests are persisted and reception can update their status."""
    booking = create(client, booking_payload(
        special_requests="Please prepare a quiet room"
    ))
    queue = client.get(f"{API}/guest-requests").json()
    request = next(r for r in queue if r["booking_id"] == booking["id"])
    assert request["request"] == "Please prepare a quiet room"
    assert request["status"] == "OPEN"

    updated = client.patch(
        f"{API}/guest-requests/{request['id']}",
        json={"status": "IN_PROGRESS"},
    )
    assert updated.status_code == 200
    assert updated.json()["status"] == "IN_PROGRESS"


def test_housekeeping_room_assignment(client, booking_payload):
    """Admin can assign a cleaning room to a housekeeping staff member."""
    staff = client.get(f"{API}/staff").json()[0]
    booking = create(client, booking_payload())
    bid = booking["id"]
    client.post(f"{API}/bookings/{bid}/payments", json=PAYMENTS["card"])
    client.post(f"{API}/bookings/{bid}/room-ready")
    client.post(f"{API}/bookings/{bid}/check-in")
    client.post(f"{API}/bookings/{bid}/check-out")

    assigned = client.patch(
        f"{API}/rooms/{booking['room']['id']}/assign",
        json={"staff_id": staff["id"]},
    )
    assert assigned.status_code == 200
    assert assigned.json()["assigned_staff_id"] == staff["id"]

    queue = client.get(
        f"{API}/rooms/assigned/{staff['id']}"
    ).json()
    assert any(r["id"] == booking["room"]["id"] for r in queue)

    current = client.get(f"{API}/rooms/assigned/current").json()
    assert any(r["id"] == booking["room"]["id"] for r in current)


def test_role_header_guard_rejects_wrong_role(client):
    """A supplied wrong role gets 403; headerless compatibility remains."""
    denied = client.post(
        f"{API}/staff",
        headers={"X-User-Role": "guest"},
        json={"name": "Denied User", "email": "denied@example.com",
              "role": "receptionist"},
    )
    assert denied.status_code == 403

    allowed = client.post(
        f"{API}/staff",
        headers={"X-User-Role": "admin"},
        json={"name": "Allowed User", "email": "allowed@example.com",
              "role": "receptionist"},
    )
    assert allowed.status_code == 201
