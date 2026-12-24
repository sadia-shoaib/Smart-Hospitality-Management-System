"""Guest signup/login and role-specific staff login endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Depends

from app.controllers.deps import get_facade
from app.models.facade import HotelBookingFacade
from app.views import schemas as s

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


def _guest_account_out(account):
    return s.GuestAccountOut(
        id=account.id, name=account.name, email=account.email, phone=account.phone
    )


@router.post("/guest/register", status_code=201, response_model=s.GuestAuthOut)
def register_guest(body: s.GuestAccountCreateRequest,
                   facade: HotelBookingFacade = Depends(get_facade)):
    account = facade.register_guest_account(
        body.name, body.email, body.phone, body.password
    )
    return s.GuestAuthOut(
        message="Guest account created", account=_guest_account_out(account)
    )


@router.post("/guest/login", response_model=s.GuestAuthOut)
def login_guest(body: s.GuestLoginRequest,
                facade: HotelBookingFacade = Depends(get_facade)):
    account = facade.authenticate_guest(body.email, body.password)
    return s.GuestAuthOut(
        message="Signed in as guest", account=_guest_account_out(account)
    )


@router.post("/staff/login", response_model=s.StaffAuthOut)
def login_staff(body: s.StaffLoginRequest,
                facade: HotelBookingFacade = Depends(get_facade)):
    staff = facade.authenticate_staff(body.email, body.password, body.role)
    return s.StaffAuthOut(
        message=f"Signed in as {staff.role}",
        account=s.StaffOut(
            id=staff.id, name=staff.name, email=staff.email,
            role=staff.role, active=staff.active,
        ),
    )
