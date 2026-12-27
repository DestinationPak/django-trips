# Pricing

A price has up to three parts, added together:

| Part | Where it is set | What it is |
|---|---|---|
| Package price | `TripPackage.base_price`, `base_child_price` | The full price per adult and per child for a tier, whatever the date |
| Date surcharge | `TripSchedule.additional_price`, `additional_child_price` | Extra for one departure, such as a holiday weekend. Usually 0 |
| Pickup surcharge | `TripPickupLocation.additional_price` | Extra per person for one pickup point |

The examples use the trip from the [quick start](https://github.com/DestinationPak/django-trips#quick-start).

Get the final price per person from `get_effective_price()`, never from the package alone:

```python
from django_trips.services import get_effective_price

get_effective_price(package, schedule=schedule)
# {"price": 15000, "child_price": 8000}
```

`create_trip_booking()` uses the same function and saves the result as the booking's `total_price`.

## The Standard package

Every trip gets a Standard package when it is first saved, at a price of 0. Set its price, and a trip with a single
price needs nothing more. A booking made without a `package` uses it.

## Children

| Field on `Trip` | Default | What it decides |
|---|---|---|
| `free_under_age` | `0` | Children younger than this pay nothing, pickup included. At 0, every child pays |
| `child_max_age` | `17` | The oldest age booked as a child. Anyone older books as an adult |

Pass each child's age when booking:

```python
from django_trips import services

trip.free_under_age = 5
trip.child_max_age = 11
trip.save()

booking = services.create_trip_booking(
    trip,
    schedule,
    full_name="Ayesha Khan",
    email="ayesha@example.com",
    phone_number="+923001234567",
    target_date=departs_at,
    adults=2,
    children=2,
    children_ages=[3, 9],
    terms_accepted=True,
)
booking.total_price  # 38000: two adults and the 9-year-old
```

A child who travels free still takes a seat. Without `children_ages`, every child pays the child price.
