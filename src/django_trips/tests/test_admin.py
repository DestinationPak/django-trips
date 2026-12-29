from datetime import timedelta
from unittest.mock import MagicMock, patch

from django.contrib import admin
from django.db.models import QuerySet
from django.forms import FileField, ModelForm
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from django_trips.admin import (
    REOPEN_NOT_ALLOWED,
    TripAdmin,
    TripBookingSummaryAdmin,
    TripScheduleAdmin,
    TripScheduleAdminInline,
    deactivate_hosts,
)
from django_trips.choices import BookingStatus
from django_trips.models import (
    BookingStatusEvent,
    Host,
    Trip,
    TripAvailability,
    TripBooking,
    TripSchedule,
)
from django_trips.services import CHILD_AGES_MISMATCH, cancel_trip_booking
from django_trips.tests.factories import (
    HostFactory,
    TripBookingFactory,
    TripFactory,
    TripScheduleFactory,
    UserFactory,
)


class DeactivateHostsActionTestCase(TestCase):
    """Verify the HostAdmin `deactivate_hosts` action cascades to trips."""

    @classmethod
    def setUpTestData(cls):
        cls.host = HostFactory(is_active=True)
        cls.other_host = HostFactory(is_active=True)
        cls.trip1 = TripFactory(host=cls.host, is_active=True)
        cls.trip2 = TripFactory(host=cls.host, is_active=True)
        cls.other_trip = TripFactory(host=cls.other_host, is_active=True)

    def test_deactivates_selected_host(self):
        deactivate_hosts(MagicMock(), None, Host.objects.filter(pk=self.host.pk))
        self.host.refresh_from_db()
        self.assertFalse(self.host.is_active)

    def test_deactivates_all_trips_of_selected_host(self):
        deactivate_hosts(MagicMock(), None, Host.objects.filter(pk=self.host.pk))
        self.trip1.refresh_from_db()
        self.trip2.refresh_from_db()
        self.assertFalse(self.trip1.is_active)
        self.assertFalse(self.trip2.is_active)

    def test_does_not_affect_other_hosts_or_their_trips(self):
        deactivate_hosts(MagicMock(), None, Host.objects.filter(pk=self.host.pk))
        self.other_host.refresh_from_db()
        self.other_trip.refresh_from_db()
        self.assertTrue(self.other_host.is_active)
        self.assertTrue(self.other_trip.is_active)

    def test_host_with_no_trips_does_not_error(self):
        lone_host = HostFactory(is_active=True)
        deactivate_hosts(MagicMock(), None, Host.objects.filter(pk=lone_host.pk))
        lone_host.refresh_from_db()
        self.assertFalse(lone_host.is_active)

    def test_message_user_reports_host_and_trip_counts(self):
        modeladmin = MagicMock()
        deactivate_hosts(modeladmin, None, Host.objects.filter(pk=self.host.pk))
        message = modeladmin.message_user.call_args[0][1]
        self.assertIn("1 host", message)
        self.assertIn("2", message)


class TripAdminGetDateTestCase(TestCase):
    """TripAdmin.get_date() feeds the 'Availability Up to' admin list column."""

    def test_returns_end_dates_of_all_availabilities(self):
        trip = TripFactory(trip_schedule=None)
        first_end_date = (timezone.now() + timedelta(days=5)).date()
        second_end_date = (timezone.now() + timedelta(days=10)).date()
        TripAvailability.objects.create(trip=trip, end_date=first_end_date)
        TripAvailability.objects.create(trip=trip, end_date=second_end_date)

        modeladmin = TripAdmin(Trip, admin.site)

        self.assertEqual(
            modeladmin.get_date(trip), [first_end_date, second_end_date]
        )

    def test_returns_empty_list_without_availabilities(self):
        trip = TripFactory(trip_schedule=None)
        modeladmin = TripAdmin(Trip, admin.site)
        self.assertEqual(modeladmin.get_date(trip), [])


def admin_form_data(form):
    """The POST data a browser would send for an unchanged admin form."""
    data = {}
    for name in form.fields:
        bound = form[name]
        value = bound.value()
        widget = bound.field.widget
        if hasattr(widget, "widgets") and hasattr(widget, "decompress"):
            parts = value if isinstance(value, (list, tuple)) else widget.decompress(value)
            for index, part in enumerate(parts):
                data[f"{name}_{index}"] = "" if part is None else part
        elif isinstance(value, bool):
            if value:
                data[name] = "on"
        elif isinstance(value, (list, tuple)):
            data[name] = [str(item) for item in value]
        else:
            data[name] = "" if value is None else value
    return data


class PlainBookingForm(ModelForm):
    """A project's own booking form, which knows nothing about a cancel reason."""

    class Meta:
        model = TripBooking
        fields = "__all__"


class TripBookingAdminTestCase(TestCase):
    """Cancelling, reopening and deleting a booking in the admin keep seats in step."""

    def setUp(self):
        super().setUp()
        self.client.force_login(
            UserFactory(is_staff=True, is_superuser=True, email="staff@example.com")
        )
        self.schedule = TripScheduleFactory(available_seats=20, booked_seats=10)
        self.booking = TripBookingFactory(
            schedule=self.schedule, adults=2, children=1, status=BookingStatus.CONFIRMED
        )
        self.change_url = reverse("admin:django_trips_tripbooking_change", args=[self.booking.pk])

    def post_status(self, status, **data):
        form = self.client.get(self.change_url).context["adminform"].form
        return self.client.post(
            self.change_url, {**admin_form_data(form), "status": status, **data}
        )

    def booked_seats(self):
        self.schedule.refresh_from_db()
        return self.schedule.booked_seats

    def test_shows_the_accepted_refund_steps_and_keeps_them_on_save(self):
        steps = [
            {"label": "<b>2+ days</b>", "min_hours_before_departure": 48, "refund_percent": 100},
            {"label": "Later", "min_hours_before_departure": 0, "refund_percent": 0},
        ]
        for accepted_steps, shown_text in (
            (steps, "&lt;b&gt;2+ days&lt;/b&gt;: 100% back<br>Later: 0% back"),
            ([], "The trip has no refund steps."),
            (None, "Not recorded, so the trip's current steps apply:<br>7+ days before departure: 100% back<br>"),
        ):
            with self.subTest(accepted_steps=accepted_steps):
                self.booking.accepted_refund_schedule = accepted_steps
                self.booking.save()

                self.assertContains(self.client.get(self.change_url), shown_text)
                self.assertEqual(self.post_status(BookingStatus.CONFIRMED).status_code, 302)
                self.booking.refresh_from_db()
                self.assertEqual(self.booking.accepted_refund_schedule, accepted_steps)

    def test_the_add_page_opens(self):
        response = self.client.get(reverse("admin:django_trips_tripbooking_add"))

        self.assertEqual(response.status_code, 200)

    def test_cancelling_gives_the_seats_back_and_records_who(self):
        response = self.post_status(BookingStatus.CANCELLED)

        self.assertEqual(response.status_code, 302)
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.status, BookingStatus.CANCELLED)
        self.assertIsNotNone(self.booking.cancelled_at)
        self.assertEqual(self.booked_seats(), 7)
        event = BookingStatusEvent.objects.filter(booking=self.booking).latest("pk")
        self.assertEqual(event.changed_by.email, "staff@example.com")
        self.assertEqual(event.reason, "Cancelled in the admin")

    def test_the_reason_box_follows_the_status_of_a_booking_that_exists(self):
        change_page = self.client.get(self.change_url)
        add_page = self.client.get(reverse("admin:django_trips_tripbooking_add"))

        fields = change_page.context["adminform"].fieldsets[0][1]["fields"]
        self.assertEqual(fields[fields.index("status") + 1], "cancel_reason")
        self.assertNotContains(add_page, "cancel_reason")

    def test_cancelling_keeps_the_reason_staff_gave(self):
        self.post_status(BookingStatus.CANCELLED, cancel_reason="The road is closed")

        event = BookingStatusEvent.objects.filter(booking=self.booking).latest("pk")
        self.assertEqual(event.new_status, BookingStatus.CANCELLED)
        self.assertEqual(event.reason, "The road is closed")

    def test_a_projects_own_form_cancels_without_asking_why(self):
        with patch.object(TripBookingSummaryAdmin, "form", PlainBookingForm):
            page = self.client.get(self.change_url)
            response = self.post_status(BookingStatus.CANCELLED)

        self.assertNotContains(page, "cancel_reason")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.booked_seats(), 7)
        event = BookingStatusEvent.objects.filter(booking=self.booking).latest("pk")
        self.assertEqual(event.reason, "Cancelled in the admin")

    def test_a_projects_own_field_list_is_shown_as_it_is(self):
        own_fields = ("full_name", "status", "package", "pickup_location")
        with patch.object(TripBookingSummaryAdmin, "fields", own_fields):
            page = self.client.get(self.change_url)
            response = self.post_status(BookingStatus.CANCELLED)

        self.assertEqual(page.context["adminform"].fieldsets[0][1]["fields"], own_fields)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.booked_seats(), 7)

    def test_no_reason_is_asked_where_the_status_is_left_out(self):
        own_exclude = (*TripBookingSummaryAdmin.exclude, "status")
        with patch.object(TripBookingSummaryAdmin, "exclude", own_exclude):
            page = self.client.get(self.change_url)
            response = self.post_status(BookingStatus.CANCELLED)

        self.assertNotContains(page, "cancel_reason")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.booked_seats(), 10)

    def test_saving_without_a_status_change_leaves_seats_alone(self):
        response = self.post_status(BookingStatus.CONFIRMED)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.booked_seats(), 10)

    def test_a_cancel_finished_while_waiting_for_the_lock_is_kept(self):
        """Whatever staff submit, it neither undoes the cancel nor repeats it."""
        original = QuerySet.select_for_update
        for status in (BookingStatus.PENDING, BookingStatus.CANCELLED):
            booking = TripBookingFactory(
                schedule=self.schedule, adults=2, children=1, status=BookingStatus.PENDING
            )
            change_url = reverse("admin:django_trips_tripbooking_change", args=[booking.pk])
            form = self.client.get(change_url).context["adminform"].form
            seats_before = self.booked_seats()

            def cancel_first(queryset, *args, **kwargs):
                """Let a guest's cancel finish just before the admin gets the lock."""
                locking.side_effect = original
                cancel_trip_booking(TripBooking.objects.get(pk=booking.pk))
                return original(queryset, *args, **kwargs)

            with self.subTest(status=status), patch.object(
                QuerySet, "select_for_update", autospec=True, side_effect=cancel_first
            ) as locking:
                self.client.post(change_url, {**admin_form_data(form), "status": status})

                booking.refresh_from_db()
                self.assertEqual(booking.status, BookingStatus.CANCELLED)
                self.assertEqual(self.booked_seats(), seats_before - 3)

    def test_a_cancelled_booking_cannot_be_reopened(self):
        self.post_status(BookingStatus.CANCELLED)

        response = self.post_status(BookingStatus.PENDING)

        self.assertEqual(response.status_code, 200)
        self.assertIn(REOPEN_NOT_ALLOWED, response.context["adminform"].form.errors["status"])
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.status, BookingStatus.CANCELLED)
        self.assertEqual(self.booked_seats(), 7)

    def post_new_booking(self, **fields):
        """Submit the add form for a booking by phone, with one adult and one child."""
        add_url = reverse("admin:django_trips_tripbooking_add")
        form = self.client.get(add_url).context["adminform"].form
        guest = {
            "schedule": self.schedule.pk,
            "full_name": "Phone Guest",
            "email": "phone@example.com",
            "phone_number": "+923331234567",
            "adults": 1,
            "children": 1,
        }
        return self.client.post(add_url, {**admin_form_data(form), **guest, **fields})

    def test_a_new_booking_takes_its_seats(self):
        self.post_new_booking(adults=3, children=1)

        self.assertEqual(self.booked_seats(), 14)

    def test_a_new_booking_already_cancelled_takes_no_seats(self):
        self.post_new_booking(status=BookingStatus.CANCELLED)

        self.assertTrue(TripBooking.objects.filter(full_name="Phone Guest").exists())
        self.assertEqual(self.booked_seats(), 10)

    def test_a_new_booking_keeps_its_childrens_ages(self):
        self.post_new_booking(children_ages="[4]")

        booking = TripBooking.objects.get(full_name="Phone Guest")
        self.assertEqual(booking.children_ages, [4])

    def test_a_new_booking_without_ages_stores_an_empty_list(self):
        for position, children_ages in enumerate(("", "null", "[]")):
            with self.subTest(children_ages=children_ages):
                name = f"Phone Guest {position}"
                self.post_new_booking(full_name=name, children_ages=children_ages)

                self.assertEqual(TripBooking.objects.get(full_name=name).children_ages, [])

    def test_a_new_booking_refuses_ages_that_are_not_one_per_child(self):
        too_old = "Children on this trip are 0 to 17 years old."
        for children_ages, message in (
            ("4", CHILD_AGES_MISMATCH),
            ("0", CHILD_AGES_MISMATCH),
            ('{"a": 1}', CHILD_AGES_MISMATCH),
            ("[4, 9]", CHILD_AGES_MISMATCH),
            ("[40]", too_old),
            ('["x"]', too_old),
        ):
            with self.subTest(children_ages=children_ages):
                response = self.post_new_booking(children_ages=children_ages)

                form = response.context["adminform"].form
                self.assertEqual(form.errors, {"children_ages": [message]})
        self.assertFalse(TripBooking.objects.filter(full_name="Phone Guest").exists())

    def test_ages_with_no_departure_chosen_only_ask_for_the_departure(self):
        response = self.post_new_booking(schedule="", children_ages="[4]")

        self.assertEqual(list(response.context["adminform"].form.errors), ["schedule"])

    def test_seat_fields_are_read_only_once_the_booking_exists(self):
        form = self.client.get(self.change_url).context["adminform"].form

        for name in ("schedule", "adults", "children", "children_ages"):
            self.assertNotIn(name, form.fields)

    def test_deleting_a_live_booking_gives_the_seats_back(self):
        delete_url = reverse("admin:django_trips_tripbooking_delete", args=[self.booking.pk])

        response = self.client.post(delete_url, {"post": "yes"})

        self.assertEqual(response.status_code, 302)
        self.assertFalse(TripBooking.objects.filter(pk=self.booking.pk).exists())
        self.assertEqual(self.booked_seats(), 7)

    def test_deleting_a_cancelled_booking_does_not_give_seats_back_twice(self):
        self.post_status(BookingStatus.CANCELLED)
        delete_url = reverse("admin:django_trips_tripbooking_delete", args=[self.booking.pk])

        self.client.post(delete_url, {"post": "yes"})

        self.assertEqual(self.booked_seats(), 7)

    def test_bulk_delete_gives_every_bookings_seats_back(self):
        other = TripBookingFactory(schedule=self.schedule, adults=1, children=0, status=BookingStatus.PENDING)
        changelist_url = reverse("admin:django_trips_tripbooking_changelist")

        self.client.post(
            changelist_url,
            {"action": "delete_selected", "_selected_action": [self.booking.pk, other.pk], "post": "yes"},
        )

        self.assertFalse(TripBooking.objects.filter(pk__in=[self.booking.pk, other.pk]).exists())
        self.assertEqual(self.booked_seats(), 6)


class DepartureSeatCountTestCase(TestCase):
    """A departure saved from an open page keeps the seats booked meanwhile."""

    def setUp(self):
        super().setUp()
        self.client.force_login(UserFactory(is_staff=True, is_superuser=True))
        self.schedule = TripScheduleFactory(available_seats=20, booked_seats=8)

    def open_pages(self):
        """Each admin page with a seat count: its address, form and field prefix."""
        trip_url = reverse("admin:django_trips_trip_change", args=[self.schedule.trip_id])
        schedule_url = reverse("admin:django_trips_tripschedule_change", args=[self.schedule.pk])
        for url in (schedule_url, trip_url):
            context = self.client.get(url).context
            forms = [context["adminform"].form]
            data = {"tags": "hiking", "packages-0-description": "Standard"}
            for inline in context["inline_admin_formsets"]:
                forms += [inline.formset.management_form, *inline.formset.forms]
            for form in forms:
                data = {**self.sent_by_browser(form), **data}
            prefix = "schedules-0-" if url == trip_url else ""
            yield url, data, prefix

    @staticmethod
    def sent_by_browser(form):
        """What a browser sends for a form, its hidden first values included."""
        data = {}
        for field in form:
            if isinstance(field.field, FileField):
                continue
            value = field.value()
            sent = field.field.prepare_value(value) if value is not None else ""
            if field.field.widget.is_hidden or not isinstance(sent, bool):
                data[field.html_name] = sent
            elif sent:
                data[field.html_name] = "on"
            if field.field.show_hidden_initial:
                data[field.html_initial_name] = sent
        return data

    def save_with(self, url, data):
        """Submit the page and return the departure's seat count after it."""
        response = self.client.post(url, data)
        self.assertEqual(
            response.status_code, 302, response.context and response.context["errors"]
        )
        self.schedule.refresh_from_db()
        return self.schedule.booked_seats

    def test_seats_changed_while_the_page_was_open_are_kept(self):
        for url, data, prefix in self.open_pages():
            with self.subTest(url=url):
                TripSchedule.objects.filter(pk=self.schedule.pk).update(booked_seats=6)

                seats = self.save_with(url, {**data, f"{prefix}additional_price": "500"})

                self.assertEqual(seats, 6)
                self.assertEqual(self.schedule.additional_price, 500)
                TripSchedule.objects.filter(pk=self.schedule.pk).update(booked_seats=8)

    def test_staff_can_still_correct_the_count(self):
        for url, data, prefix in self.open_pages():
            with self.subTest(url=url):
                self.assertEqual(self.save_with(url, {**data, f"{prefix}booked_seats": "3"}), 3)
                TripSchedule.objects.filter(pk=self.schedule.pk).update(booked_seats=8)


class TripScheduleAdminFormTestCase(TestCase):
    """Verify staff are not offered the per-person price switch."""

    def setUp(self):
        self.request = MagicMock()
        self.request.user = UserFactory(is_staff=True, is_superuser=True)

    def test_schedule_form_leaves_out_the_per_person_switch(self):
        schedule_admin = TripScheduleAdmin(TripSchedule, admin.site)
        form_class = schedule_admin.get_form(self.request)
        self.assertNotIn("is_per_person_price", form_class.base_fields)
        self.assertIn("additional_price", form_class.base_fields)

    def test_trip_page_schedule_inline_leaves_out_the_per_person_switch(self):
        inline = TripScheduleAdminInline(Trip, admin.site)
        formset_class = inline.get_formset(self.request)
        self.assertNotIn("is_per_person_price", formset_class.form.base_fields)
        self.assertIn("additional_price", formset_class.form.base_fields)
