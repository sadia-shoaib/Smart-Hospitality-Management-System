# Smart Hospitality Management System (FastAPI + SQLite)

MVC backend demonstrating the requested GoF patterns: **Strategy, Observer, Builder, Facade, State**.

## Run

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload          # API docs: http://127.0.0.1:8000/docs
python demo_flow.py                    # full lifecycle x 3 payment methods against the live server
pytest -q                              # automated end-to-end tests (fresh temp DB per test)
```
SQLite file `hotel.db` is created on first start (override with `HOTEL_DB_PATH`) and seeded with 8 rooms
(3 single, 3 double, 2 suite). Delete the file to reset.

## MVC layout

```
app/
  models/        DOMAIN + patterns (no HTTP knowledge)
    entities.py            Guest, Room, Booking (State context)
    booking_state.py       [State]    Pending/Confirmed/CheckedIn/CheckedOut/Cancelled
    payment_strategies.py  [Strategy] COD / Card / Online + PaymentProcessor context + factory
    observers.py           [Observer] Subject + Email/SMS/InApp observers
    booking_builder.py     [Builder]  BookingBuilder, BookingDraft, BookingDirector
    facade.py              [Facade]   HotelBookingFacade
    repositories.py, events.py, catalog.py, errors.py
  controllers/   HTTP input validation and Facade orchestration
  routes/        route compatibility modules used by main.py
  views/         schemas.py = API contract (request/response models), presenters.py = domain -> JSON
  database.py, main.py
```
The frontend uses `templates/` for HTML and `static/` for CSS/JavaScript. The FastAPI service
serves both from the same local origin.

## How each pattern works here

| Pattern | Where | What happens |
|---|---|---|
| **Strategy** | `payment_strategies.py` | `PaymentProcessor` is handed a `PaymentStrategy` chosen from `method`. Card = Luhn/expiry/CVV check + charge; Online = provider+token; COD = no charge now, cash is collected (settled) at check-in. Same `validate/pay/refund` interface, so the Facade has zero `if method == ...` code. |
| **Observer** | `observers.py` | `BookingEventSubject.notify(event)` fans out to subscribers. Email & in-app subscribe to all events; SMS only to `booking_confirmed`, `room_ready`, `booking_cancelled`. Messages are stored in `notifications` (GET `/bookings/{id}/notifications`). |
| **Builder** | `booking_builder.py` | Controller chains `for_guest().room_type().check_in().check_out().add_service()...build()`. `build()` validates (dates, add-ons, party size) and prices the stay into an immutable `BookingDraft`. `BookingDirector` applies reusable add-on packages (`honeymoon`, `business`). |
| **Facade** | `facade.py` | Controllers call one method (`pay_booking`, `check_in`, ...). Inside: availability/allocation, persistence, Strategy execution, State transition and Observer publishing, all in one DB transaction (any error rolls everything back, including notifications). |
| **State** | `booking_state.py` | `Booking` delegates `confirm/mark_room_ready/check_in/check_out/cancel` to its current state object. Illegal moves raise `BookingStateError` -> HTTP 409. State-specific rules: only PENDING accepts payment; check-in needs room ready; check-out needs full payment; no cancel after check-in. Cancelled/Checked-out are terminal. |
| **State (rooms)** | `room_state.py` | `Available -> Reserved -> Occupied -> Needs Cleaning -> Available` is persisted on each room. |
| **Strategy (pricing)** | `pricing_strategies.py` | Standard, weekend, and peak-occupancy rules share one pricing interface. Tax and surcharge rates are persisted and configurable. |

Pattern collaboration on `POST /bookings/{id}/payments` (card):
`Controller -> Facade.pay_booking -> State.can_accept_payment -> Strategy.pay -> Booking.confirm() (State: PENDING->CONFIRMED) -> Subject.notify(PAYMENT_RECEIVED, BOOKING_CONFIRMED) -> Email/SMS/InApp`.

## Lifecycle

```
PENDING --pay--> CONFIRMED --room-ready--> (room_ready=true) --check-in--> CHECKED_IN --check-out--> CHECKED_OUT
   \                \
    +--- cancel -----+--> CANCELLED (refund via the original Strategy)
```

## Endpoints (`/api/v1`)

| Method | Path | Purpose |
|---|---|---|
| GET | `/catalog`, `/rooms`, `/rooms/availability?room_type&check_in&check_out` | reference data |
| POST/PATCH/DELETE | `/rooms`, `/rooms/{id}` | Admin room CRUD |
| POST | `/rooms/{id}/cleaned` | Housekeeping completes cleaning |
| POST | `/bookings` | create (Builder) -> `PENDING` |
| GET | `/bookings/{id}` | booking incl. `allowed_actions` for the UI |
| PATCH | `/bookings/{id}` | modify a PENDING booking |
| POST | `/bookings/{id}/payments` | body `{method: cash_on_delivery\|card\|online, ...}` |
| POST | `/bookings/{id}/room-ready` \| `/check-in` \| `/check-out` \| `/cancel` | lifecycle actions |
| GET | `/bookings/{id}/notifications` | what the observers sent |
| GET/PATCH | `/guest-requests`, `/guest-requests/{id}` | reception request queue |
| GET/PATCH | `/pricing-rules`, `/pricing-rules/{rule}` | Admin pricing configuration |
| GET/POST/PATCH/DELETE | `/staff`, `/staff/{id}` | Admin staff management |
| GET | `/analytics` | occupancy, paid revenue, booking count, top room type |
| GET | `/housekeeping/notifications` | housekeeping observer queue |
| POST | `/auth/guest/register`, `/auth/guest/login` | Guest account creation and sign-in |
| POST | `/auth/staff/login` | Role-specific staff sign-in (`receptionist`, `housekeeping`, `admin`) |

Errors share one shape: `{"error": {"type", "message"}}` with 401 (bad credentials), 402 (payment declined),
403 (wrong role/inactive staff), 404, 409 (illegal state / no availability / duplicate account), 422 (validation).

Demo accounts (guest accounts and staff credentials, seeded on first start):

| Portal | Email | Password |
|---|---|---|
| Guest | `guest@example.com` | `guest123` |
| Front desk | `reception@example.com` | `frontdesk123` |
| Housekeeping | `housekeeping@example.com` | `housekeeping123` |
| Admin | `admin@example.com` | `admin123` |

Demo magic values: card numbers ending `0002` are declined; online token `fail` is declined.

## Frontend pages

* `/` — public landing page with a live booking preview, PKR room rates and add-ons, pattern feature cards, steps, and footer
* `/register.html` — guest account signup (split-screen auth layout; stored in SQLite with PBKDF2-hashed passwords)
* `/guest-login.html`, `/receptionist-login.html`, `/housekeeping-login.html`, `/admin-login.html` — dedicated split-screen sign-in pages per role, each with a one-click demo button
* `/login.html` — sign-in hub with role cards and instant demo buttons for all four portals
* `/guest.html` — guest booking, payment, cancellation, and notifications
* `/dashboard.html` — front desk booking, payment, lifecycle, and guest-request queue
* `/housekeeping.html` — rooms needing cleaning and mark-cleaned actions
* `/admin.html` — analytics, room/staff CRUD, and pricing-rule configuration

Guest accounts and staff logins are verified by the API. The selected role is also persisted in
`localStorage`; sensitive APIs accept `X-User-Role`, with missing headers kept compatible for the
local demo/tests, while supplied wrong roles receive HTTP 403.

## Simplifications (production notes)
* Payment gateways, email and SMS are simulated. Replace the strategy `pay()` bodies and `_PersistingNotifier.update()`.
* Login endpoints verify email/password and issue no session token; `X-User-Role` remains a lightweight demo guard. Replace it with signed tokens/cookies for production.
* Check-in is not date-restricted so the demo can run in one sitting. PENDING bookings hold a room until paid or cancelled; add an expiry job if needed.
* Allocation is race-safe enough for SQLite demos; for PostgreSQL use `SELECT ... FOR UPDATE` or an exclusion constraint.
