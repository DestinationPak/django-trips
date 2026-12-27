# Custom locations

`Trip.departure`, `Trip.destination`, `Trip.locations` and the other location fields point to
`django_trips.Location`, a model with a name, coordinates, a type and a parent, so towns can sit inside regions. If your project already has a location or city
model, use that one instead, so the same places aren't stored twice.

## Settings

Both are optional.

| Setting | Default | What it does |
|---|---|---|
| `DJANGO_TRIPS_LOCATION_MODEL` | `"django_trips.Location"` | The model used for locations, as `"app_label.ModelName"` |
| `DJANGO_TRIPS_LOCATION_ADAPTER` | `"django_trips.location_adapter.LocationAdapter"` | The class that reads a location's fields |

**Set the model before your first `migrate`.** Like `AUTH_USER_MODEL`, it decides which table the foreign keys
point to. Changing it later doesn't move existing rows: you would have to write that data migration yourself.

## Build a new model

Inherit `AbstractLocation`. It already has every field and method the package reads, so no adapter is needed:

```python
# myapp/models.py
from django.db import models
from django_trips.models import AbstractLocation


class City(AbstractLocation):
    country_code = models.CharField(max_length=2, default="PK")
```

```python
# settings.py
DJANGO_TRIPS_LOCATION_MODEL = "myapp.City"
```

## Use a model you already have

Its field names don't have to match. Write an adapter for the ones that differ:

```python
# myapp/locations.py
from django_trips.location_adapter import LocationAdapter


class CityAdapter(LocationAdapter):
    def get_name(self, location):
        return location.title

    def get_lat(self, location):
        return location.latitude
```

```python
# settings.py
DJANGO_TRIPS_LOCATION_MODEL = "myapp.City"
DJANGO_TRIPS_LOCATION_ADAPTER = "myapp.locations.CityAdapter"
```

The methods you can override are `get_name`, `get_slug`, `get_lat`, `get_lon`, `get_type_display`, `get_region`,
`get_travel_tips`, `get_importance` and `get_poster`.

In your own code, read a location through the adapter too, so it works with any model:

```python
from django_trips.location_adapter import get_location_adapter

name = get_location_adapter().get_name(trip.destination)
```

## What needs regions

`expand_destination_slugs()`, `destinations_with_trip_counts()` and `trips_booked_to()` in `django_trips.locations`
count a region's trips together with those of the places inside it. They need a model with `type` and `parent`, as
`AbstractLocation` has.

## Hide inactive places

If your model has a flag for inactive rows, give its manager an `active()` method. `get_active_locations_queryset()`
calls it when it exists, and otherwise returns every row.
