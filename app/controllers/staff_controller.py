"""Admin staff-management endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Depends

from app.controllers.deps import get_facade, require_roles
from app.models.facade import HotelBookingFacade
from app.views import schemas as s

router = APIRouter(prefix="/api/v1/staff", tags=["staff"])


def present_staff(staff):
    return s.StaffOut(
        id=staff.id,
        name=staff.name,
        email=staff.email,
        role=staff.role,
        active=staff.active,
    )


@router.get("", response_model=list[s.StaffOut])
def list_staff(facade: HotelBookingFacade = Depends(get_facade),
               _: None = Depends(require_roles("admin"))):
    return [present_staff(staff) for staff in facade.list_staff()]


@router.post("", status_code=201, response_model=s.StaffOut)
def create_staff(body: s.StaffCreateRequest,
                 facade: HotelBookingFacade = Depends(get_facade),
                 _: None = Depends(require_roles("admin"))):
    return present_staff(facade.create_staff(
        body.name, body.email, body.role, body.password
    ))


@router.patch("/{staff_id}", response_model=s.StaffOut)
def update_staff(staff_id: int, body: s.StaffUpdateRequest,
                 facade: HotelBookingFacade = Depends(get_facade),
                 _: None = Depends(require_roles("admin"))):
    current = present_staff(facade.get_staff(staff_id))
    return present_staff(facade.update_staff(
        staff_id,
        body.name or current.name,
        body.email or current.email,
        body.role or current.role,
        body.active if "active" in body.model_fields_set else current.active,
    ))


@router.delete("/{staff_id}", status_code=204)
def delete_staff(staff_id: int, facade: HotelBookingFacade = Depends(get_facade),
                 _: None = Depends(require_roles("admin"))):
    facade.delete_staff(staff_id)
