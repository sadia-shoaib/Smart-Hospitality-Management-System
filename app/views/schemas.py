"""
VIEW layer, part 1: the API contract.
Pydantic models define exactly what a frontend sends (requests) and receives (responses).
They are also what FastAPI turns into the OpenAPI docs at /docs.
"""
from __future__ import annotations

from datetime import date
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field

EMAIL_RE = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


# ------------------------------------------------------------------ requests
class GuestIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: str = Field(pattern=EMAIL_RE)
    phone: str = Field(min_length=7, max_length=20)


class GuestAccountCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: str = Field(pattern=EMAIL_RE)
    phone: str = Field(min_length=7, max_length=20)
    password: str = Field(min_length=6, max_length=128)


class GuestLoginRequest(BaseModel):
    email: str = Field(pattern=EMAIL_RE)
    password: str = Field(min_length=1, max_length=128)


class StaffLoginRequest(GuestLoginRequest):
    role: Literal["receptionist", "housekeeping", "admin"]


class BookingCreateRequest(BaseModel):
    guest: GuestIn
    room_type: Literal["single", "double", "suite"]
    check_in: date
    check_out: date
    adults: int = Field(1, ge=1, le=4)
    add_ons: List[str] = []
    special_requests: Optional[str] = Field(None, max_length=500)
    package: Optional[Literal["honeymoon", "business"]] = None     # applied via the Builder's Director


class BookingUpdateRequest(BaseModel):
    guest: Optional[GuestIn] = None
    room_type: Optional[Literal["single", "double", "suite"]] = None
    check_in: Optional[date] = None
    check_out: Optional[date] = None
    adults: Optional[int] = Field(None, ge=1, le=4)
    add_ons: Optional[List[str]] = None
    special_requests: Optional[str] = Field(None, max_length=500)


class PaymentRequest(BaseModel):
    """One flat shape for all methods; the chosen Strategy validates the fields it needs."""
    method: Literal["cash_on_delivery", "card", "online"]
    card_number: Optional[str] = None
    card_holder: Optional[str] = None
    expiry: Optional[str] = None          # MM/YY
    cvv: Optional[str] = None
    provider: Optional[str] = None        # online: paypal | stripe | jazzcash | easypaisa
    token: Optional[str] = None           # online: provider-issued token

    def details(self) -> dict:
        return self.model_dump(exclude={"method"}, exclude_none=True)


# ------------------------------------------------------------------ responses
class GuestOut(BaseModel):
    id: int
    name: str
    email: str
    phone: str


class GuestAccountOut(BaseModel):
    id: int
    name: str
    email: str
    phone: str
    role: Literal["guest"] = "guest"


class GuestAuthOut(BaseModel):
    message: str
    account: GuestAccountOut


class RoomOut(BaseModel):
    id: int
    number: str
    room_type: str
    price_per_night: float
    status: str
    amenities: List[str]
    assigned_staff_id: Optional[int]


class RoomCreateRequest(BaseModel):
    number: str = Field(min_length=1, max_length=20)
    room_type: Literal["single", "double", "suite"]
    price_per_night: float = Field(gt=0)
    amenities: List[str] = []
    assigned_staff_id: Optional[int] = None


class RoomUpdateRequest(BaseModel):
    number: Optional[str] = Field(None, min_length=1, max_length=20)
    room_type: Optional[Literal["single", "double", "suite"]] = None
    price_per_night: Optional[float] = Field(None, gt=0)
    amenities: Optional[List[str]] = None
    assigned_staff_id: Optional[int] = None


class RoomAssignmentRequest(BaseModel):
    staff_id: int


class StaffOut(BaseModel):
    id: int
    name: str
    email: str
    role: Literal["receptionist", "housekeeping", "admin"]
    active: bool


class StaffAuthOut(BaseModel):
    message: str
    account: StaffOut


class StaffCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: str = Field(pattern=EMAIL_RE)
    role: Literal["receptionist", "housekeeping", "admin"]
    password: Optional[str] = Field(None, min_length=6, max_length=128)


class StaffUpdateRequest(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=100)
    email: Optional[str] = Field(None, pattern=EMAIL_RE)
    role: Optional[Literal["receptionist", "housekeeping", "admin"]] = None
    active: Optional[bool] = None


class PricingOut(BaseModel):
    nights: int
    room_total: float
    add_ons: Dict[str, float]
    add_ons_total: float
    surcharge: float
    tax: float
    rule: str
    total: float


class PaymentOut(BaseModel):
    method: Optional[str]
    status: str
    reference: Optional[str]


class BookingOut(BaseModel):
    id: int
    state: str
    allowed_actions: List[str]      # lets the UI enable/disable buttons without hard-coding rules
    guest: GuestOut
    room: RoomOut
    check_in: date
    check_out: date
    adults: int
    add_ons: List[str]
    special_requests: Optional[str]
    room_ready: bool
    pricing: PricingOut
    payment: PaymentOut
    created_at: str


class BookingActionOut(BaseModel):
    message: str
    booking: BookingOut
    events_published: List[str]


class NotificationOut(BaseModel):
    id: int
    booking_id: int
    event: str
    channel: str
    recipient: str
    message: str
    created_at: str


class AvailabilityOut(BaseModel):
    room_type: str
    check_in: date
    check_out: date
    available_count: int
    rooms: List[RoomOut]


class AnalyticsOut(BaseModel):
    room_count: int
    occupied_count: int
    occupancy_rate: float
    revenue: float
    booking_count: int
    most_booked_room_type: Optional[str]
    most_booked_room_count: int


class PricingRuleOut(BaseModel):
    rule: Literal["standard", "weekend", "peak_occupancy"]
    surcharge_rate: float = Field(ge=0, le=1)
    tax_rate: float = Field(ge=0, le=1)


class PricingRuleUpdateRequest(BaseModel):
    surcharge_rate: float = Field(ge=0, le=1)
    tax_rate: float = Field(ge=0, le=1)


class GuestRequestOut(BaseModel):
    id: int
    booking_id: int
    request: str
    status: Literal["OPEN", "IN_PROGRESS", "COMPLETED"]
    created_at: str
    updated_at: str
    booking_state: str
    guest_name: str
    room_number: str


class GuestRequestUpdateRequest(BaseModel):
    status: Literal["OPEN", "IN_PROGRESS", "COMPLETED"]


class ErrorBody(BaseModel):
    type: str
    message: str
    details: Optional[list] = None


class ErrorOut(BaseModel):
    error: ErrorBody
