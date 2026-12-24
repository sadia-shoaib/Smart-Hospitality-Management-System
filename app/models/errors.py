"""
Domain exceptions (Model layer).

Each carries an HTTP status so the controller layer can translate it to JSON
in ONE place (app/main.py) instead of sprinkling try/except in every route.
"""


class HotelError(Exception):
    status_code = 400

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class NotFoundError(HotelError):
    status_code = 404


class BookingValidationError(HotelError):      # raised by the Builder
    status_code = 422


class NoAvailabilityError(HotelError):         # raised by the Facade
    status_code = 409


class BookingStateError(HotelError):           # raised by State classes
    status_code = 409


class RoomStateError(HotelError):              # raised by the room State pattern
    status_code = 409


class RoomInUseError(HotelError):              # room has booking history
    status_code = 409


class PaymentValidationError(HotelError):      # raised by Strategies
    status_code = 422


class PaymentFailedError(HotelError):          # raised by Facade when a Strategy declines
    status_code = 402


class ForbiddenError(HotelError):
    status_code = 403


class ConflictError(HotelError):
    status_code = 409


class AuthenticationError(HotelError):
    status_code = 401


