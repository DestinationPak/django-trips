# Django Trips

[![PyPI version](https://img.shields.io/pypi/v/django-trips.svg)](https://pypi.org/project/django-trips/)
[![Python versions](https://img.shields.io/pypi/pyversions/django-trips.svg)](https://pypi.org/project/django-trips/)
[![License](https://img.shields.io/pypi/l/django-trips.svg)](https://github.com/DestinationPak/django-trips/blob/main/LICENSE)
[![Unit Tests](https://github.com/DestinationPak/django-trips/actions/workflows/unit-tests.yml/badge.svg)](https://github.com/DestinationPak/django-trips/actions/workflows/unit-tests.yml)

A Django app for trips, departures, bookings and the travel data around them. It gives you the models, the
business rules (prices, seat counts, who can cancel) and the admin.

It ships no API, views or URLs. You build your own pages or endpoints on its services and querysets, so it
fits any API framework, or none.

## Requirements

- Python 3.11 or newer
- Django 4.2 to 5.2

## Installation

```bash
pip install django-trips
```

Add it to your installed apps, with `taggit`, which stores the trips' tags:

```python
# settings.py
INSTALLED_APPS = [
    # ...
    "taggit",
    "django_trips",
]
```

Then create the tables:

```bash
python manage.py migrate
```

If your project has its own location or city model, read
[Use your own location model](#use-your-own-location-model) before you run `migrate` for the first time.

## Quick start

Add a trip with one departure, then book it:

```python
from datetime import timedelta

from django.utils import timezone

from django_trips import services
from django_trips.choices import ScheduleStatus
from django_trips.models import Host, Trip, TripBooking, TripSchedule

host = Host.objects.create(name="Northern Treks", verified=True)
trip = services.create_trip(name="Three days in Hunza", host=host, duration=timedelta(days=3))

package = trip.packages.get()  # every trip gets a Standard package
package.base_price = 15000
package.base_child_price = 8000
package.save()

departs_at = timezone.now() + timedelta(days=30)
start_date = timezone.localdate(departs_at)
schedule = TripSchedule.objects.create(
    trip=trip,
    start_date=start_date,
    end_date=start_date + timedelta(days=2),
    available_seats=12,
    status=ScheduleStatus.PUBLISHED,
)

booking = services.create_trip_booking(
    trip,
    schedule,
    full_name="Ayesha Khan",
    email="ayesha@example.com",
    phone_number="+923001234567",
    target_date=departs_at,
    adults=2,
    children=1,
    terms_accepted=True,
)
booking.total_price  # 38000

services.cancel_trip_booking(booking)  # gives the seats back
```

Everything can be managed in the Django admin too, which follows the same rules.

## Models

```
Host                      the business or guide
└── Trip                  what travelers see, with its itinerary, images and reviews
    ├── TripPackage       a price tier: Standard, Budget or Premium
    └── TripSchedule      one departure: its dates and seats
        └── TripBooking   a booking by a guest or a signed-in user

CustomTrip                a traveler's request for a private trip
TripWishlist              a trip a user saved
```

## Business rules

Change trips and bookings through `django_trips.services`, so the seat count stays correct:

| Service | What it does |
|---|---|
| `create_trip(...)`, `update_trip(trip, ...)` | Save a trip with its itinerary, categories and other links |
| `create_trip_booking(trip, schedule, ...)` | Takes the seats and sets the price. Refuses a departure that is past, unpublished or full, terms that weren't accepted, and a phone number nobody could call |
| `confirm_trip_booking(booking)` | Confirms a pending booking: the host has room. It says nothing about payment |
| `refuse_trip_booking(booking, reason=...)` | Cancels a pending booking for a host who can't take it |
| `cancel_trip_booking(booking)` | Cancels a pending or unpaid booking and gives the seats back. Staff tools can pass `check_cancellable=False` to cancel a confirmed one |
| `delete_trip_booking(booking)` | Deletes a booking, giving the seats back unless it was cancelled |
| `take_booking_seats(booking)` | Counts a booking you saved without `create_trip_booking()` |
| `set_trip_wishlisted(user, trip, is_wished)` | Saves a trip for a user, or takes it off their list |

They lock the row they change, so two people can't both take the last seat. A broken rule raises Django's
`ValidationError`, keyed by field where there is one. Don't call `TripBooking.cancel()` yourself: it changes
only the status and keeps the seats.

Read through the querysets:

| Query | What it returns |
|---|---|
| `Trip.objects.active()` | Active trips of a verified host, drafts included |
| `Trip.objects.with_price()` | Trips with their cheapest package price as `price` |
| `TripSchedule.objects.bookable()` | Published departures that haven't left |
| `TripBooking.objects.matching_guest(number, email=...)` | A guest's booking, by its number and their email or `otp` |
| `TripBooking.objects.upcoming()`, `past()`, `cancelled()` | Bookings by their trip dates. Filter by user first |
| `TripReview.objects.verified()` | Reviews cleared for display |

`matching_guest` never matches on the number alone, so nobody can open a booking by guessing it.

## Users and who manages what

Every link to a user goes to your project's own user model, through Django's `AUTH_USER_MODEL`. There is
nothing extra to set. Pass `created_by=user` to `create_trip()` and `create_trip_booking()` to record who it was, and
leave it out for a guest's booking.

`Host` is the business. It has no login, and the package doesn't decide who may manage it. Link it to your
users in your own project, for example:

```python
# myapp/models.py
from django.conf import settings
from django.db import models


class HostMember(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    host = models.ForeignKey("django_trips.Host", on_delete=models.CASCADE)
```

### When a user is deleted

| What they are linked to | What happens |
|---|---|
| A trip they added | Kept, and its `created_by` becomes empty |
| A booking they made | Kept with its seats, and its `created_by` becomes empty |
| A status change they made on a trip or booking | Kept, and its `changed_by` becomes empty |
| Their saved trips and custom trips | Deleted with them |
| A change they made to the site-wide cancellation or refund policy | Blocks the deletion with a `ProtectedError`. Deactivate the user instead |

So `created_by` can be empty. Check for that before you read from it, for example
`trip.created_by.username`.

A booking still holds the guest's name, email and phone number after their account is gone, as the record of the
business that took it. If your privacy rules ask for more, clear them before you delete the user:

```python
TripBooking.objects.filter(created_by=user).update(
    full_name="Deleted guest", email="", phone_number="", message=None
)
user.delete()
```

## Use your own location model

`Location` can be replaced with a model from your project:

```python
# settings.py
DJANGO_TRIPS_LOCATION_MODEL = "myapp.City"
```

Set it **before your first `migrate`**, as with `AUTH_USER_MODEL`. [Custom locations](https://github.com/DestinationPak/django-trips/blob/main/docs/usage/custom-locations.md)
explains how to build or adapt the model.

## Demo data

To try the app with random trips, on a development database:

```bash
pip install faker
python manage.py createsuperuser
python manage.py generate_trips --batch_size=10
```

The command needs a superuser, who becomes the trips' creator, and the package's own `Location` model. To choose
the names it uses, set any of these to a list in your settings: `TRIP_DESTINATIONS`, `TRIP_DEPARTURE_LOCATION`,
`TRIP_LOCATIONS`, `TRIP_HOSTS`, `TRIP_HOST_TYPES`, `TRIP_FACILITIES`, `TRIP_CATEGORIES`, `TRIP_GEARS`,
`TRIP_TRUST_BADGES` and `TRIP_PICKUP_POINTS`. `TRIP_LOCATIONS_BY_REGION` maps each region to its places, for
example `{"Gilgit-Baltistan": ["Hunza", "Skardu"]}`.

## Documentation

- [Pricing](https://github.com/DestinationPak/django-trips/blob/main/docs/usage/pricing.md): packages, date surcharges, pickup points and children
- [Custom trips](https://github.com/DestinationPak/django-trips/blob/main/docs/usage/custom-trips.md): private trips planned for one traveler
- [Status events](https://github.com/DestinationPak/django-trips/blob/main/docs/usage/status-events.md): the history of a trip or booking, and its signals
- [Custom locations](https://github.com/DestinationPak/django-trips/blob/main/docs/usage/custom-locations.md): use your own location model
- [Architecture](https://github.com/DestinationPak/django-trips/blob/main/docs/development/architecture.md): the models and rules in detail
- [Changelog](https://github.com/DestinationPak/django-trips/blob/main/CHANGELOG.md): what changed in each version, and what to check when you upgrade

## Related packages

- [django-hotels](https://github.com/DestinationPak/django-hotels): hotels, rooms and bookings
- [django-rentals](https://github.com/DestinationPak/django-rentals): vehicle and gear rentals

All three are used by [DestinationPak](https://destinationpak.com), a platform for exploring and booking
travel in Pakistan. They don't depend on each other.

## Contributing

Bug reports, ideas and pull requests are welcome. [CONTRIBUTING.md](https://github.com/DestinationPak/django-trips/blob/main/CONTRIBUTING.md) explains how to
set up the project and open a pull request. Everyone taking part follows the
[Code of Conduct](https://github.com/DestinationPak/django-trips/blob/main/CODE_OF_CONDUCT.md).

Found a security problem? Please don't open a public issue. Follow [SECURITY.md](https://github.com/DestinationPak/django-trips/blob/main/SECURITY.md) instead.

## License

[MIT](https://github.com/DestinationPak/django-trips/blob/main/LICENSE)
