# Architecture

django-trips ships models, querysets, business rules (`services.py`) and admin. It has no API, views or URLs (the DRF API was removed in 2.0.0): each project builds its own endpoints on the services and querysets.

## Domain model

Everything hangs off `Trip` (`django_trips/models.py`).

- `Trip` → `Host` (organizer) → `HostType`, `HostRating`.
- `Trip` → `Category`, `Facility`, `Gear`: M2M lookup models sharing `ActiveQuerySet`/`is_active` filtering (`managers.py`).
- `Trip` → `TripAvailability`, a recurrence rule (DAILY/WEEKLY/MONTHLY/FIX_DATE plus a price/seat window). `Trip.create_schedules()` expands a DAILY availability into concrete `TripSchedule` rows, one per bookable date, capped at 20 days per call; its docstring has the full flow.
- `TripSchedule` (a dated, priced, bookable instance) → `TripBooking` (one customer's booking, with a `DPT######NN`-style reference number). `BookingStatus` in `choices.py` documents the allowed transitions; use `can_be_cancelled`/`is_cancelled`, never string comparisons.
- `Trip.starting_price` is computed as the minimum `base_price` across the trip's packages, not stored. Packages aren't date-bound. `TripSchedule.additional_price`/`additional_child_price` is a flat per-date surcharge on top of the booked package, resolved by `get_effective_price()` (`services.py`). `Trip.free_under_age` and `child_max_age` decide which children travel free and who books as a child, applied by `create_trip_booking()` from the ages it is given. See `docs/usage/pricing.md`.
- Three separate review concepts, don't conflate them:
  - `TripReview`: an individual per-trip rating breakdown. The public count is `TripReview.objects.verified()`, not every row.
  - `TripReviewSummary`: a curated one-to-one rollup per trip, not computed from `TripReview`.
  - `Testimonial`: freeform site-wide marketing quotes, not tied to a trip.
- `CancellationPolicy`/`RefundPolicy` are `ConfigurationModel` (django-config-models) singletons for the default; `Trip.cancellation_policy`/`refund_policy` prefer the host's own policy when set. `Trip.refund_schedule` works the same way and gives today's refund steps. For a booking, read `TripBooking.refund_schedule`: the steps saved when the guest booked, or the trip's when none were.
- `TripWishlist` is a `(user, trip)` join (unique together), set by `services.set_trip_wishlisted()` or flipped by `services.toggle_trip_wishlist()`.
- `CustomTrip` is a traveler's request for a private trip: their answers, the drafted `plan` (JSON), the `source_trips` it was drafted from, and a `DRAFTING`/`DRAFTED`/`FAILED` status. This package never drafts the plan; the installing project does and records the result through the services. `estimate_min`/`estimate_max` and `metadata` are staff-only and must never be served to travelers. The answers' cross-field rules live in `CustomTrip.clean()`, which `create_custom_trip()` runs.

## Links to users

Every foreign key to a user is `settings.AUTH_USER_MODEL`, never a concrete model. `created_by` on `Trip` and `TripBooking` is `SET_NULL`: a business's trips, and other people's bookings on them, must outlive the account of whoever typed them in, and a cascade would also skip the services that give seats back. `TripWishlist` and `CustomTrip` cascade, since only their user has a use for them. `CancellationPolicy` and `RefundPolicy` inherit a `PROTECT` link from django-config-models, so a user who edited one can't be deleted.

## Location is swappable

`Location` is self-referential (`parent`) to form a region hierarchy (a TOWN's parent is a PROVINCE); `Location.region` derives the display region from the parent chain.

It is also a swappable model (`swapper`, the generalized `AUTH_USER_MODEL` pattern; see `docs/usage/custom-locations.md`):

- Every FK to it (`Trip.departure`/`destination`/`locations`, `TripItinerary.location`, `TripReview.location`, `Testimonial.location`, `TripPickupLocation.location`) is declared with `swapper.get_model_name("django_trips", "Location")`, never the bare class.
- Code reaches the active model through `get_location_model()` (`models.py`), never by importing `Location`.
- Consumers read a location's fields through `django_trips.location_adapter.get_location_adapter()`, so a swapped-in model only needs a `DJANGO_TRIPS_LOCATION_ADAPTER` override, not matching field names.
- `AbstractLocation` (`models.py`) is a plain abstract model (like `AbstractUser`) that an installer can inherit instead of writing a `LocationAdapter` subclass.

Not part of the adapter contract:

- The REGION rollup (`expand_destination_slugs`, `destinations_with_trip_counts`, `trips_booked_to` in `locations.py`) relies on `Location`'s own `parent`/`type`, and only works where the model has them. These are functions in `locations.py`, not manager methods, because the model is swappable.
- `get_active_locations_queryset()` (used wherever a location is chosen on create/update) calls the manager's `active()` if it exists and silently falls back to every row if not.

## Business rules

Writes live in `services.py` and reads in the querysets in `managers.py`, so every consumer's API, command or admin action behaves the same.

- `create_trip_booking()` owns booking: a phone number a host could call (`validators.is_callable_phone()`, not checked in the admin), terms (and `accepted_terms_date`, the date of the version accepted, when the project passes it), the trip's refund steps (saved in `accepted_refund_schedule`), the selection belonging to the trip (`validate_trip_booking()`, zero queries), the seat check under `select_for_update()` on a `bookable()` schedule, pricing via `get_effective_price()`, the Standard package fallback, and the `booked_seats` update.
- `take_booking_seats()` counts a booking saved outside `create_trip_booking()`; the admin's add form calls it. It never refuses a full schedule.
- `cancel_trip_booking()` (which refuses a booking that can't be cancelled unless `check_cancellable=False`) and `delete_trip_booking()` give seats back. Both lock the booking row and read its status there, never on the caller's copy, so of several requests at once only one gives them back. The admin's booking and departure pages lock their row before loading it (`LockOnSaveMixin`), and a departure keeps its current `booked_seats` unless staff edited it (`TripScheduleAdminForm`). The release is floored at zero (`Greatest(F("booked_seats"), party) - party`) because `booked_seats` is unsigned on MySQL.
- `confirm_trip_booking()` turns a `PENDING` booking into `CONFIRMED`, which means the host has room, not that anything was paid. It locks the row like a cancel, and a second confirm raises instead of passing quietly, so a caller that emails the guest does it once. It also raises once the departure's start day has passed (`TRIP_HAS_LEFT`); the start day itself is fine.
- `refuse_trip_booking()` is the host's other answer: it cancels like `cancel_trip_booking()`, sharing its code, but only a booking that is still `PENDING` on the locked row, and also after the trip has left.
- `create_trip()`/`update_trip()` own trip writes: categories are additive-only on update; the itinerary is upserted by `day_index`.
- A rule failure raises Django's `ValidationError` with a dict keyed by field, for the consumer's API to turn into its own error response.
- The admin goes through the same services: setting a booking to cancelled calls the cancel service, deletes call the delete service, and a cancelled booking can't be reopened. The reason staff give goes in the status history. Projects swap in their own booking form or field list, so the admin never relies on `cancel_reason` or `status` being on the form.
- `get_source_trips()` walks the location tree down to three levels below the chosen region, unlike `expand_destination_slugs`' single level: a traveler picks a grouping region (e.g. "Hunza & Gilgit") whose trips are booked two levels down, to towns. `mark_custom_trip_drafted()`/`mark_custom_trip_failed()` only act on a `DRAFTING` trip, so a late or duplicate drafting result can't overwrite a finished one. Every custom-trip service locks the row with `select_for_update()` and checks the status on that fresh row, never on the caller's copy, and saves only the fields it changes. `revise_custom_trip_plan()` is the only way to change a finished plan and only acts on a `DRAFTED` trip; it keeps `drafted_at` (the first draft's time) and no history, since earlier versions are the installing project's concern.

Read side:

- `Trip.objects.with_price()` / `TripSchedule.objects.with_price()`: the annotation is named `price` so `?ordering=price` can sort on it (it can't be `starting_price`, a setter-less property).
- `with_trip_counts()` on categories, trust badges and hosts.
- `TripSchedule.objects.bookable()`: upcoming and published.
- `TripReview.objects.verified()`.
- `TripBooking.objects.matching_guest()`: the guest lookup, never on `number` alone.
- `TripBooking.objects.upcoming()` / `past()` / `cancelled()`: a booking's trip day is its schedule's start date, else its `target_date`, and its end day is the schedule's end date, else the trip day (annotated as `trip_day` and `trip_end_day` by `with_trip_day()`). A booking is past once its end day is before today, so a trip under way is still upcoming. Only the dates count: a booking still `PENDING` after its trip ended is past. Upcoming and past leave out cancelled bookings; a booking with no trip day counts as upcoming and sorts last. `state_counts()` counts all three in one query from the same filters. None of these scope to a user; the caller filters to one traveler first.
