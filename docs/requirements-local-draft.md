# Requirements

> What Sequoia Drive lets people do and see, plus light non-functional targets for `local`. Product level only; design lives in [architecture.md](architecture.md).

## Index

- [1. Scope And Roles](#1-scope-and-roles)
  - [1.1 Roles](#11-roles)
  - [1.2 Core Journey](#12-core-journey)
- [2. Customer Features](#2-customer-features)
  - [2.1 Browse And Search](#21-browse-and-search)
  - [2.2 Car Detail](#22-car-detail)
  - [2.3 Account](#23-account)
  - [2.4 Booking](#24-booking)
  - [2.5 My Trips](#25-my-trips)
- [3. Admin Features](#3-admin-features)
  - [3.1 Fleet Management](#31-fleet-management)
  - [3.2 Booking Management](#32-booking-management)
  - [3.3 Dashboard](#33-dashboard)
- [4. Platform Demo Features](#4-platform-demo-features)
  - [4.1 Stack Switch](#41-stack-switch)
  - [4.2 Edge Lab](#42-edge-lab)
- [5. Screens](#5-screens)
- [6. Non-Functional Requirements](#6-non-functional-requirements)
- [7. Out Of Scope](#7-out-of-scope)
- [8. Open Questions](#8-open-questions)

---

## 1. Scope And Roles

Sequoia Drive is a car rental site: find a car, book it for some dates, manage the trip.

- It runs on one laptop first (`local`); `dev` on AWS comes later.
- It is also a learning platform, so it shows how its own edge works (section 4).
- Requirement IDs (`FR-n`, `NFR-n`) are stable; later docs and tests cite them.

### 1.1 Roles

Three kinds of people use the site.

| Role | Who | Can do |
|---|---|---|
| Guest | not signed in | browse, search, view car detail |
| Customer | signed in | everything a Guest can, plus book and manage own trips |
| Admin | signed in, staff | manage fleet and all bookings, see dashboard and Edge Lab |

### 1.2 Core Journey

The one path that must always work end to end.

1. Open the home page and pick a location and dates.
2. See the cars available for those dates.
3. Open one car and read its detail and price.
4. Sign in, or sign up.
5. Confirm the booking and see a confirmation.
6. Find the booking under My Trips, and cancel it if plans change.

## 2. Customer Features

What a Guest or Customer sees and does.

### 2.1 Browse And Search

Find cars that are free for the trip.

- **FR-1**: search by pick-up location, pick-up date and return date.
- **FR-2**: results show only cars free for the whole date range.
- **FR-3**: each result card shows photo, make and model, category, seats, daily price.
- **FR-4**: filter by category (economy, SUV, luxury, van), seats, transmission, price range.
- **FR-5**: sort by price or by newest model year.
- **FR-6**: results come in pages; an empty result shows a clear "no cars" message.

### 2.2 Car Detail

Everything needed to decide on one car.

- **FR-7**: show photos, specs (seats, transmission, fuel type, year) and a short description.
- **FR-8**: show the pick-up location and the daily price.
- **FR-9**: show a price breakdown for the chosen dates: days × daily price, fees, total.
- **FR-10**: show which dates are already taken.
- **FR-11**: a "Book" button leads to booking; a Guest is sent to sign-in first, then returned.

### 2.3 Account

A simple identity so bookings belong to someone.

- **FR-12**: sign up with name, email and password.
- **FR-13**: sign in and sign out; the session survives a page refresh.
- **FR-14**: a profile page shows name, email and driver licence number, all editable.
- **FR-15**: a booking needs a licence number on the profile.
- **FR-16**: seeded demo accounts exist for one Customer and one Admin.

### 2.4 Booking

Reserve one car for one date range.

- **FR-17**: a review page shows car, dates, location and total before confirming.
- **FR-18**: confirming creates the booking and shows a confirmation with a booking number.
- **FR-19**: two people can never hold the same car for overlapping dates.
  - The loser sees "this car was just booked" and is sent back to search.
- **FR-20**: payment is simulated: a "Pay" step that always succeeds, with no real card data.
- **FR-21**: a booking moves through clear states.

```text
PENDING --> CONFIRMED --> ACTIVE --> COMPLETED
    |            |
    +------------+--> CANCELLED
```

- Notice: cancelling is possible only before pick-up.

### 2.5 My Trips

A Customer's own bookings in one place.

- **FR-22**: list own bookings in three tabs: upcoming, past, cancelled.
- **FR-23**: each row shows car, dates, total and state.
- **FR-24**: open a booking to see its full detail.
- **FR-25**: cancel an upcoming booking; the car becomes free for those dates again.
- **FR-26**: a Customer never sees another Customer's bookings.

## 3. Admin Features

What staff see and do, behind an Admin sign-in.

### 3.1 Fleet Management

Keep the list of cars correct.

- **FR-27**: list all cars with search and a status filter.
- **FR-28**: add a car, edit its details and price, and retire it.
- **FR-29**: set a car's status: available, in maintenance, retired.
  - Cars in maintenance or retired never appear in customer search.
- **FR-30**: a car with upcoming bookings cannot be retired without a warning.

### 3.2 Booking Management

See and steer every booking.

- **FR-31**: list all bookings, filtered by state, date or customer.
- **FR-32**: mark a booking picked up (`ACTIVE`) and returned (`COMPLETED`).
- **FR-33**: cancel any booking on a customer's behalf.

### 3.3 Dashboard

A one-screen picture of the business.

- **FR-34**: show counts: total cars, cars out today, upcoming bookings, revenue this month.
- **FR-35**: show the latest 10 bookings.

## 4. Platform Demo Features

The parts that make this project a learning platform, not only a rental site.

### 4.1 Stack Switch

One UI, two backends that behave the same.

- **FR-36**: the UI shows which backend it talks to: `1java` or `2python`.
- **FR-37**: a switch in the UI changes backend with no other visible difference.
- **FR-38**: every feature in sections 2 and 3 works the same on both backends.

### 4.2 Edge Lab

An Admin page that makes the gateway's work visible.

- **FR-39**: show the current mode of each switchable part: AWS passthrough or handwritten.
  - Parts: `LoadBalancer`, `Router`, `SlidingWindowBurstRateLimiter`.
- **FR-40**: show which service instance answered recent requests.
- **FR-41**: show the active rate-limit policy: window size, limit, burst allowance.
- **FR-42**: a "send burst" button fires many requests and shows allowed vs rejected counts.
- **FR-43**: a rate-limited customer sees a friendly "too many requests, retry soon" message.

## 5. Screens

The pages `ui-web` needs to cover the features above.

| Screen | Role | Shows |
|---|---|---|
| Home / Search | Guest | search form, result cards, filters |
| Car Detail | Guest | photos, specs, price breakdown, Book button |
| Sign In / Sign Up | Guest | account forms |
| Booking Review | Customer | summary, simulated pay, confirmation |
| My Trips | Customer | own bookings, cancel |
| Profile | Customer | name, email, licence |

| Screen | Role | Shows |
|---|---|---|
| Dashboard | Admin | counts, latest bookings |
| Fleet | Admin | car list, add, edit, status |
| Bookings | Admin | all bookings, state changes |
| Edge Lab | Admin | edge modes, instances, rate-limit demo |

- Every screen has a header with the current user, the backend badge and sign-out.

## 6. Non-Functional Requirements

Kept light on purpose: `local` is one laptop and one user.

| ID | Area | Target on `local` |
|---|---|---|
| NFR-1 | Setup | one documented command per stack starts everything |
| NFR-2 | Data | SQLite, with seed data: about 20 cars, 3 locations, 2 accounts |
| NFR-3 | Speed | pages feel instant; a normal request answers in under 1 s |
| NFR-4 | Correctness | no double booking, even with two clicks at once |
| NFR-5 | Parity | both stacks pass the same contract tests |

| ID | Area | Target on `local` |
|---|---|---|
| NFR-6 | Security | hashed passwords, role checks on the server, no secrets in the repo |
| NFR-7 | Errors | every failure shows a readable message, never a blank page |
| NFR-8 | Health | each service answers `/healthz` |
| NFR-9 | Logs | each request is logged with a request ID across services |
| NFR-10 | Browser | latest Chrome on desktop; a phone-width layout that stays usable |

- Not targeted yet: high availability, scaling, load numbers, backups; those arrive with `dev`.

## 7. Out Of Scope

Left out so the first version stays small.

- Real payments, refunds, invoices and taxes.
- Email or SMS notifications.
- Reviews, ratings, favourites and promo codes.
- Insurance options, add-ons (child seat, GPS) and one-way rentals.
- Dynamic or seasonal pricing.
- Multi-language and multi-currency.
- Native mobile apps.

## 8. Open Questions

Choices that are assumed for now and can change the work.

- Pick-up and return use the same location, and dates are whole days.
- Cancelling is free any time before pick-up.
- Fees are one flat percentage on top of the daily price.
- Admin accounts are seeded only; there is no screen to create staff.
