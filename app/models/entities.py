"""Domain entities (Model layer): Guest, Room, Booking."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import List, Optional

from app.models.booking_state import BookingState, PENDING, state_from_name
from app.models.events import BookingEventType
from app.models.room_state import RoomState, AVAILABLE, room_state_from_name


@dataclass
class Guest:
    name: str
    email: str
    phone: str
    id: Optional[int] = None


@dataclass
class Staff:
    name: str
    email: str
    role: str
    active: bool = True
    id: Optional[int] = None


@dataclass
class GuestAccount:
    name: str
    email: str
    phone: str
    id: Optional[int] = None


@dataclass
class Room:
    id: int
    number: str
    room_type: str
    price_per_night: float
    status: str = AVAILABLE.name
    amenities: List[str] = field(default_factory=list)
    assigned_staff_id: Optional[int] = None
    _state: RoomState = field(init=False, repr=False, compare=False)

    def __post_init__(self):
        self._state = room_state_from_name(self.status)

    @property
    def state(self) -> RoomState:
        return self._state

    def _transition_to(self, new_state: RoomState) -> None:
        self._state = new_state
        self.status = new_state.name

    def reserve(self) -> None:
        self._state.reserve(self)

    def occupy(self) -> None:
        self._state.occupy(self)

    def needs_cleaning(self) -> None:
        self._state.needs_cleaning(self)

    def make_available(self) -> None:
        self._state.make_available(self)


@dataclass
class Booking:
    """
    [PATTERN: State] The Booking is the *Context*. It holds a current BookingState and
    delegates every lifecycle action to it. The booking never checks "if state == X" itself.
    """
    guest_id: int
    room_id: int
    check_in_date: date
    check_out_date: date
    adults: int
    total_amount: float
    add_ons: List[str] = field(default_factory=list)
    special_requests: Optional[str] = None
    state_name: str = PENDING.name
    room_ready: bool = False
    payment_method: Optional[str] = None
    payment_status: str = "UNPAID"
    payment_reference: Optional[str] = None
    surcharge_amount: float = 0.0
    tax_amount: float = 0.0
    pricing_rule: str = "standard"
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds"))
    id: Optional[int] = None
    _state: BookingState = field(init=False, repr=False, compare=False)

    def __post_init__(self):
        self._state = state_from_name(self.state_name)

    # [State] the Context's only job: delegate + expose the transition hook -------------
    @property
    def state(self) -> BookingState:
        return self._state

    def _transition_to(self, new_state: BookingState) -> None:
        """Called by State classes (never by controllers) to switch the current state."""
        self._state = new_state
        self.state_name = new_state.name

    def confirm(self) -> BookingEventType:
        return self._state.confirm(self)

    def mark_room_ready(self) -> BookingEventType:
        return self._state.mark_room_ready(self)

    def check_in(self) -> BookingEventType:
        return self._state.check_in(self)

    def check_out(self) -> BookingEventType:
        return self._state.check_out(self)

    def cancel(self) -> BookingEventType:
        return self._state.cancel(self)

    def allowed_actions(self) -> List[str]:
        return self._state.allowed_actions(self)
