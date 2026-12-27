# Custom trips

A `CustomTrip` is a private trip that a traveler asks to have planned: where, when, who is coming, transport, food
and pace. The package stores the answers and the plan. Writing the plan, by a person or a model, is up to your project.

## From request to plan

```python
from datetime import date

from django_trips import services
from django_trips.choices import (
    CustomTripDateMode,
    CustomTripDuration,
    CustomTripMeals,
    CustomTripPace,
    CustomTripTransport,
)

custom_trip = services.create_custom_trip(
    user,
    region=region,
    duration=CustomTripDuration.DAYS_6_7,
    date_mode=CustomTripDateMode.EXACT,
    start_date=date(2027, 6, 1),
    end_date=date(2027, 6, 7),
    adults=2,
    transport=CustomTripTransport.PRIVATE_DRIVER,
    pickup_point="Islamabad airport",
    meals=CustomTripMeals.BREAKFAST_DINNER,
    pace=CustomTripPace.BALANCED,
)

source_trips = services.get_source_trips(custom_trip)  # published trips in the region, to plan from

services.mark_custom_trip_drafted(
    custom_trip,
    plan=plan,
    title="A week in Hunza",
    estimate_min=None,
    estimate_max=None,
    source_trips=source_trips,
)
```

| Service | When to call it |
|---|---|
| `mark_custom_trip_drafted(...)` | The plan is written |
| `mark_custom_trip_failed(custom_trip, reason)` | The plan couldn't be written |
| `restart_custom_trip_drafting(custom_trip, stuck_after=timedelta(minutes=10))` | To try again after a failure, or when drafting has taken too long |
| `revise_custom_trip_plan(custom_trip, ...)` | To replace the plan of a drafted trip |

Each custom trip gets a reference such as `CT-482193`. `estimate_min`, `estimate_max` and `metadata` are for staff,
so don't show them to travelers. A custom trip is deleted with its user.

## Settings

All are optional.

| Setting | Default | What it controls |
|---|---|---|
| `DJANGO_TRIPS_CUSTOM_TRIP_REFERENCE_PREFIX` | `"CT"` | The start of the reference |
| `DJANGO_TRIPS_CUSTOM_TRIP_REFERENCE_ATTEMPTS` | `10` | How many random references to try before giving up on a free one |
| `DJANGO_TRIPS_CUSTOM_TRIP_CHILD_MIN_AGE` | `2` | The youngest age in `children_ages`. Younger travelers count as infants |
| `DJANGO_TRIPS_CUSTOM_TRIP_CHILD_MAX_AGE` | `11` | The oldest age in `children_ages`. Older travelers count as adults |
| `DJANGO_TRIPS_CUSTOM_TRIP_MAX_TRAVELERS` | `20` | The most people on one custom trip |
| `DJANGO_TRIPS_CUSTOM_TRIP_MAX_DAYS` | `14` | The most days with a `CUSTOM` length |
