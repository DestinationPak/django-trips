# Status events

When the `status` of a saved trip or booking changes, the package records who changed it and why, and sends a signal.

| | Trips | Bookings |
|---|---|---|
| History | `trip.status_events` (`TripStatusEvent`) | `booking.status_events` (`BookingStatusEvent`) |
| Signal | `trip_status_changed` | `booking_status_changed` |
| Set the status | `trip.set_status(...)` | The booking services, such as `confirm_trip_booking()` |

## Say who and why

```python
from django_trips.choices import TripStatus

trip.set_status(TripStatus.DRAFT, changed_by=user, reason="Road closed")
```

Changing `trip.status` and calling `save()` is recorded too, but with no user and no reason, which reads as an
automatic change. `changed_by` also becomes empty when that user is deleted.

## React to a change

Each signal sends `trip` or `booking`, with `old_status`, `new_status`, `changed_by` and `reason`:

```python
from django.dispatch import receiver

from django_trips.models import TripBooking
from django_trips.signals import booking_status_changed


@receiver(booking_status_changed, sender=TripBooking)
def tell_the_guest(sender, booking, old_status, new_status, **kwargs):
    ...
```

To record the history somewhere else, disconnect the default:

```python
from django_trips.models import Trip
from django_trips.signals import log_trip_status_event, trip_status_changed

trip_status_changed.disconnect(log_trip_status_event, sender=Trip)
```

## Show the history to travelers

- Leave out `changed_by`. Which member of staff handled a booking isn't the traveler's business.
- Creating a booking records no event, so use the booking's own `created` time for the first line.
