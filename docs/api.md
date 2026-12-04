# API reference

Interactive docs are served by the app itself: **Swagger UI** at `/api/docs/` (click **Authorize** and paste an access token to try protected endpoints), **ReDoc** at `/api/redoc/`, and the **OpenAPI schema** at `/api/schema/`.

## Endpoints

| Method | Endpoint | Auth | Description |
|---|---|---|---|
| POST | `/api/auth/register/` | — | Create an account (`role`: `guest` or `host`) |
| POST | `/api/auth/login/` | — | Get an `access` token; the refresh token is set as a cookie |
| POST | `/api/auth/refresh/` | Refresh cookie | Get a new access token; the cookie is replaced |
| POST | `/api/auth/logout/` | Refresh cookie | Revoke the refresh token and remove the cookie |
| GET / POST | `/api/auth/demo/` | — | Whether demo login is available; log in as the demo `guest`, `host` or `driver` |
| GET / PATCH | `/api/users/me/` | Bearer | View or update your profile |
| GET | `/api/properties/` | — | List listings (filters below) |
| POST | `/api/properties/` | Host | Create a listing |
| GET | `/api/properties/{id}/` | — | Listing details |
| PATCH / DELETE | `/api/properties/{id}/` | Owner | Update or delete a listing |
| POST | `/api/properties/{id}/images/` | Owner | Upload an image (multipart, max 5 MB) |
| DELETE | `/api/properties/{id}/images/{image_id}/` | Owner | Remove an image |
| GET | `/api/properties/{id}/booked-dates/` | — | Upcoming booked date ranges |
| GET | `/api/bookings/` | Bearer | Your bookings as guest and as host (`?status=`, `?property=`) |
| POST | `/api/bookings/` | Bearer | Book a property (`property`, `check_in`, `check_out`, `guests`) |
| GET | `/api/bookings/{id}/` | Guest or host | Booking details |
| POST | `/api/bookings/{id}/confirm/` | Host | Confirm a pending booking |
| POST | `/api/bookings/{id}/cancel/` | Guest or host | Cancel before check-in (refunds if paid) |
| GET | `/api/reviews/` | — | List reviews (`?property=`, `?rating=`) |
| POST | `/api/reviews/` | Guest | Review a finished, confirmed stay (`booking`, `rating` 1–5, `comment`) |
| PATCH / DELETE | `/api/reviews/{id}/` | Author | Edit or delete your review |
| GET | `/api/places/?q=` | Bearer | Find an address or landmark for a ride (`near_latitude`, `near_longitude` to prefer nearby results) |
| POST | `/api/rides/quote/` | Guest | Fare, distance and journey time (`booking`, `place`) |
| GET | `/api/rides/` | Bearer | Your rides, as guest or driver (`?booking=`, `?status=`) |
| POST | `/api/rides/` | Guest | Book a ride for a confirmed stay (see below) |
| GET | `/api/rides/{id}/` | Guest or driver | Ride details |
| POST | `/api/rides/{id}/cancel/` | Guest | Cancel up to 2 hours before pickup (refunds if paid) |
| GET | `/api/rides/open/` | Driver | Paid rides waiting for a driver, soonest first |
| POST | `/api/rides/{id}/accept/` | Driver | Take a waiting ride |
| POST | `/api/rides/{id}/complete/` | Driver | Mark your ride done, once it has started |
| POST | `/api/payments/checkout/` | Guest | Start Stripe Checkout for a `booking` or a `ride`; returns `checkout_url` |
| GET | `/api/payments/` | Bearer | Payments for your bookings (as guest or host) and your rides |
| POST | `/api/payments/webhook/` | Stripe signature | Stripe event receiver |
| POST | `/api/tasks/run/` | `Bearer <CRON_SECRET>` | Run the scheduled tasks (see below) |

Send the access token as `Authorization: Bearer <token>`. Access tokens last 15 minutes. Register and login are limited to 10 requests per minute.

The refresh token never appears in a response body. Logging in sets it as the `keyhouse_refresh` cookie:
- **HttpOnly:** scripts on the page can't read it.
- **SameSite=Strict:** other sites can't make the browser send it.
- **Path `/api/auth/`:** it isn't sent with other API calls.
- **Secure:** HTTPS only, except in local development (`REFRESH_COOKIE_SECURE`).

It lasts 7 days and works once: each refresh returns a new one and revokes the old, so a stolen copy stops working as soon as either copy is used. Outside a browser, keep the cookie with a cookie jar, for example `curl -c jar -b jar`.

**Listing filters:** `city`, `country`, `min_price`, `max_price`, `guests` (minimum capacity), `check_in` + `check_out` (only show available listings), `search` (title/description/location) and `ordering` (`price_per_night`, `average_rating`, `-created_at`, ...). Each listing includes `average_rating` and `review_count`.

**Booking rules:** check-in can't be in the past, stays are 1–90 nights, guest count can't exceed the listing's limit, hosts can't book their own listings, and dates can't overlap an existing pending or confirmed booking (check-out day is free for the next guest). The total price is calculated by the server.

## Rides

Guests with a **confirmed** stay can book rides to or from it, driven by Keyhouse's own drivers. Driver accounts and their vehicles are created by staff in the admin (role *Driver*, then **Rides → Vehicles**); nobody can sign up as a driver.

1. **Find the other end** with `GET /api/places/?q=Lisbon airport`. Results come from OpenStreetMap; search when the guest submits, not on every keystroke, as its usage policy requires.
2. **Get a price** with `POST /api/rides/quote/` `{"booking": 7, "place": {...}}`.
3. **Book** with `POST /api/rides/`:
   ```json
   {"booking": 7, "direction": "to_stay", "place": {"label": "...", "latitude": "-1.319200", "longitude": "36.927500"},
    "pickup_at": "2026-12-07T14:30", "passengers": 2, "notes": "Flight KQ 101"}
   ```
   A `pickup_at` without an offset is the stay's local time (the listing's `timezone`). Responses always include the offset, e.g. `2026-12-07T14:30:00+03:00`.
4. **Pay** with `POST /api/payments/checkout/` `{"ride": id}`. Once Stripe confirms the payment, the ride waits for a driver.

**Ride rules:** pickup must be on a day of the stay and at least 3 hours ahead; passengers can't exceed the stay's guests (or 6); trips are limited to 150 km. Fares are a base price plus a rate per kilometre, using straight-line distance × 1.3 for roads, with a minimum fare; all are settings (`RIDE_*`). A listing offers rides once its address has been located (`rides_available`), which happens automatically when it's saved, and it has a `timezone`.

**Statuses:** `pending` (awaiting payment, 30 minutes) → `requested` (finding a driver) → `accepted` (driver and car shown to the guest) → `completed`. A ride is `cancelled` when the guest cancels (up to 2 hours before pickup), when its stay is cancelled, when it isn't paid in time, or when no driver accepts it by an hour before pickup. `cancel_reason` says which. Paid rides are refunded in full in every case.

**Drivers** can't be double-booked: accepting checks the driver's other rides, including a 15-minute break between them, while holding a lock on the driver, and a lock on the ride stops two drivers taking it. The shared demo driver only sees demo guests' rides.

## Testing payments locally

1. Create a free Stripe account and copy the **test** secret key into `STRIPE_SECRET_KEY` in `.env`.
2. Install the [Stripe CLI](https://docs.stripe.com/stripe-cli) and forward webhooks to your local server:
   ```bash
   stripe login
   stripe listen --forward-to localhost:8000/api/payments/webhook/
   ```
   Put the `whsec_...` secret it prints into `STRIPE_WEBHOOK_SECRET`, then restart the server.
3. Create a booking, `POST /api/payments/checkout/` with its id, open the returned `checkout_url` and pay with test card `4242 4242 4242 4242` (any future date, any CVC).

When Stripe reports the payment, the booking becomes **confirmed**. Cancelling a paid booking refunds it in full. Card details only ever go to Stripe.

## Scheduled tasks

A pending booking that is not paid within `BOOKING_PAYMENT_WINDOW_MINUTES` (default 60) stops holding its dates automatically and is reported as cancelled, and lapsed rides show as cancelled straight away too. What does need a schedule is recording that and, for paid rides no driver accepted, **sending the refund**.

Run `python manage.py run_scheduled_tasks` from cron, or, on hosts without cron, set `CRON_SECRET` and have an external scheduler call `POST /api/tasks/run/` with `Authorization: Bearer <CRON_SECRET>` ([Render setup](deploy-render.md#scheduled-tasks-for-rides)).
