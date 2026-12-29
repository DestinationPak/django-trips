import swapper
from config_models.admin import ConfigurationModelAdmin
from django import forms
from django.contrib import admin
from django.utils.html import format_html, format_html_join
from django.utils.safestring import mark_safe

from django_trips import services
from django_trips.choices import BookingStatus, LocationType
from django_trips.models import (
    BookingStatusEvent,
    CancellationPolicy,
    Category,
    CustomTrip,
    Facility,
    Gear,
    Host,
    HostRating,
    HostType,
    Location,
    Testimonial,
    Trip,
    TripAvailability,
    TripBooking,
    TripImage,
    TripItinerary,
    TripPackage,
    TripPickupLocation,
    TripReview,
    TripReviewSummary,
    TripSchedule,
    TripStatusEvent,
    TripWishlist,
    TrustBadge,
)



class LockOnSaveMixin:
    """
    Lock the row being saved or deleted, then load it.

    A form saves every column, so a copy loaded before another request's
    change would undo that change.
    """

    def get_object(self, request, object_id, from_field=None):
        """Load the object, locked first when the page is being submitted."""
        obj = super().get_object(request, object_id, from_field)
        if obj is None or request.method != "POST":
            return obj

        self.model.objects.select_for_update().filter(pk=obj.pk).first()
        return super().get_object(request, object_id, from_field)


# =============================================================================
# Locations
# =============================================================================


class LocationParentTypeFilter(admin.SimpleListFilter):
    """Base filter narrowing the Location changelist to children of a chosen
    parent of `location_type`. Region/Province below share the `parent` query
    param, so only one of the two is meant to be active at a time."""

    parameter_name = "parent"
    location_type = None

    def lookups(self, request, model_admin):
        parents = Location.objects.filter(type=self.location_type).order_by("name")
        return [(parent.pk, parent.name) for parent in parents]

    def queryset(self, request, queryset):
        if self.value():
            return queryset.filter(parent__id=self.value())
        return queryset


class RegionListFilter(LocationParentTypeFilter):
    title = "region"
    location_type = LocationType.REGION


class ProvinceListFilter(LocationParentTypeFilter):
    title = "province"
    location_type = LocationType.PROVINCE


class LocationChildInline(admin.TabularInline):
    """Inline listing of a Location's children (e.g. a region's cities)."""

    model = Location
    fk_name = "parent"
    extra = 0
    fields = ("name", "slug", "type", "is_active")
    show_change_link = True
    verbose_name = "Child location"
    verbose_name_plural = "Child locations"


class LocationAdmin(admin.ModelAdmin):
    """Location modal admin configuration"""

    list_display = ("name", "slug", "type", "parent")
    list_select_related = ("parent",)
    list_filter = ("is_active", "type", ProvinceListFilter, RegionListFilter)
    search_fields = ["name", "slug"]
    autocomplete_fields = ["parent"]
    prepopulated_fields = {"slug": ("name",)}
    inlines = [LocationChildInline]


# Registering LocationAdmin against django_trips.Location only makes sense
# while it's actually the active model - once DJANGO_TRIPS_LOCATION_MODEL is
# swapped, this table/model isn't migrated at all, and the fields this admin
# assumes (type/parent) belong to whatever model swapped it out instead.
if not swapper.is_swapped("django_trips", "Location"):
    admin.site.register(Location, LocationAdmin)


# =============================================================================
# Hosts
# =============================================================================


class HostRatingInline(admin.StackedInline):
    model = HostRating
    extra = 0


@admin.action(
    description="Mark selected hosts as inactive (and deactivate their trips)"
)
def deactivate_hosts(modeladmin, request, queryset):
    trips_updated = Trip.objects.filter(host__in=queryset).update(is_active=False)
    hosts_updated = queryset.update(is_active=False)
    modeladmin.message_user(
        request,
        f"Deactivated {hosts_updated} host(s) and {trips_updated} of their trip(s).",
    )


@admin.register(Host)
class HostAdmin(admin.ModelAdmin):
    """Host modal admin configuration"""

    inlines = [HostRatingInline]
    actions = [deactivate_hosts]
    list_display = ("name", "description", "verified", "is_active")
    list_filter = ("verified", "is_active")
    search_fields = ["name", "description"]
    prepopulated_fields = {"slug": ("name",)}


@admin.register(HostType)
class HostTypeAdmin(admin.ModelAdmin):
    list_display = ("name",)
    search_fields = ["name"]


# =============================================================================
# Trips (core)
# Availabilities, schedules, packages, itinerary and the photo gallery all
# hang off Trip and are edited inline on TripAdmin rather than standalone.
# =============================================================================


class TripAvailabilityAdminInline(admin.TabularInline):
    """Trip availability inline modal admin"""

    model = TripAvailability
    extra = 0


class TripImageAdminInline(admin.TabularInline):
    """Trip photo gallery inline modal admin"""

    model = TripImage
    extra = 1


class TripItineraryAdminInline(admin.StackedInline):
    """Trip itinerary inline modal admin"""

    model = TripItinerary
    extra = 0


class TripScheduleAdminForm(forms.ModelForm):
    """Keeps the seats booked or given back while the page was open."""

    def __init__(self, *args, **kwargs):
        """Send the seat count the page was opened with along with the form."""
        super().__init__(*args, **kwargs)
        if self.instance.pk and "booked_seats" in self.fields:
            self.fields["booked_seats"].show_hidden_initial = True

    def clean_booked_seats(self):
        """The count as typed, or the saved one if nobody edited it."""
        if self.instance.pk and "booked_seats" not in self.changed_data:
            return self.instance.booked_seats
        return self.cleaned_data["booked_seats"]


class TripScheduleAdminInline(admin.TabularInline):
    """Trip schedule inline modal admin"""

    model = TripSchedule
    form = TripScheduleAdminForm
    exclude = ("is_per_person_price",)
    extra = 0


class TripPackageAdminInline(admin.TabularInline):
    """Trip pricing package (tier) inline modal admin"""

    model = TripPackage
    extra = 0


class TripReviewSummaryInline(admin.StackedInline):
    model = TripReviewSummary
    extra = 0


@admin.register(Trip)
class TripAdmin(admin.ModelAdmin):
    """Trip modal admin configuration"""

    inlines = [
        TripAvailabilityAdminInline,
        TripImageAdminInline,
        TripItineraryAdminInline,
        TripScheduleAdminInline,
        TripPackageAdminInline,
        TripReviewSummaryInline,
    ]
    list_display = (
        "name",
        "host",
        "departure",
        "destination",
        "featured",
        "get_date",
    )
    list_select_related = ("host", "departure", "destination")
    list_filter = (
        "availabilities__type",
        "destination",
        "featured",
        "host",
        "difficulty",
        "is_private",
    )
    search_fields = ["name", "description", "slug", "locations__name"]
    prepopulated_fields = {"slug": ("name",)}

    def get_queryset(self, request):
        # get_date() below walks each row's availabilities; prefetch once
        # here instead of a query per row.
        return super().get_queryset(request).prefetch_related("availabilities")

    @admin.display(description="Availability Up to")
    def get_date(self, trip):
        return [availability.end_date for availability in trip.availabilities.all()]


@admin.register(TripStatusEvent)
class TripStatusEventAdmin(admin.ModelAdmin):
    """Read-only audit trail of Trip status transitions."""

    list_display = (
        "trip",
        "old_status",
        "new_status",
        "changed_by",
        "reason",
        "created_at",
    )
    list_select_related = ("trip", "changed_by")
    list_filter = ("old_status", "new_status")
    search_fields = ("trip__name", "changed_by__username", "reason")
    readonly_fields = (
        "trip",
        "old_status",
        "new_status",
        "changed_by",
        "reason",
        "created_at",
    )


admin.site.register(CancellationPolicy, ConfigurationModelAdmin)


# =============================================================================
# Trip sub-entities
# Availability windows, dated schedules, pricing tiers, per-schedule pickup
# points, and the day-by-day itinerary - also manageable standalone.
# =============================================================================


@admin.register(TripAvailability)
class TripAvailabilityAdmin(admin.ModelAdmin):
    list_display = ("trip", "type", "price", "start_date", "end_date")
    list_select_related = ("trip",)
    list_filter = ("type", "start_date", "end_date")


@admin.register(TripSchedule)
class TripScheduleAdmin(LockOnSaveMixin, admin.ModelAdmin):
    """Trip schedule admin configuration"""

    form = TripScheduleAdminForm
    list_display = (
        "trip",
        "status",
        "additional_price",
        "additional_child_price",
        "start_date",
        "end_date",
    )
    list_select_related = ("trip",)
    list_filter = (
        "start_date",
        "end_date",
        "status",
        "additional_price",
    )
    search_fields = ("trip__name", "status")
    raw_id_fields = ("trip",)
    exclude = ("is_per_person_price",)


@admin.register(TripPackage)
class TripPackageAdmin(admin.ModelAdmin):
    """Trip pricing package (Standard/Budget/Premium) admin configuration"""

    list_display = ("trip", "name", "base_price", "base_child_price", "adults_per_room")
    list_select_related = ("trip",)
    list_filter = ("name",)
    search_fields = ["trip__name"]


@admin.register(TripPickupLocation)
class TripPickupLocationAdmin(admin.ModelAdmin):
    list_display = (
        "schedule",
        "location",
        "additional_price",
        "pickup_time",
        "days_after_departure",
    )
    list_select_related = ("schedule__trip", "location")
    list_filter = ("location",)
    search_fields = ["schedule__trip__name"]


@admin.register(TripItinerary)
class TripItineraryAdmin(admin.ModelAdmin):
    """Trip itinerary modal admin configuration"""

    list_display = ("trip", "description")
    list_select_related = ("trip",)
    list_filter = ("trip",)
    search_fields = ["trip__name"]


# =============================================================================
# Bookings & wishlists
# =============================================================================


REOPEN_NOT_ALLOWED = (
    "A cancelled booking can't be reopened, since its seats may be taken by now. "
    "Create a new booking instead."
)


def is_cancelling_booking(form) -> bool:
    """Whether saving this booking form, once checked, cancels a booking that was open."""
    return "status" in form.changed_data and BookingStatus.is_cancelled(
        form.cleaned_data.get("status")
    )


class TripBookingAdminForm(forms.ModelForm):
    """A booking, with the reason for cancelling it, kept in its status history."""

    cancel_reason = forms.CharField(
        required=False,
        max_length=255,
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text="Why the booking is cancelled. Only used when you cancel it.",
    )

    class Meta:
        model = TripBooking
        fields = "__all__"

    def clean_status(self):
        status = self.cleaned_data["status"]
        if (
            self.instance.pk
            and BookingStatus.is_cancelled(self.instance.status)
            and not BookingStatus.is_cancelled(status)
        ):
            raise forms.ValidationError(REOPEN_NOT_ALLOWED)
        return status

    def clean_children_ages(self):
        """Read an empty box as no ages given."""
        children_ages = self.cleaned_data["children_ages"]
        return [] if children_ages is None else children_ages

    def clean(self):
        """Hold a new booking's ages to the same rule as an online booking."""
        cleaned_data = super().clean()
        schedule = cleaned_data.get("schedule")
        children = cleaned_data.get("children")
        children_ages = cleaned_data.get("children_ages")
        if schedule and children is not None and children_ages not in (None, []):
            services.validate_children_ages(schedule.trip, children, children_ages)
        return cleaned_data


@admin.register(TripBooking)
class TripBookingSummaryAdmin(LockOnSaveMixin, admin.ModelAdmin):
    """
    Bookings, kept in step with their schedule's seat count.

    Adding a booking here takes its seats, and cancelling or deleting it gives
    them back. A cancelled booking can't be reopened, and the fields that
    decide how many seats a booking holds are read-only once it exists.
    """

    form = TripBookingAdminForm
    seat_fields = ("schedule", "adults", "children", "children_ages")
    list_display = ("number", "full_name", "schedule", "status", "phone_number", "message")
    list_select_related = ("schedule__trip",)
    search_fields = ["schedule__trip__name", "full_name", "number"]
    list_filter = ("status", "created", "terms_accepted")
    readonly_fields = (
        "number",
        "otp",
        "terms_accepted",
        "accepted_terms_date",
        "accepted_refund_steps",
        "created_by",
    )
    exclude = ("accepted_refund_schedule",)
    raw_id_fields = ("schedule",)

    @admin.display(description="Accepted refund steps")
    def accepted_refund_steps(self, booking):
        """The saved refund steps, one on each line, or the current ones if none were."""
        refund_steps = (
            format_html_join(
                mark_safe("<br>"),
                "{}: {}% back",
                (
                    (step.get("label"), step.get("refund_percent"))
                    for step in booking.refund_schedule
                ),
            )
            or "The trip has no refund steps."
        )
        if booking.accepted_refund_schedule is None:
            return format_html(
                "Not recorded, so the trip's current steps apply:<br>{}", refund_steps
            )
        return refund_steps

    def get_form(self, request, obj=None, change=False, **kwargs):
        form = super().get_form(request, obj, change, **kwargs)
        # Package/pickup choices are schedule-scoped, so narrow them to this
        # booking's own trip/schedule - otherwise the dropdown lists every
        # package across every trip, or every pickup point across every
        # schedule, most of which can never legitimately apply to this booking.
        if obj is not None and obj.schedule_id:
            form.base_fields["package"].queryset = TripPackage.objects.filter(
                trip_id=obj.schedule.trip_id
            )
            form.base_fields["pickup_location"].queryset = (
                TripPickupLocation.objects.filter(schedule_id=obj.schedule_id)
            )
        return form

    def get_fields(self, request, obj=None):
        """
        Ask why a booking is cancelled right under its status, once it exists.

        A project's own list of fields, or its own form without that question,
        stays as it is.
        """
        fields = super().get_fields(request, obj)
        if self.fields or "cancel_reason" not in fields:
            return fields

        fields = [name for name in fields if name != "cancel_reason"]
        if obj and "status" in fields:
            fields.insert(fields.index("status") + 1, "cancel_reason")
        return fields

    def get_readonly_fields(self, request, obj=None):
        readonly_fields = super().get_readonly_fields(request, obj)
        return (*readonly_fields, *self.seat_fields) if obj else readonly_fields

    def save_model(self, request, obj, form, change):
        cancelling = change and is_cancelling_booking(form)
        if cancelling:
            obj.status = form.initial["status"]
        super().save_model(request, obj, form, change)
        if not change:
            services.take_booking_seats(obj)
        if cancelling:
            services.cancel_trip_booking(
                obj,
                changed_by=request.user,
                reason=form.cleaned_data.get("cancel_reason") or "Cancelled in the admin",
                check_cancellable=False,
            )

    def delete_model(self, request, obj):
        services.delete_trip_booking(obj)

    def delete_queryset(self, request, queryset):
        for booking in queryset:
            services.delete_trip_booking(booking)


@admin.register(BookingStatusEvent)
class BookingStatusEventAdmin(admin.ModelAdmin):
    """Read-only audit trail of TripBooking status transitions."""

    list_display = (
        "booking",
        "old_status",
        "new_status",
        "changed_by",
        "reason",
        "created_at",
    )
    list_select_related = ("booking", "changed_by")
    list_filter = ("old_status", "new_status")
    search_fields = ("booking__number", "changed_by__username", "reason")
    readonly_fields = (
        "booking",
        "old_status",
        "new_status",
        "changed_by",
        "reason",
        "created_at",
    )


@admin.register(TripWishlist)
class TripWishlistAdmin(admin.ModelAdmin):
    list_display = ("user", "trip", "created_at")
    list_select_related = ("user", "trip")
    search_fields = ["user__username", "trip__name"]
    list_filter = ("created_at",)


@admin.register(CustomTrip)
class CustomTripAdmin(admin.ModelAdmin):
    """
    Read-only view of travelers' custom trips.

    Rows are only ever created through `services.create_custom_trip`, and the
    plan, estimate and drafting metadata are the drafter's output, so staff
    can look but not add or edit.
    """

    list_display = ("reference", "title", "user", "region", "status", "created_at")
    list_select_related = ("user", "region")
    list_filter = ("status", "created_at")
    search_fields = ["reference", "title", "user__username"]
    readonly_fields = (
        "reference",
        "user",
        "region",
        "region_note",
        "duration",
        "date_mode",
        "target_month",
        "month_precision",
        "start_date",
        "end_date",
        "adults",
        "children",
        "children_ages",
        "infants",
        "transport",
        "pickup_point",
        "pickup_time",
        "meals",
        "food_preferences",
        "food_note",
        "pace",
        "interests",
        "note",
        "status",
        "title",
        "plan",
        "estimate_min",
        "estimate_max",
        "source_trips",
        "failure_reason",
        "metadata",
        "created_at",
        "updated_at",
        "drafted_at",
    )

    def has_add_permission(self, request):
        return False


# =============================================================================
# Reviews & testimonials
# =============================================================================


@admin.register(TripReview)
class TripReviewAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "trip",
        "location",
        "meals",
        "accommodation",
        "transport",
        "value_for_money",
        "overall",
        "is_verified",
    )
    list_select_related = ("trip", "location")
    list_filter = ("is_verified", "trip", "overall")
    search_fields = ["trip__name", "name"]


@admin.register(TripReviewSummary)
class TripReviewSummaryAdmin(admin.ModelAdmin):
    list_display = (
        "trip",
        "meals",
        "accommodation",
        "transport",
        "value_for_money",
        "overall",
    )
    list_select_related = ("trip",)
    list_filter = ("overall",)
    search_fields = ["trip__name"]


@admin.action(description="Mark selected testimonials as active")
def activate_testimonials(modeladmin, request, queryset):
    updated = queryset.update(is_active=True)
    modeladmin.message_user(request, f"Marked {updated} testimonial(s) as active.")


@admin.action(description="Mark selected testimonials as inactive")
def deactivate_testimonials(modeladmin, request, queryset):
    updated = queryset.update(is_active=False)
    modeladmin.message_user(request, f"Marked {updated} testimonial(s) as inactive.")


@admin.action(description="Mark selected testimonials as verified")
def verify_testimonials(modeladmin, request, queryset):
    updated = queryset.update(is_verified=True)
    modeladmin.message_user(request, f"Marked {updated} testimonial(s) as verified.")


@admin.action(description="Mark selected testimonials as unverified")
def unverify_testimonials(modeladmin, request, queryset):
    updated = queryset.update(is_verified=False)
    modeladmin.message_user(request, f"Marked {updated} testimonial(s) as unverified.")


@admin.register(Testimonial)
class TestimonialAdmin(admin.ModelAdmin):
    list_display = ("name", "location", "is_verified", "is_active", "created_at")
    list_select_related = ("location",)
    list_filter = ("is_verified", "is_active")
    search_fields = ["name", "quote"]
    actions = [
        activate_testimonials,
        deactivate_testimonials,
        verify_testimonials,
        unverify_testimonials,
    ]


# =============================================================================
# Taxonomy / lookup tables
# =============================================================================


@admin.register(Facility)
class FacilityAdmin(admin.ModelAdmin):
    """Facility modal admin configuration"""

    list_display = ("name", "slug", "icon")
    search_fields = ["name", "slug"]
    prepopulated_fields = {"slug": ("name",)}


@admin.register(TrustBadge)
class TrustBadgeAdmin(admin.ModelAdmin):
    """Trust badge modal admin configuration"""

    list_display = ("name", "slug", "icon")
    search_fields = ["name", "slug"]
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "icon")
    search_fields = ["name"]
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Gear)
class GearAdmin(admin.ModelAdmin):
    list_display = ("name",)
    search_fields = ["name"]
    prepopulated_fields = {"slug": ("name",)}
