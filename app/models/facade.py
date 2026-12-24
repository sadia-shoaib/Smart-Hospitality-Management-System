"""
[PATTERN: Facade] HotelBookingFacade: ONE simple entry point over a complicated subsystem.

WHY Facade: placing a booking touches many collaborators: availability/allocation (RoomRepository),
persistence (BookingRepository, GuestRepository), payment (Strategy), lifecycle (State) and
notifications (Observer). Controllers should not orchestrate that. They call one method such as
`facade.pay_booking(id, "card", details)` and the Facade coordinates everything inside a single
DB transaction (`with self.conn:` commits on success, rolls back on any exception).

Orchestration map:
  create_booking -> Room allocation + Booking persistence
  pay_booking    -> Strategy (charge) + State (PENDING->CONFIRMED) + Observer (events)
  mark_room_ready/check_in/check_out/cancel_booking -> State transitions + Strategy (COD settle/refund) + Observer
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date
from typing import List, Optional

from app.models.booking_builder import BookingDraft
from app.models.booking_state import PAID, PENDING_COLLECTION
from app.models.entities import Booking, Guest, GuestAccount, Room, Staff
from app.models.errors import (
    AuthenticationError,
    BookingStateError,
    ForbiddenError,
    NoAvailabilityError,
    PaymentFailedError,
)
from app.models.events import BookingEvent, BookingEventType as E
from app.models.observers import BookingEventSubject
from app.models.payment_strategies import PaymentProcessor, PaymentStrategyFactory
from app.models.pricing_strategies import PricingProcessor, PricingStrategyFactory
from app.models.repositories import (
    AccountRepository,
    AnalyticsRepository,
    BookingRepository,
    GuestRepository,
    GuestRequestRepository,
    NotificationRepository,
    PricingRuleRepository,
    RoomRepository,
    StaffRepository,
)
from app.models.security import hash_password, verify_password

DEFAULT_STAFF_PASSWORD = "welcome123"


@dataclass
class BookingBundle:
    """Aggregate returned to controllers so the View layer has everything it needs to render."""
    booking: Booking
    guest: Guest
    room: Room


class HotelBookingFacade:
    """[Facade] Unified API for the booking workflow (see module docstring)."""

    def __init__(self, conn: sqlite3.Connection, event_bus: BookingEventSubject):
        self.conn = conn
        self.event_bus = event_bus                      # [Observer] Subject
        self._guests = GuestRepository(conn)
        self._rooms = RoomRepository(conn)
        self._bookings = BookingRepository(conn)
        self._notifications = NotificationRepository(conn)
        self._analytics = AnalyticsRepository(conn)
        self._staff = StaffRepository(conn)
        self._pricing_rules = PricingRuleRepository(conn)
        self._guest_requests = GuestRequestRepository(conn)
        self._accounts = AccountRepository(conn)

    # ---------------------------------------------------------------- queries
    def list_rooms(self) -> List[Room]:
        return self._rooms.list_all()

    def get_room(self, room_id: int) -> Room:
        return self._rooms.get(room_id)

    def create_room(self, number: str, room_type: str, price: float,
                    amenities: List[str], assigned_staff_id: Optional[int] = None) -> Room:
        with self.conn:
            return self._rooms.add(number, room_type, price, amenities, assigned_staff_id)

    def update_room(self, room_id: int, number: str, room_type: str, price: float,
                    amenities: List[str], assigned_staff_id: Optional[int]) -> Room:
        with self.conn:
            self._rooms.get(room_id)
            return self._rooms.update(
                room_id, number, room_type, price, amenities, assigned_staff_id
            )

    def assign_room(self, room_id: int, staff_id: int) -> Room:
        with self.conn:
            self._staff.get(staff_id)
            return self._rooms.assign_staff(room_id, staff_id)

    def list_assigned_rooms(self, staff_id: int) -> List[Room]:
        self._staff.get(staff_id)
        return self._rooms.list_assigned_needing_cleaning(staff_id)

    def list_assigned_rooms_for_housekeeping(self) -> List[Room]:
        staff = self._staff.first_by_role("housekeeping")
        return self._rooms.list_assigned_needing_cleaning(staff.id)

    def delete_room(self, room_id: int) -> None:
        with self.conn:
            self._rooms.delete(room_id)

    def check_availability(self, room_type: str, check_in: date, check_out: date) -> List[Room]:
        """[Facade] Hides the overlap query behind a one-line call."""
        return self._rooms.list_available(room_type, check_in, check_out)

    def get_booking(self, booking_id: int) -> BookingBundle:
        return self._bundle(self._bookings.get(booking_id))

    def get_notifications(self, booking_id: int) -> List[dict]:
        self._bookings.get(booking_id)  # 404 if missing
        return self._notifications.list_for_booking(booking_id)

    def get_housekeeping_notifications(self) -> List[dict]:
        return self._notifications.list_for_channel("housekeeping")

    def get_analytics(self) -> dict:
        return self._analytics.snapshot()

    def list_pricing_rules(self) -> List[dict]:
        return self._pricing_rules.list_all()

    def update_pricing_rule(self, rule: str, surcharge_rate: float,
                            tax_rate: float) -> dict:
        with self.conn:
            return self._pricing_rules.update(rule, surcharge_rate, tax_rate)

    def list_guest_requests(self) -> List[dict]:
        return self._guest_requests.list_all()

    def update_guest_request(self, request_id: int, status: str) -> dict:
        with self.conn:
            return self._guest_requests.update_status(request_id, status)

    def list_staff(self) -> List[Staff]:
        return self._staff.list_all()

    def get_staff(self, staff_id: int) -> Staff:
        return self._staff.get(staff_id)

    def create_staff(self, name: str, email: str, role: str,
                     password: Optional[str] = None) -> Staff:
        with self.conn:
            return self._staff.add(
                name.strip(), email.strip().lower(), role,
                hash_password(password or DEFAULT_STAFF_PASSWORD),
            )

    def update_staff(self, staff_id: int, name: str, email: str, role: str,
                     active: bool) -> Staff:
        with self.conn:
            self._staff.get(staff_id)
            return self._staff.update(staff_id, name, email, role, active)

    def delete_staff(self, staff_id: int) -> None:
        with self.conn:
            self._staff.delete(staff_id)

    # ---------------------------------------------------------------- accounts
    def register_guest_account(self, name: str, email: str, phone: str,
                               password: str) -> GuestAccount:
        with self.conn:
            return self._accounts.create_guest(
                name.strip(), email.strip().lower(), phone.strip(),
                hash_password(password),
            )

    def authenticate_guest(self, email: str, password: str) -> GuestAccount:
        record = self._accounts.find_guest_credentials(email.strip().lower())
        if not record or not verify_password(password, record[1]):
            raise AuthenticationError("Invalid email or password")
        return record[0]

    def authenticate_staff(self, email: str, password: str, role: str) -> Staff:
        row = self._accounts.find_staff_credentials(email.strip().lower())
        if not row or row["role"] != role or not verify_password(password, row["password_hash"]):
            raise AuthenticationError(f"Invalid email or password for the {role} portal")
        if not row["active"]:
            raise ForbiddenError("This staff account is inactive")
        return Staff(id=row["id"], name=row["name"], email=row["email"],
                     role=row["role"], active=bool(row["active"]))

    # ---------------------------------------------------------------- commands
    def create_booking(self, draft: BookingDraft) -> BookingBundle:
        """[Facade] Allocate a room + upsert guest + persist a PENDING booking, atomically.
        Input is a BookingDraft produced by the [Builder]; the new Booking starts in the [State] PENDING."""
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            available = self._rooms.list_available(draft.room_type, draft.check_in, draft.check_out)
            if not available:
                raise NoAvailabilityError(f"No {draft.room_type} rooms available for those dates")
            total_rooms = self._rooms.count_by_type(draft.room_type)
            occupancy_ratio = 1 - len(available) / total_rooms
            strategy = PricingStrategyFactory.select(
                draft.check_in, draft.check_out, occupancy_ratio
            )
            config = self._pricing_rules.get(strategy.rule)
            pricing = PricingProcessor(
                strategy,
                surcharge_rate=config["surcharge_rate"],
                tax_rate=config["tax_rate"],
            ).calculate(
                draft.room_total, sum(draft.add_on_costs.values())
            )
            room = available[0]                               # allocation policy: lowest room number
            room.reserve()
            self._rooms.save_state(room)
            guest = self._guests.get_or_create(draft.guest.name, draft.guest.email, draft.guest.phone)
            booking = self._bookings.add(Booking(
                guest_id=guest.id, room_id=room.id, check_in_date=draft.check_in, check_out_date=draft.check_out,
                adults=draft.adults, add_ons=list(draft.add_ons), special_requests=draft.special_requests,
                total_amount=pricing.total, surcharge_amount=pricing.surcharge,
                tax_amount=pricing.tax, pricing_rule=pricing.rule))
            self._guest_requests.upsert_for_booking(
                booking.id, draft.special_requests
            )
            return BookingBundle(booking, guest, room)

    def modify_booking(self, booking_id: int, draft: BookingDraft) -> BookingBundle:
        """[Facade] Rebuild a PENDING booking after validating availability and pricing."""
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            existing = self._bookings.get(booking_id)
            if existing.state.name != "PENDING":
                raise BookingStateError(
                    "Only PENDING bookings can be modified"
                )
            available = self._rooms.list_available_for_update(
                draft.room_type, draft.check_in, draft.check_out,
                booking_id, existing.room_id,
            )
            if not available:
                raise NoAvailabilityError(
                    f"No {draft.room_type} rooms available for those dates"
                )

            total_rooms = self._rooms.count_by_type(draft.room_type)
            occupancy_ratio = 1 - len(available) / total_rooms
            selected = PricingStrategyFactory.select(
                draft.check_in, draft.check_out, occupancy_ratio
            )
            config = self._pricing_rules.get(selected.rule)
            pricing = PricingProcessor(
                selected,
                surcharge_rate=config["surcharge_rate"],
                tax_rate=config["tax_rate"],
            ).calculate(draft.room_total, sum(draft.add_on_costs.values()))

            old_room = self._rooms.get(existing.room_id)
            target_room = next(
                (room for room in available if room.id == existing.room_id),
                available[0],
            )
            if old_room.id != target_room.id:
                old_room.make_available()
                self._rooms.save_state(old_room)
                target_room.reserve()
                self._rooms.save_state(target_room)

            guest = self._guests.get_or_create(
                draft.guest.name, draft.guest.email, draft.guest.phone
            )
            existing.guest_id = guest.id
            existing.room_id = target_room.id
            existing.check_in_date = draft.check_in
            existing.check_out_date = draft.check_out
            existing.adults = draft.adults
            existing.add_ons = list(draft.add_ons)
            existing.special_requests = draft.special_requests
            existing.total_amount = pricing.total
            existing.surcharge_amount = pricing.surcharge
            existing.tax_amount = pricing.tax
            existing.pricing_rule = pricing.rule
            self._bookings.save_modification(existing)
            self._guest_requests.upsert_for_booking(
                existing.id, draft.special_requests
            )
            return BookingBundle(existing, guest, target_room)

    def pay_booking(self, booking_id: int, method: str, details: dict) -> BookingBundle:
        """[Facade] Pay -> confirm. [Strategy] does the charge, [State] performs PENDING->CONFIRMED,
        [Observer] receives PAYMENT_RECEIVED (if money moved) and BOOKING_CONFIRMED."""
        with self.conn:
            b = self._bookings.get(booking_id)
            if not b.state.can_accept_payment():              # [State] state-specific behaviour
                raise BookingStateError(f"Cannot pay for a booking that is {b.state.name}")

            processor = PaymentProcessor(PaymentStrategyFactory.create(method))   # [Strategy] chosen at runtime
            result = processor.execute(b.total_amount, details)
            if not result.success:
                raise PaymentFailedError(result.message)

            b.payment_method, b.payment_status, b.payment_reference = method, result.status, result.reference
            confirmed_event = b.confirm()                      # [State] transition
            self._bookings.save(b)
            bundle = self._bundle(b)
            if result.status == PAID:                          # COD: no money yet, so no "payment received"
                self._publish(E.PAYMENT_RECEIVED, bundle, amount=b.total_amount, reference=result.reference,
                              method=method)
            self._publish(confirmed_event, bundle, payment_status=b.payment_status, message=result.message)
            return bundle

    def mark_room_ready(self, booking_id: int) -> BookingBundle:
        """[Facade] Housekeeping signal. [State] validates; [Observer] announces ROOM_READY."""
        with self.conn:
            b = self._bookings.get(booking_id)
            event = b.mark_room_ready()
            self._bookings.save(b)
            bundle = self._bundle(b)
            self._publish(event, bundle)
            return bundle

    def check_in(self, booking_id: int) -> BookingBundle:
        """[Facade] [State] CONFIRMED->CHECKED_IN; if the guest chose COD, [Strategy] settles cash now."""
        with self.conn:
            b = self._bookings.get(booking_id)
            event = b.check_in()                               # raises if room not ready / wrong state
            bundle = self._bundle(b)
            room = self._rooms.get(b.room_id)
            room.occupy()
            self._rooms.save_state(room)
            if b.payment_status == PENDING_COLLECTION:
                strategy = PaymentStrategyFactory.create(b.payment_method)
                result = PaymentProcessor(strategy).settle(b.total_amount, b.payment_reference)
                b.payment_status = result.status
                self._publish(E.PAYMENT_RECEIVED, bundle, amount=b.total_amount,
                              reference=result.reference, method=b.payment_method)
            self._bookings.save(b)
            self._publish(event, bundle)
            return bundle

    def check_out(self, booking_id: int) -> BookingBundle:
        """[Facade] [State] CHECKED_IN->CHECKED_OUT, then [Observer] notification."""
        with self.conn:
            b = self._bookings.get(booking_id)
            event = b.check_out()
            self._bookings.save(b)
            bundle = self._bundle(b)
            room = self._rooms.get(b.room_id)
            room.needs_cleaning()
            self._rooms.save_state(room)
            self._publish(event, bundle)
            self._publish(E.HOUSEKEEPING_UPDATE, bundle)
            return bundle

    def cancel_booking(self, booking_id: int) -> BookingBundle:
        """[Facade] [State] decides if cancelling is legal; [Strategy] reverses any payment; [Observer] notifies."""
        with self.conn:
            b = self._bookings.get(booking_id)
            event = b.cancel()
            refund_status = "not_applicable"
            if b.payment_method and b.payment_status in (PAID, PENDING_COLLECTION):
                processor = PaymentProcessor(PaymentStrategyFactory.create(b.payment_method))
                result = processor.refund(b.payment_reference, b.total_amount)
                b.payment_status = result.status
                refund_status = result.status.lower()
            self._bookings.save(b)
            bundle = self._bundle(b)
            room = self._rooms.get(b.room_id)
            room.make_available()
            self._rooms.save_state(room)
            self._publish(event, bundle, refund_status=refund_status)
            return bundle

    def mark_room_cleaned(self, room_id: int) -> Room:
        """[Facade] Housekeeping completes cleaning and returns the room to availability."""
        with self.conn:
            room = self._rooms.get(room_id)
            room.make_available()
            self._rooms.save_state(room)
            return room

    # ---------------------------------------------------------------- helpers
    def _bundle(self, booking: Booking) -> BookingBundle:
        return BookingBundle(booking, self._guests.get(booking.guest_id), self._rooms.get(booking.room_id))

    def _publish(self, event_type: E, bundle: BookingBundle, **data) -> None:
        """[Observer] Build a BookingEvent and hand it to the Subject."""
        g, r, b = bundle.guest, bundle.room, bundle.booking
        self.event_bus.notify(BookingEvent(
            type=event_type, booking_id=b.id, guest_name=g.name, guest_email=g.email,
            guest_phone=g.phone, room_number=r.number, data=data))
