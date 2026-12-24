"""
Persistence for the Model layer (plain Repository classes over sqlite3).
No design pattern from the assignment lives here; this is the data-access plumbing the
Facade composes. Booking <-> row mapping is the only non-trivial logic.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timezone
from typing import List, Optional

from app.models.booking_state import BLOCKING_STATES
from app.models.entities import Booking, Guest, GuestAccount, Room, Staff
from app.models.errors import ConflictError, NotFoundError, RoomInUseError


class GuestRepository:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def get(self, guest_id: int) -> Guest:
        r = self.conn.execute("SELECT * FROM guests WHERE id=?", (guest_id,)).fetchone()
        if not r:
            raise NotFoundError(f"Guest {guest_id} not found")
        return Guest(id=r["id"], name=r["name"], email=r["email"], phone=r["phone"])

    def get_or_create(self, name: str, email: str, phone: str) -> Guest:
        r = self.conn.execute("SELECT * FROM guests WHERE email=?", (email,)).fetchone()
        if r:
            self.conn.execute("UPDATE guests SET name=?, phone=? WHERE id=?", (name, phone, r["id"]))
            return Guest(id=r["id"], name=name, email=email, phone=phone)
        cur = self.conn.execute("INSERT INTO guests (name, email, phone) VALUES (?,?,?)", (name, email, phone))
        return Guest(id=cur.lastrowid, name=name, email=email, phone=phone)


class AccountRepository:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def create_guest(self, name: str, email: str, phone: str,
                     password_hash: str) -> GuestAccount:
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        try:
            cur = self.conn.execute(
                "INSERT INTO guest_accounts (name, email, phone, password_hash, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (name, email, phone, password_hash, now),
            )
        except sqlite3.IntegrityError:
            raise ConflictError("An account with this email already exists")
        return GuestAccount(id=cur.lastrowid, name=name, email=email, phone=phone)

    def find_guest_credentials(self, email: str):
        row = self.conn.execute(
            "SELECT * FROM guest_accounts WHERE email=?", (email,)
        ).fetchone()
        if not row:
            return None
        account = GuestAccount(
            id=row["id"], name=row["name"], email=row["email"], phone=row["phone"]
        )
        return account, row["password_hash"]

    def find_staff_credentials(self, email: str):
        return self.conn.execute(
            "SELECT * FROM staff WHERE email=?", (email,)
        ).fetchone()


class StaffRepository:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    @staticmethod
    def _map(r) -> Staff:
        return Staff(id=r["id"], name=r["name"], email=r["email"],
                     role=r["role"], active=bool(r["active"]))

    def list_all(self) -> List[Staff]:
        return [self._map(r) for r in
                self.conn.execute("SELECT * FROM staff ORDER BY name")]

    def first_by_role(self, role: str) -> Staff:
        r = self.conn.execute(
            "SELECT * FROM staff WHERE role=? AND active=1 ORDER BY id LIMIT 1",
            (role,),
        ).fetchone()
        if not r:
            raise NotFoundError(f"No active staff with role '{role}'")
        return self._map(r)

    def add(self, name: str, email: str, role: str,
            password_hash: str) -> Staff:
        try:
            cur = self.conn.execute(
                "INSERT INTO staff (name, email, role, active, password_hash) "
                "VALUES (?, ?, ?, 1, ?)",
                (name, email, role, password_hash),
            )
        except sqlite3.IntegrityError:
            raise ConflictError("A staff member with this email already exists")
        return self.get(cur.lastrowid)

    def get(self, staff_id: int) -> Staff:
        r = self.conn.execute(
            "SELECT * FROM staff WHERE id=?", (staff_id,)
        ).fetchone()
        if not r:
            raise NotFoundError(f"Staff {staff_id} not found")
        return self._map(r)

    def update(self, staff_id: int, name: str, email: str, role: str,
               active: bool) -> Staff:
        self.conn.execute(
            "UPDATE staff SET name=?, email=?, role=?, active=? WHERE id=?",
            (name, email, role, int(active), staff_id),
        )
        return self.get(staff_id)

    def delete(self, staff_id: int) -> None:
        cur = self.conn.execute("DELETE FROM staff WHERE id=?", (staff_id,))
        if cur.rowcount == 0:
            raise NotFoundError(f"Staff {staff_id} not found")


class RoomRepository:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    @staticmethod
    def _map(r) -> Room:
        return Room(id=r["id"], number=r["number"], room_type=r["room_type"],
                    price_per_night=r["price_per_night"], status=r["status"],
                    amenities=json.loads(r["amenities"]),
                    assigned_staff_id=r["assigned_staff_id"])

    def list_all(self) -> List[Room]:
        return [self._map(r) for r in self.conn.execute("SELECT * FROM rooms ORDER BY number")]

    def count_by_type(self, room_type: str) -> int:
        row = self.conn.execute(
            "SELECT COUNT(*) AS count FROM rooms WHERE room_type=?", (room_type,)
        ).fetchone()
        return row["count"]

    def get(self, room_id: int) -> Room:
        r = self.conn.execute("SELECT * FROM rooms WHERE id=?", (room_id,)).fetchone()
        if not r:
            raise NotFoundError(f"Room {room_id} not found")
        return self._map(r)

    def add(self, number: str, room_type: str, price: float,
            amenities: List[str], assigned_staff_id: Optional[int] = None) -> Room:
        cur = self.conn.execute(
            "INSERT INTO rooms (number, room_type, price_per_night, status, amenities, assigned_staff_id) "
            "VALUES (?, ?, ?, 'AVAILABLE', ?, ?)",
            (number, room_type, price, json.dumps(amenities), assigned_staff_id),
        )
        return self.get(cur.lastrowid)

    def update(self, room_id: int, number: str, room_type: str, price: float,
               amenities: List[str], assigned_staff_id: Optional[int]) -> Room:
        self.conn.execute(
            "UPDATE rooms SET number=?, room_type=?, price_per_night=?, amenities=?, "
            "assigned_staff_id=? WHERE id=?",
            (number, room_type, price, json.dumps(amenities), assigned_staff_id, room_id),
        )
        return self.get(room_id)

    def delete(self, room_id: int) -> None:
        booking = self.conn.execute(
            "SELECT id FROM bookings WHERE room_id=? LIMIT 1", (room_id,)
        ).fetchone()
        if booking:
            raise RoomInUseError("Cannot delete a room that has booking history")
        cur = self.conn.execute("DELETE FROM rooms WHERE id=?", (room_id,))
        if cur.rowcount == 0:
            raise NotFoundError(f"Room {room_id} not found")

    def list_available(self, room_type: str, check_in: date, check_out: date) -> List[Room]:
        """Rooms of a type with no overlapping booking in a blocking state."""
        marks = ",".join("?" * len(BLOCKING_STATES))
        rows = self.conn.execute(
            f"""SELECT * FROM rooms WHERE room_type=? AND status='AVAILABLE' AND id NOT IN (
                    SELECT room_id FROM bookings
                    WHERE state IN ({marks}) AND check_in < ? AND check_out > ?)
                ORDER BY number""",
            (room_type, *BLOCKING_STATES, check_out.isoformat(), check_in.isoformat()),
        )
        return [self._map(r) for r in rows]

    def list_available_for_update(
        self, room_type: str, check_in: date, check_out: date,
        booking_id: int, current_room_id: int,
    ) -> List[Room]:
        """Allow the current room plus other available rooms, excluding this booking."""
        marks = ",".join("?" * len(BLOCKING_STATES))
        rows = self.conn.execute(
            f"""SELECT * FROM rooms WHERE room_type=? AND
                    (status='AVAILABLE' OR id=?) AND id NOT IN (
                    SELECT room_id FROM bookings WHERE id != ? AND
                    state IN ({marks}) AND check_in < ? AND check_out > ?)
                ORDER BY number""",
            (room_type, current_room_id, booking_id, *BLOCKING_STATES,
             check_out.isoformat(), check_in.isoformat()),
        )
        return [self._map(r) for r in rows]

    def save_state(self, room: Room) -> None:
        self.conn.execute("UPDATE rooms SET status=? WHERE id=?", (room.status, room.id))

    def assign_staff(self, room_id: int, staff_id: int) -> Room:
        self.conn.execute(
            "UPDATE rooms SET assigned_staff_id=? WHERE id=?", (staff_id, room_id)
        )
        return self.get(room_id)

    def list_assigned_needing_cleaning(self, staff_id: int) -> List[Room]:
        rows = self.conn.execute(
            "SELECT * FROM rooms WHERE assigned_staff_id=? AND status='NEEDS_CLEANING' "
            "ORDER BY number",
            (staff_id,),
        )
        return [self._map(r) for r in rows]


class BookingRepository:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    @staticmethod
    def _map(r) -> Booking:
        return Booking(
            id=r["id"], guest_id=r["guest_id"], room_id=r["room_id"],
            check_in_date=date.fromisoformat(r["check_in"]), check_out_date=date.fromisoformat(r["check_out"]),
            adults=r["adults"], special_requests=r["special_requests"], add_ons=json.loads(r["add_ons"]),
            total_amount=r["total_amount"], state_name=r["state"], room_ready=bool(r["room_ready"]),
            payment_method=r["payment_method"], payment_status=r["payment_status"],
            payment_reference=r["payment_reference"], surcharge_amount=r["surcharge_amount"],
            tax_amount=r["tax_amount"], pricing_rule=r["pricing_rule"], created_at=r["created_at"],
        )

    def add(self, b: Booking) -> Booking:
        cur = self.conn.execute(
            """INSERT INTO bookings (guest_id, room_id, check_in, check_out, adults, special_requests, add_ons,
                   total_amount, state, room_ready, payment_method, payment_status, payment_reference,
                   surcharge_amount, tax_amount, pricing_rule, created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (b.guest_id, b.room_id, b.check_in_date.isoformat(), b.check_out_date.isoformat(), b.adults,
             b.special_requests, json.dumps(b.add_ons), b.total_amount, b.state_name, int(b.room_ready),
             b.payment_method, b.payment_status, b.payment_reference, b.surcharge_amount,
             b.tax_amount, b.pricing_rule, b.created_at),
        )
        b.id = cur.lastrowid
        return b

    def save(self, b: Booking) -> None:
        self.conn.execute(
            """UPDATE bookings SET state=?, room_ready=?, payment_method=?, payment_status=?, payment_reference=?
               WHERE id=?""",
            (b.state_name, int(b.room_ready), b.payment_method, b.payment_status, b.payment_reference, b.id),
        )

    def save_modification(self, b: Booking) -> None:
        self.conn.execute(
            """UPDATE bookings SET guest_id=?, room_id=?, check_in=?, check_out=?, adults=?,
                   special_requests=?, add_ons=?, total_amount=?, surcharge_amount=?,
                   tax_amount=?, pricing_rule=? WHERE id=?""",
            (b.guest_id, b.room_id, b.check_in_date.isoformat(), b.check_out_date.isoformat(),
             b.adults, b.special_requests, json.dumps(b.add_ons), b.total_amount,
             b.surcharge_amount, b.tax_amount, b.pricing_rule, b.id),
        )

    def get(self, booking_id: int) -> Booking:
        r = self.conn.execute("SELECT * FROM bookings WHERE id=?", (booking_id,)).fetchone()
        if not r:
            raise NotFoundError(f"Booking {booking_id} not found")
        return self._map(r)


class AnalyticsRepository:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def snapshot(self) -> dict:
        room_count = self.conn.execute(
            "SELECT COUNT(*) AS count FROM rooms"
        ).fetchone()["count"]
        occupied_count = self.conn.execute(
            "SELECT COUNT(*) AS count FROM rooms WHERE status='OCCUPIED'"
        ).fetchone()["count"]
        revenue = self.conn.execute(
            "SELECT COALESCE(SUM(total_amount), 0) AS total "
            "FROM bookings WHERE payment_status='PAID'"
        ).fetchone()["total"]
        booking_count = self.conn.execute(
            "SELECT COUNT(*) AS count FROM bookings"
        ).fetchone()["count"]
        top_type = self.conn.execute(
            """SELECT rooms.room_type, COUNT(*) AS count
               FROM bookings JOIN rooms ON rooms.id=bookings.room_id
               GROUP BY rooms.room_type ORDER BY count DESC, rooms.room_type LIMIT 1"""
        ).fetchone()
        return {
            "room_count": room_count,
            "occupied_count": occupied_count,
            "occupancy_rate": round(occupied_count / room_count * 100, 2)
            if room_count else 0.0,
            "revenue": round(revenue, 2),
            "booking_count": booking_count,
            "most_booked_room_type": top_type["room_type"] if top_type else None,
            "most_booked_room_count": top_type["count"] if top_type else 0,
        }


class GuestRequestRepository:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def upsert_for_booking(self, booking_id: int, request: Optional[str]) -> None:
        existing = self.conn.execute(
            "SELECT id FROM guest_requests WHERE booking_id=?", (booking_id,)
        ).fetchone()
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        if request:
            if existing:
                self.conn.execute(
                    "UPDATE guest_requests SET request=?, updated_at=? WHERE booking_id=?",
                    (request, now, booking_id),
                )
            else:
                self.conn.execute(
                    "INSERT INTO guest_requests (booking_id, request, status, created_at, updated_at) "
                    "VALUES (?, ?, 'OPEN', ?, ?)",
                    (booking_id, request, now, now),
                )
        elif existing:
            self.conn.execute("DELETE FROM guest_requests WHERE booking_id=?", (booking_id,))

    def list_all(self) -> List[dict]:
        rows = self.conn.execute(
            """SELECT guest_requests.*, bookings.state AS booking_state,
                      guests.name AS guest_name, rooms.number AS room_number
               FROM guest_requests
               JOIN bookings ON bookings.id=guest_requests.booking_id
               JOIN guests ON guests.id=bookings.guest_id
               JOIN rooms ON rooms.id=bookings.room_id
               ORDER BY guest_requests.id DESC"""
        )
        return [dict(r) for r in rows]

    def update_status(self, request_id: int, status: str) -> dict:
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        cur = self.conn.execute(
            "UPDATE guest_requests SET status=?, updated_at=? WHERE id=?",
            (status, now, request_id),
        )
        if cur.rowcount == 0:
            raise NotFoundError(f"Guest request {request_id} not found")
        row = self.conn.execute(
            """SELECT guest_requests.*, bookings.state AS booking_state,
                      guests.name AS guest_name, rooms.number AS room_number
               FROM guest_requests
               JOIN bookings ON bookings.id=guest_requests.booking_id
               JOIN guests ON guests.id=bookings.guest_id
               JOIN rooms ON rooms.id=bookings.room_id
               WHERE guest_requests.id=?""",
            (request_id,),
        ).fetchone()
        return dict(row)


class PricingRuleRepository:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def list_all(self) -> List[dict]:
        rows = self.conn.execute(
            "SELECT rule, surcharge_rate, tax_rate FROM pricing_rules ORDER BY rule"
        )
        return [dict(r) for r in rows]

    def get(self, rule: str) -> dict:
        row = self.conn.execute(
            "SELECT rule, surcharge_rate, tax_rate FROM pricing_rules WHERE rule=?",
            (rule,),
        ).fetchone()
        if not row:
            raise NotFoundError(f"Pricing rule '{rule}' not found")
        return dict(row)

    def update(self, rule: str, surcharge_rate: float, tax_rate: float) -> dict:
        cur = self.conn.execute(
            "UPDATE pricing_rules SET surcharge_rate=?, tax_rate=? WHERE rule=?",
            (surcharge_rate, tax_rate, rule),
        )
        if cur.rowcount == 0:
            raise NotFoundError(f"Pricing rule '{rule}' not found")
        return self.get(rule)


class NotificationRepository:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def add(self, booking_id, event, channel, recipient, message, created_at) -> None:
        self.conn.execute(
            "INSERT INTO notifications (booking_id, event, channel, recipient, message, created_at) VALUES (?,?,?,?,?,?)",
            (booking_id, event, channel, recipient, message, created_at))

    def list_for_booking(self, booking_id: int) -> List[dict]:
        rows = self.conn.execute("SELECT * FROM notifications WHERE booking_id=? ORDER BY id", (booking_id,))
        return [dict(r) for r in rows]

    def list_for_channel(self, channel: str) -> List[dict]:
        rows = self.conn.execute(
            "SELECT * FROM notifications WHERE channel=? ORDER BY id DESC", (channel,)
        )
        return [dict(r) for r in rows]
