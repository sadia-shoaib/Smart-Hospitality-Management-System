"""
[PATTERN: Observer] Booking / stay event notifications.

WHY Observer: the booking workflow must not know HOW guests are notified (email? SMS? in-app?).
The Facade just publishes an event to a Subject; any number of Observers subscribed to that event
type react independently. Adding a WhatsApp notifier = one new class + one subscribe() line,
with zero changes to the Facade or State code.

  Subject  : BookingEventSubject
  Observers: EmailNotifier, SMSNotifier, InAppNotifier  (all implement BookingObserver)

Delivery is simulated: each notifier logs the message and stores it in the `notifications` table
(so the API/frontend can show it). Swap the body of `_deliver` for SMTP / Twilio in production.
"""
from __future__ import annotations

import logging
import sqlite3
from abc import ABC, abstractmethod
from typing import Dict, List

from app.models.events import BookingEvent, BookingEventType as E
from app.models.repositories import NotificationRepository

log = logging.getLogger("notifications")


class BookingObserver(ABC):
    """[Observer] Interface: anything that wants to hear about booking events."""

    @abstractmethod
    def update(self, event: BookingEvent) -> None: ...


class BookingEventSubject:
    """[Observer] The Subject: keeps subscriber lists per event type and fans events out."""

    def __init__(self):
        self._subscribers: Dict[E, List[BookingObserver]] = {t: [] for t in E}
        self.published: List[BookingEvent] = []   # lets controllers report what fired

    def subscribe(self, observer: BookingObserver, *event_types: E) -> None:
        """Subscribe to specific events (or all events if none are given)."""
        for t in (event_types or tuple(E)):
            if observer not in self._subscribers[t]:
                self._subscribers[t].append(observer)

    def unsubscribe(self, observer: BookingObserver) -> None:
        for observers in self._subscribers.values():
            if observer in observers:
                observers.remove(observer)

    def notify(self, event: BookingEvent) -> None:
        """Push the event to every observer subscribed to event.type."""
        self.published.append(event)
        for observer in list(self._subscribers[event.type]):
            observer.update(event)


class _SafeDict(dict):
    def __missing__(self, key):
        return "{" + key + "}"


class _PersistingNotifier(BookingObserver):
    """Shared plumbing for the concrete observers below (template method for rendering/delivery)."""

    channel = "base"
    TEMPLATES = {
        E.BOOKING_CONFIRMED: "Hi {guest_name}, booking #{booking_id} (room {room_number}) is confirmed.",
        E.PAYMENT_RECEIVED: "Payment of Rs {amount} received for booking #{booking_id} (ref {reference}).",
        E.ROOM_READY: "Good news {guest_name}: room {room_number} is ready for check-in.",
        E.CHECKED_IN: "Welcome, {guest_name}! You are checked in to room {room_number}.",
        E.CHECKED_OUT: "Thanks for staying with us, {guest_name}. Checkout for booking #{booking_id} complete.",
        E.HOUSEKEEPING_UPDATE: "Room {room_number} needs cleaning after booking #{booking_id}.",
        E.BOOKING_CANCELLED: "Booking #{booking_id} was cancelled. Refund status: {refund_status}.",
    }

    def __init__(self, conn: sqlite3.Connection):
        self._repo = NotificationRepository(conn)

    def _recipient(self, event: BookingEvent) -> str:
        return event.guest_email

    def update(self, event: BookingEvent) -> None:
        ctx = _SafeDict(guest_name=event.guest_name, booking_id=event.booking_id,
                        room_number=event.room_number, **event.data)
        message = self.TEMPLATES[event.type].format_map(ctx)
        recipient = self._recipient(event)
        log.info("[%s] -> %s: %s", self.channel.upper(), recipient, message)
        self._repo.add(event.booking_id, event.type.value, self.channel, recipient, message,
                       event.occurred_at)


class EmailNotifier(_PersistingNotifier):
    """[Observer] Concrete observer: email. Subscribes to ALL events."""
    channel = "email"


class SMSNotifier(_PersistingNotifier):
    """[Observer] Concrete observer: SMS. Subscribes only to time-sensitive events."""
    channel = "sms"

    def _recipient(self, event):
        return event.guest_phone


class InAppNotifier(_PersistingNotifier):
    """[Observer] Concrete observer: in-app inbox. Subscribes to ALL events."""
    channel = "in_app"


class HousekeepingNotifier(_PersistingNotifier):
    """[Observer] Concrete observer: housekeeping queue."""
    channel = "housekeeping"

    def _recipient(self, event):
        return "housekeeping"


def build_default_event_bus(conn: sqlite3.Connection) -> BookingEventSubject:
    """
    [Observer] Wires observers to the subject. Built per request so observers share the request's
    DB connection/transaction (a notification is only stored if the whole action commits).
    """
    bus = BookingEventSubject()
    bus.subscribe(EmailNotifier(conn))
    bus.subscribe(InAppNotifier(conn))
    bus.subscribe(HousekeepingNotifier(conn), E.HOUSEKEEPING_UPDATE)
    bus.subscribe(SMSNotifier(conn), E.BOOKING_CONFIRMED, E.ROOM_READY, E.BOOKING_CANCELLED)
    return bus
