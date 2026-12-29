# Changelog

All notable changes to this project are documented here. Format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

This file starts with `1.2.0` - the 24 releases before that (`0.2`
through `1.1.2`) predate this changelog and aren't reconstructed here to
avoid misrepresenting history from commit titles alone. See the
[tags](https://github.com/DestinationPak/django-trips/tags) and
[releases](https://github.com/DestinationPak/django-trips/releases) pages
for that history.

## [Unreleased]

## [2.17.0] - 2026-12-29

### Added
- `TripPickupLocation.pickup_time` and `days_after_departure`, for a stop the
  bus reaches later than it sets off, such as the next morning. Both are
  optional. `TripBooking.boarding_date` gives the day a guest boards. Needs a
  migration.
- `TripPackage.adults_per_room`, for a price that only holds when a room is
  full, such as a couple's room. `create_trip_booking()` then refuses adults
  who would leave a room part empty, with the error on `adults`. Empty by
  default, so existing packages still take any number of adults.
- `services.validate_adults_fill_rooms(package, adults)`, the same check on its
  own.
- The booking admin asks why a booking is cancelled, and keeps the answer in
  its status history. Left empty, it still says "Cancelled in the admin". A
  project that gives the admin its own form or its own list of fields sees no
  change. `admin.is_cancelling_booking(form)` tells such a form whether saving
  it cancels the booking.

## [2.16.0] - 2026-12-27

### Changed
- Deleting a user keeps the trips they added and the bookings they made, and
  empties `created_by` on them. Before, it deleted those trips with everyone's
  bookings on them, and the user's own bookings without giving their seats
  back. Saved trips and custom trips are still deleted with their user.
  Needs a migration.
- **Check when upgrading:** `Trip.created_by` can now be empty, so code such as
  `trip.created_by.username` must allow for `None`. To delete a user's trips
  or bookings with them, as before, delete those first.

### Fixed
- `generate_trips` no longer fails at random when a list of names it picks from
  has fewer than three, as its built-in gear and category lists do.

### Documentation
- Rewrote the README around installing and using the package, and moved the
  longer parts to `docs/usage/`.

## [2.15.0] - 2026-12-26

### Added
- `validators.is_callable_phone(phone_number)`, which says whether a host
  could call a number: only digits and phone punctuation, with at least 10
  digits.

### Changed
- New bookings get a 6-digit `TripBooking.otp`, made with `secrets`, instead
  of a 4-digit one. Existing bookings keep their code and still match it, so a
  form that asks for the code should take both lengths. Needs a migration.
- `services.create_trip_booking()` raises a `ValidationError` on
  `phone_number` when nobody could call it. Bookings added or edited in the
  admin aren't checked.

## [2.14.0] - 2026-12-26

### Added
- `services.confirm_trip_booking(booking, changed_by=None)`, which confirms a
  booking that waits for an answer and records who did it. It locks the
  booking first, and raises a `ValidationError` when it is cancelled or was
  already answered, so of several requests at once only one confirms. Once
  the departure's start day has passed it raises `TRIP_HAS_LEFT`.
- `services.refuse_trip_booking(booking, reason=..., changed_by=None)`, which
  cancels a booking for a host who can't take it and gives its seats back.
  Unlike `cancel_trip_booking()`, it takes only a `PENDING` booking.

### Changed
- `BookingStatus.CONFIRMED` is documented as "the host has room for the
  group". It no longer claims that an advance was received.

## [2.13.0] - 2026-12-26

### Added
- `services.set_trip_wishlisted(user, trip, is_wished)`, which puts a trip on
  a wishlist or takes it off. Unlike `toggle_trip_wishlist()`, asking twice
  gives the same result, so a page showing an older state can't do the
  opposite of what its user asked for.

### Fixed
- `services.cancel_trip_booking()` and `services.delete_trip_booking()` lock
  the booking and read its status again before acting. Before, several
  requests at once each gave the seats back, and a cancel could overwrite a
  booking the host had just confirmed.
- The admin's booking and departure pages lock the row before saving it. Two
  staff cancelling a booking at once gave its seats back twice, and an edit
  saved as a guest cancelled could undo the cancel.
- Saving a departure, on its own page or the trip's, keeps the current
  `booked_seats` unless someone edited it. Before, it put back the count the
  page was opened with, losing any booking or cancel made since.

### Changed
- `cancel_trip_booking()` no longer saves other unsaved changes on the booking
  passed to it. Save them first.
- `booking_status_changed` receivers get a freshly loaded booking on a cancel,
  not the object passed to `cancel_trip_booking()`.
- Cancelling or deleting a booking that is already deleted raises
  `TripBooking.DoesNotExist`.

## [2.12.0] - 2026-12-24

### Added
- `CustomTrip.note`, anything else the traveler wants their plan to take into
  account, up to 500 characters. It is optional and empty on existing custom
  trips. It adds one column (migration 0022).

## [2.11.0] - 2026-12-24

### Added
- `TripBooking.accepted_refund_schedule`, the trip's refund steps when the
  guest booked. `create_trip_booking()` saves them by itself. Bookings made
  before this release, or added in the admin, have none. It adds one nullable
  column (migration 0021).
- `TripBooking.refund_schedule`, the steps that apply to a booking: the saved
  ones, or the trip's current ones when none were saved. Read it instead of
  `booking.schedule.trip.refund_schedule`.

### Changed
- `Host.refund_schedule` and `CancellationPolicy.refund_schedule` refuse steps
  of the wrong shape when saved through a form, such as the admin. Each step
  needs a `label`, `min_hours_before_departure` (0 or more) and
  `refund_percent` (0 to 100). Values already saved aren't touched.

## [2.10.0] - 2026-12-24

### Added
- `TripBooking.accepted_terms_date`, the date of the terms the guest agreed
  to, set through `create_trip_booking(accepted_terms_date=...)`. It is
  optional: without it, and on bookings made before this release, it is empty.
  It adds one nullable column (migration 0020).

## [2.9.2] - 2026-12-24

### Fixed
- A booking added in the admin now takes its seats, through the new
  `services.take_booking_seats()`. Before, `TripSchedule.booked_seats` left it
  out, so the departure looked emptier than it was, and cancelling or deleting
  the booking gave back seats it had never taken. The admin still lets staff
  add a booking to a full departure. Departures that already hold such bookings
  are not corrected: check their `booked_seats` by hand, since staff can also
  edit that number directly. If you raised it by hand after adding a booking,
  stop doing so.

## [2.9.1] - 2026-12-22

### Changed
- The admin no longer shows `TripSchedule.is_per_person_price`, on the schedule
  page or in the schedules table on the trip page. `create_trip_booking()`
  always charges per person and never read it, so changing it did nothing. The
  model field and its migration are unchanged.

## [2.9.0] - 2026-12-20

### Added
- `Trip.free_under_age` (default `0`) and `Trip.child_max_age` (default `17`):
  children younger than the first travel free, and anyone older than the second
  books as an adult. The defaults keep every child on the child price. A child
  is at most 17, and `create_trip()`, `update_trip()` and the admin refuse a
  free age that reaches past the oldest child.
- `TripBooking.children_ages`, and a `children_ages` argument on
  `create_trip_booking()`. When given, it must hold one age per child, from 0 to
  the trip's `child_max_age`, and children under `free_under_age` pay nothing.
  They still take a seat. Left out, every child pays, as before. The admin's
  add form checks the ages the same way. Migration `0019_child_ages`.

## [2.8.0] - 2026-12-18

### Added
- `TripBooking.objects.upcoming()`, `past()` and `cancelled()` sort a
  traveler's bookings by state. A trip under way stays in `upcoming()` until
  its last day, and so does a booking with no date yet.
- `TripBooking.objects.state_counts()` returns how many bookings are upcoming,
  past and cancelled, in one query.
- `TripBooking.objects.with_trip_day()` annotates each booking's first and last
  trip days, from its schedule or its `target_date`.

## [2.7.0] - 2026-09-26

### Added
- `CustomTripDuration` gains `DAY_TRIP` (`"1"`), `DAYS_2_3` (`"2_3"`) and
  `CUSTOM`. With `CUSTOM`, the new `CustomTrip.custom_days` holds the number of
  days, from 1 to `DJANGO_TRIPS_CUSTOM_TRIP_MAX_DAYS` (default `14`); any other
  length must leave it empty. Migration `0018_customtrip_lengths`.
- `CustomTrip.day_range()`: the fewest and most days the traveler's answer
  allows, so installers don't keep their own table of lengths.

## [2.6.0] - 2026-09-26

### Added
- `DJANGO_TRIPS_CUSTOM_TRIP_MAX_TRAVELERS` (default `20`): `CustomTrip.clean()`
  now rejects a party of more people than this.

### Changed
- `CustomTrip.clean()` rejects a `target_month` before the current month and an
  exact `start_date` before today.

### Fixed
- `mark_custom_trip_drafted()`, `mark_custom_trip_failed()`,
  `restart_custom_trip_drafting()` and `revise_custom_trip_plan()` checked the
  status on the caller's copy of the trip and saved every field back, so a late
  or duplicate drafting run could overwrite a trip another run had already
  finished. They now lock and re-read the row, check the status there, write
  only the fields they change, and merge `metadata` into what the row holds.

## [2.5.0] - 2026-09-26

### Added
- `revise_custom_trip_plan()`: replaces a drafted custom trip's plan, title
  and estimate with a revised version (for example after a traveler asks for
  a change), merging any new `metadata`. It only acts on a `DRAFTED` trip and
  raises `ValidationError` (`PLAN_NOT_REVISABLE`) otherwise. The trip keeps
  its `drafted_at`; keeping earlier versions is up to the installing project.

## [2.4.0] - 2026-09-25

### Added
- `CustomTrip`: a private trip a traveler asks to have planned, holding their
  answers (region, dates, party, transport, food, pace, interests), the drafted
  plan, the host trips it was drafted from, and a hidden price estimate and
  drafting metadata for staff. Migration `0017_customtrip`.
- Services: `create_custom_trip()`, `get_source_trips()` (published, active
  trips in the chosen region and every level below it, down to towns),
  `mark_custom_trip_drafted()`, `mark_custom_trip_failed()` and
  `restart_custom_trip_drafting()`.
- `CustomTrip.objects.for_user()` and `.drafting()`.
- A read-only `CustomTrip` admin.
- `CustomTripFactory` in `django_trips.tests.factories`.
- Optional settings for installers: `DJANGO_TRIPS_CUSTOM_TRIP_REFERENCE_PREFIX`
  (default `CT`), `DJANGO_TRIPS_CUSTOM_TRIP_REFERENCE_ATTEMPTS` (default `10`),
  and `DJANGO_TRIPS_CUSTOM_TRIP_CHILD_MIN_AGE`/`_CHILD_MAX_AGE` (defaults `2`
  and `11`), the age range accepted for a child.

## [2.3.1] - 2026-09-25

### Fixed
- Giving seats back crashed on MySQL when a booking's party was larger
  than the departure's `booked_seats` (for example a booking made before
  seats were counted): `booked_seats` is unsigned, so the subtraction
  overflowed before the floor at zero could apply. The seats are now
  given back as `Greatest(booked_seats, party) - party`, which never goes
  below zero.

## [2.3.0] - 2026-09-25

### Added
- A `check_cancellable` keyword on the cancel service. Staff tools pass
  `cancel_trip_booking(..., check_cancellable=False)` to cancel a booking in any live status, not only one a guest
  could still cancel.
- `delete_trip_booking()`: deletes a booking, first giving its seats back unless it was
  already cancelled.

### Fixed
- The admin changed a booking's status or deleted it without touching
  capacity, so seats were lost for good. Cancelling or deleting in the
  admin (including the bulk delete action) now goes through the services,
  a cancelled booking can't be reopened, and `schedule`, `adults` and `children` are read-only on an
  existing booking.

## [2.2.0] - 2026-09-25

### Fixed
- `create_trip_booking()` accepted any departure of the trip, including a
  draft, cancelled, full or already departed one. It now reads the
  schedule through `TripSchedule.objects.bookable()` under the same row
  lock and raises `ValidationError({"schedule": ...})` otherwise.

## [2.1.0] - 2026-09-25

### Added
- `django_trips.services.cancel_trip_booking()`: cancels a `PENDING` or
  `WAITING_PAYMENT` booking, records `changed_by`/`reason` on its status
  history, and gives its `adults + children` seats back to the schedule.
  `booked_seats` never drops below zero. Raises `ValidationError` for any
  other status.

### Fixed
- Cancelling a booking never gave its seats back, so `booked_seats` only
  ever went up and a schedule could show as sold out with free seats.
  Cancel through `cancel_trip_booking()`; `TripBooking.cancel()` still
  only changes the status.

## [2.0.0] - 2026-09-25

The package now ships the trips domain only: models, querysets, services,
admin and migrations. Build your own API on `django_trips.services`,
`django_trips.locations` and the model querysets (see the README's
"Business rules"). Pin `django-trips<2` to keep the old API.

### Removed
- `django_trips.api`: every view, serializer, filter, paginator and schema
  annotation, deprecated since 1.3.0.
- `django_trips.urls` and `django_trips.views`, so the package no longer
  mounts any URLs.
- `Trip.get_absolute_url()` and the `DJANGO_TRIPS_URL_NAMESPACE` setting:
  the method reversed a URL inside the removed API. Build a trip's URL from
  your own routes.
- `django_trips.tests.factories.AuthenticatedUserTestCase`, a JWT login
  helper only the API tests used.
- The `djangorestframework`, `djangorestframework_simplejwt`,
  `drf-spectacular`, `django-filter`, `PyJWT` and `PyYAML` dependencies.
  `djangorestframework` may still be installed, because
  `django-config-models` depends on it.

## [1.4.0] - 2026-09-25

### Added
- `TripSchedule.objects.bookable()`: upcoming, published departures,
  soonest first.
- `TripReview.objects.verified()`: reviews cleared for display and for
  the review count.
- `TripBooking.objects.matching_guest(number, otp=..., email=...)`: the
  guest booking lookup, never on `number` alone.
- `django_trips.services.toggle_trip_wishlist(user, trip)`.
- `django_trips.locations.trips_booked_to(location)`: a destination's
  trips, rolled up from its children when it's a REGION.

### Changed
- The API views and serializers now call these instead of repeating the
  rules inline, so API behaviour is unchanged.

## [1.3.0] - 2026-09-25

### Added
- `django_trips.services` now holds the booking and trip rules that used to
  live only inside the API serializers: `create_trip_booking()` (selection
  checks, seat check under a row lock on the schedule, pricing,
  `booked_seats` update), `validate_trip_booking()`, `create_trip()`,
  `update_trip()` and `upsert_trip_itinerary()`. A rule failure raises
  Django's `ValidationError` keyed by field. The API serializers call these,
  so API behaviour is unchanged.
- Queryset methods: `Trip.objects.with_price()`,
  `TripSchedule.objects.with_price()`, and `with_trip_counts()` on
  categories, trust badges and hosts.
- `django_trips.locations` with `expand_destination_slugs()` (moved from
  `api/filters.py`, still importable there) and
  `destinations_with_trip_counts()`.
- `Trip.difficulty` - an optional choice field (`EASY`, `MODERATE`,
  `CHALLENGING`) backed by a new `Difficulty` choices class in
  `choices.py`. Blank means unrated.
- `Trip.is_private` - a boolean marking a trip that runs for one
  booking party only, never as a shared departure. Defaults to
  `False`.
- Both fields ship in migration `0016_trip_difficulty_is_private`, so
  existing installs need to run `migrate` on upgrade, and both are
  filterable in the trip admin changelist. Neither is exposed through
  the API serializers or filters yet.

### Deprecated
- `django_trips.api` (views, serializers, filters, pagination, schema) and
  `django_trips.urls`. Importing `django_trips.api` now emits a
  `DeprecationWarning`. Both are removed in 2.0.0, which ships the domain
  only; build your own API on `django_trips.services` and the querysets.

### Changed
- Dropped the `djangorestframework` ceiling entirely (`>=3.16,<3.17` to
  `>=3.16`). The ceiling was blocking consumers from picking up 3.17.2's
  fix for GHSA-2m8g-3cmr-wg3w (a bypass of Django's
  `DATA_UPLOAD_MAX_MEMORY_SIZE` when parsing oversized JSON/urlencoded
  bodies through DRF's `request.data`) and GHSA-g47c-3xmw-q6m2
  (`AdminRenderer` disclosing GET-protected data on an invalid write
  request), and DRF has no known-breaking major version to guard
  against right now, so a floor is enough - consumers can resolve
  whatever DRF version they actually want.

## [1.2.2] - 2026-08-29

### Changed
- Migrated packaging from `setup.py`/`setup.cfg`/`MANIFEST.in` to a single
  `pyproject.toml` (PEP 621), and moved the importable app to `src/
  django_trips/` (the throwaway dev project shell is now `devsite/`,
  renamed from `django-trips/` to stop the two from being confused with
  each other or with the published package).
- `__version__` is now derived from the git tag at build time via
  `setuptools-scm`, instead of being a hand-maintained string in
  `__init__.py` that the release workflow patched with `sed`. The release
  workflow now fails outright if the tag doesn't match the version
  setuptools-scm computes, rather than silently patching around a mismatch.
- Runtime and dev dependencies are declared once, in `pyproject.toml`
  (`[project.dependencies]` / `[project.optional-dependencies] dev`/`docs`)
  - `requirements.txt`/`requirements-dev.txt` are gone, and CI/Docker both
    install via `pip install -e ".[dev]"` instead.
- `.dockerignore` was leftover Node/JS cookiecutter boilerplate
  (`node_modules`, `.eslintrc.json`, `.npmignore`, `commitlint.config.js`)
  that also excluded `README.md`/`LICENSE` from the build context - broken
  now that `pyproject.toml` needs both present to build package metadata.
  Replaced with a Python-appropriate ignore list.
- Removed `default_app_config` from `django_trips/__init__.py` - dead
  code since Django 3.2 (this package requires Django>=4.2), superseded
  by `apps.py`'s own `AppConfig` auto-discovery.

### Fixed
- **The `Unit Tests` CI workflow's "run tests" step was running
  `python -m run_lint.py` (a copy-paste of the `Quality` workflow's lint
  command) instead of `pytest` - this package's test suite has never
  actually run on a pull request.** `django_hotels` and `django_rentals`
  both had this exact bug already fixed; it was still live here.
- The `Quality` workflow's own pylint step (`python -m run_lint.py`) was
  invalid syntax - `-m` takes a module name, not a filename, so it raised
  `ModuleNotFoundError` on every run and pylint never actually executed.
- `run_lint.py` was passing all of its pylint flags as one joined string
  instead of separate list items, so `--load-plugins pylint_django` and
  `--django-settings-module` were silently never applied - Django-specific
  lint checks have never actually been active.
- `.pylintrc` set `suggestion-mode`, an option pylint 4.x removed; every
  lint run errored on an unrecognized option.
- `setup.py` and `setup.cfg` had drifted to disagree with each other -
  `setup.py` (which actually took effect, since it called `setup()` with
  explicit kwargs rather than deferring to `setup.cfg`) pointed
  `url` at `github.com/DestinationPak/django-trips`, while `setup.cfg`'s
  unused `url` still pointed at `github.com/awaisdar001/django-trips`, a
  stale pre-org-transfer URL. `pyproject.toml` now has one `url`, matching
  the actual git remote and README.
- `[tool.setuptools.packages.find]`'s `exclude` alone doesn't stop
  PEP 621's default `include-package-data = true` (combined with
  setuptools-scm's git-file-finder) from sweeping every git-tracked file
  under a found package's directory into the wheel as package data -
  `django_trips.api.tests`/`django_trips.management.tests` (this
  package's own internal test suites, not documented as consumer-facing)
  were leaking into the built wheel despite being listed under `exclude`.
  `include-package-data` is now explicitly disabled; `django_trips.tests`
  (the factories module, which *is* documented as consumer-facing and
  mirrored by `django_hotels`/`django_rentals`) still ships as intended.
- Removed the `Makefile`'s `publish.test`/`publish.prod` targets - a
  second, local release path that both duplicated `release.yaml`'s CI
  pipeline via a deprecated `setup.py sdist bdist_wheel` invocation and
  bypassed its version-gate and PyPI Trusted Publishing (OIDC) entirely in
  favor of a locally-stored token. It also predated the `src/` layout
  migration and would have deleted the real package (`rm -rf
  src/django_trips`) if run today.

### Added
- This `CHANGELOG.md` itself - none existed before, despite 24+ prior
  PyPI releases.
- `.github/dependabot.yml` (pip + github-actions ecosystems, weekly) -
  `django_hotels`/`django_rentals` both already had this, trips didn't.
- `pyproject.toml`'s `docs` extra (`sphinx`, `myst-parser`, `furo`) and a
  `docs/` Sphinx scaffold, publishable to Read the Docs.
- `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md` (Contributor Covenant), and
  `SECURITY.md` (vulnerability disclosure process).
- A `Development Status :: 4 - Beta` classifier - previously absent
  entirely, despite being one of the most visible fields on a package's
  PyPI page.

## [1.2.1]

### Fixed
- `setup.py` now actually packages `api/`, `migrations/`, and
  `management/` - its `find_packages()` call was missing them, so
  installs from `1.2.0` and earlier shipped an incomplete package.

## [1.2.0]

### Added
- `Location` split into `AbstractLocation` + `Location(AbstractLocation)`,
  and made swappable via `swapper` - the same mechanism `django_hotels`
  and `django_rentals` mirror one vertical over each.
- `DATABASES` is now configurable via a `DATABASE_ENGINE` env var
  (defaulting to SQLite), matching the pattern well-known reusable Django
  apps use.

### Fixed
- The test suite now actually uses SQLite instead of requiring a running
  MySQL server - nothing in this package's models/migrations is
  MySQL-specific.
- `docker-compose.yml`'s `web` service no longer hardcodes
  `DATABASE_ENGINE=mysql`, which had been silently overriding the
  SQLite-by-default configurability above.
