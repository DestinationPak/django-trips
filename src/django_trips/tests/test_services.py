from datetime import date, timedelta
from unittest import mock

from django.core.exceptions import ValidationError
from django.db.models import QuerySet
from django.test import TestCase
from django.utils import timezone
from edx_django_utils.cache import TieredCache

from django_trips.choices import BookingStatus, PackageTier, ScheduleStatus
from django_trips.models import (
    BookingStatusEvent,
    CancellationPolicy,
    Trip,
    TripBooking,
    TripSchedule,
    default_refund_schedule,
)
from django_trips.services import (
    ALREADY_CANCELLED,
    CANNOT_BE_CANCELLED,
    CHILD_AGES_MISMATCH,
    NOT_WAITING_FOR_ANSWER,
    PHONE_NOT_CALLABLE,
    SCHEDULE_NOT_BOOKABLE,
    TRIP_HAS_LEFT,
    cancel_trip_booking,
    confirm_trip_booking,
    create_trip,
    create_trip_booking,
    delete_trip_booking,
    get_effective_price,
    refuse_trip_booking,
    set_trip_wishlisted,
    toggle_trip_wishlist,
    update_trip,
    validate_trip_booking,
)
from django_trips.tests.factories import (
    CategoryFactory,
    FacilityFactory,
    HostFactory,
    LocationFactory,
    TripBookingFactory,
    TripFactory,
    TripItineraryFactory,
    TripPackageFactory,
    TripPickupLocationFactory,
    TripScheduleFactory,
    UserFactory,
)


class GetEffectivePriceTestCase(TestCase):
    def setUp(self):
        super().setUp()
        self.package = TripPackageFactory(
            name=PackageTier.PREMIUM, base_price=10000, base_child_price=6000
        )

    def test_no_schedule_or_pickup_returns_package_price(self):
        result = get_effective_price(self.package)
        self.assertEqual(result, {"price": 10000, "child_price": 6000})

    def test_schedule_only_adds_its_surcharge(self):
        schedule = TripScheduleFactory(
            trip=self.package.trip, additional_price=2000, additional_child_price=1000
        )
        result = get_effective_price(self.package, schedule=schedule)
        self.assertEqual(result, {"price": 12000, "child_price": 7000})

    def test_pickup_only_adds_flat_surcharge_to_both(self):
        schedule = TripScheduleFactory(
            trip=self.package.trip, additional_price=0, additional_child_price=0
        )
        pickup = TripPickupLocationFactory(schedule=schedule, additional_price=500)
        result = get_effective_price(self.package, pickup=pickup)
        self.assertEqual(result, {"price": 10500, "child_price": 6500})

    def test_schedule_and_pickup_combine(self):
        schedule = TripScheduleFactory(
            trip=self.package.trip, additional_price=2000, additional_child_price=1000
        )
        pickup = TripPickupLocationFactory(schedule=schedule, additional_price=500)
        result = get_effective_price(self.package, schedule=schedule, pickup=pickup)
        self.assertEqual(result, {"price": 12500, "child_price": 7500})


class ValidateTripBookingTestCase(TestCase):
    def setUp(self):
        super().setUp()
        self.trip = TripFactory(trip_schedule=None)
        self.schedule = TripScheduleFactory(trip=self.trip)
        self.other_trip = TripFactory(trip_schedule=None)

    def test_matching_selection_passes_without_queries(self):
        package = TripPackageFactory(trip=self.trip)
        pickup = TripPickupLocationFactory(schedule=self.schedule)
        with self.assertNumQueries(0):
            validate_trip_booking(
                self.trip, self.schedule, package=package, pickup_location=pickup
            )

    def test_schedule_from_another_trip_is_rejected(self):
        other_schedule = TripScheduleFactory(trip=self.other_trip)
        with self.assertRaises(ValidationError) as ctx:
            validate_trip_booking(self.trip, other_schedule)
        self.assertIn("schedule", ctx.exception.message_dict)

    def test_package_from_another_trip_is_rejected(self):
        package = TripPackageFactory(trip=self.other_trip)
        with self.assertRaises(ValidationError) as ctx:
            validate_trip_booking(self.trip, self.schedule, package=package)
        self.assertIn("package", ctx.exception.message_dict)

    def test_pickup_from_another_schedule_is_rejected(self):
        pickup = TripPickupLocationFactory(
            schedule=TripScheduleFactory(trip=self.trip)
        )
        with self.assertRaises(ValidationError) as ctx:
            validate_trip_booking(self.trip, self.schedule, pickup_location=pickup)
        self.assertIn("pickup_location", ctx.exception.message_dict)


class CreateTripBookingTestCase(TestCase):
    def setUp(self):
        super().setUp()
        self.trip = TripFactory(trip_schedule=None)
        self.schedule = TripScheduleFactory(
            trip=self.trip,
            status=ScheduleStatus.PUBLISHED,
            available_seats=10,
            booked_seats=0,
            additional_price=1000,
            additional_child_price=500,
        )
        self.guest = {
            "full_name": "Foo Bar",
            "email": "foo@bar.com",
            "phone_number": "+923331234567",
            "target_date": timezone.now() + timedelta(days=7),
            "terms_accepted": True,
        }

    def book(self, **kwargs):
        return create_trip_booking(
            self.trip, self.schedule, **{"adults": 2, **self.guest, **kwargs}
        )

    def make_package(self):
        """A package at 10,000 an adult and 6,000 a child, before surcharges."""
        return TripPackageFactory(trip=self.trip, base_price=10000, base_child_price=6000)

    def test_prices_adults_and_children_from_package_schedule_and_pickup(self):
        package = self.make_package()
        pickup = TripPickupLocationFactory(schedule=self.schedule, additional_price=200)

        booking = self.book(adults=2, children=1, package=package, pickup_location=pickup)

        self.assertEqual(booking.total_price, (10000 + 1000 + 200) * 2 + (6000 + 500 + 200))

    def test_refuses_adults_who_leave_a_room_part_empty(self):
        package = TripPackageFactory(trip=self.trip, adults_per_room=2)

        for adults in (1, 3):
            with self.subTest(adults=adults):
                with self.assertRaises(ValidationError) as ctx:
                    self.book(adults=adults, children=1, package=package)

                self.assertEqual(
                    ctx.exception.message_dict,
                    {
                        "adults": [
                            "This package's rooms are for 2 adults each, so the "
                            "adults must fill every room."
                        ]
                    },
                )

        self.schedule.refresh_from_db()
        self.assertEqual(self.schedule.booked_seats, 0)

    def test_takes_adults_who_fill_every_room(self):
        package = TripPackageFactory(trip=self.trip, adults_per_room=2)

        for adults in (2, 4):
            with self.subTest(adults=adults):
                self.assertEqual(self.book(adults=adults, package=package).adults, adults)

    def test_takes_any_number_of_adults_without_a_room_size(self):
        self.assertEqual(self.book(adults=3, package=self.make_package()).adults, 3)

    def test_the_standard_package_used_by_default_keeps_its_room_size(self):
        self.trip.packages.filter(name=PackageTier.STANDARD).update(adults_per_room=2)

        with self.assertRaises(ValidationError) as ctx:
            self.book(adults=1)

        self.assertEqual(list(ctx.exception.message_dict), ["adults"])

    def test_refuses_a_phone_number_nobody_could_call(self):
        for phone_number in ("ask my brother", "0300 12345", "0300-1234567 ext 4", "", None, 3001234567):
            with self.subTest(phone_number=phone_number):
                with self.assertRaises(ValidationError) as ctx:
                    self.book(phone_number=phone_number)

                self.assertEqual(
                    ctx.exception.message_dict, {"phone_number": [PHONE_NOT_CALLABLE]}
                )

        self.schedule.refresh_from_db()
        self.assertEqual(self.schedule.booked_seats, 0)

    def test_keeps_a_callable_phone_number_as_typed(self):
        for phone_number in ("0300 1234567", "+92 (300) 123-4567", "0300.123.4567"):
            with self.subTest(phone_number=phone_number):
                self.assertEqual(
                    self.book(phone_number=phone_number).phone_number, phone_number
                )

    def book_with_ages(self, children_ages):
        """Book 2 adults and a child of each age on `make_package()`."""
        return self.book(
            children=len(children_ages),
            children_ages=children_ages,
            package=self.make_package(),
        )

    def set_child_ages(self, free_under_age, child_max_age):
        self.trip.free_under_age = free_under_age
        self.trip.child_max_age = child_max_age
        self.trip.save()

    def test_a_child_under_the_free_age_travels_free(self):
        self.set_child_ages(free_under_age=5, child_max_age=11)

        booking = self.book_with_ages([4, 5])

        self.assertEqual(booking.total_price, 11000 * 2 + 6500)
        self.assertEqual(booking.children_ages, [4, 5])

    def test_a_child_who_travels_free_pays_no_pickup_surcharge(self):
        self.set_child_ages(free_under_age=5, child_max_age=11)
        pickup = TripPickupLocationFactory(schedule=self.schedule, additional_price=200)

        booking = self.book(adults=1, children=1, children_ages=[2], pickup_location=pickup)

        self.assertEqual(booking.total_price, 1000 + 200)

    def test_a_child_who_travels_free_still_takes_a_seat(self):
        self.set_child_ages(free_under_age=5, child_max_age=11)

        self.book_with_ages([2])

        self.schedule.refresh_from_db()
        self.assertEqual(self.schedule.booked_seats, 3)

    def test_every_child_pays_on_a_trip_with_no_free_age(self):
        booking = self.book_with_ages([0, 17])

        self.assertEqual(booking.total_price, 11000 * 2 + 6500 * 2)

    def test_every_child_pays_when_no_ages_are_given(self):
        self.set_child_ages(free_under_age=5, child_max_age=11)

        booking = self.book(children=2, package=self.make_package())

        self.assertEqual(booking.total_price, 11000 * 2 + 6500 * 2)
        self.assertEqual(booking.children_ages, [])

    def test_rejects_ages_that_do_not_match_the_children(self):
        for children, children_ages in ((2, [6]), (1, [6, 9]), (0, [6]), (1, []), (1, 6), (1, {"6": 6})):
            with self.subTest(children=children, children_ages=children_ages):
                with self.assertRaises(ValidationError) as ctx:
                    self.book(children=children, children_ages=children_ages)

                self.assertEqual(
                    ctx.exception.message_dict, {"children_ages": [CHILD_AGES_MISMATCH]}
                )

    def test_rejects_an_age_that_is_not_a_childs_on_this_trip(self):
        self.set_child_ages(free_under_age=5, child_max_age=11)

        for age in (12, -1, "6", 6.5, None):
            with self.subTest(age=age):
                with self.assertRaises(ValidationError) as ctx:
                    self.book(children=1, children_ages=[age])

                self.assertEqual(
                    ctx.exception.message_dict,
                    {"children_ages": ["Children on this trip are 0 to 11 years old."]},
                )
        self.assertFalse(self.schedule.bookings.exists())

    def test_without_a_package_uses_the_standard_package(self):
        booking = self.book()

        self.assertEqual(booking.package.name, PackageTier.STANDARD)
        self.assertEqual(booking.package.trip, self.trip)

    def test_adds_the_party_to_booked_seats(self):
        self.book(adults=2, children=3)

        self.schedule.refresh_from_db()
        self.assertEqual(self.schedule.booked_seats, 5)

    def test_records_who_booked(self):
        user = UserFactory()

        booking = self.book(created_by=user)

        self.assertEqual(booking.created_by, user)

    def test_rejects_a_party_larger_than_the_seats_left(self):
        with self.assertRaises(ValidationError) as ctx:
            self.book(adults=11)

        self.assertEqual(
            ctx.exception.message_dict, {"adults": ["Only 10 seat(s) left for this schedule."]}
        )
        self.schedule.refresh_from_db()
        self.assertEqual(self.schedule.booked_seats, 0)

    def test_keeps_the_date_of_the_terms_the_guest_accepted(self):
        booking = self.book(accepted_terms_date=date(2026, 12, 24))

        booking.refresh_from_db()
        self.assertEqual(booking.accepted_terms_date, date(2026, 12, 24))

    def test_books_without_a_terms_date(self):
        self.assertIsNone(self.book().accepted_terms_date)

    def test_keeps_the_hosts_refund_steps_after_the_host_changes_them(self):
        accepted_steps = [{"label": "2+ days", "min_hours_before_departure": 48, "refund_percent": 25}]
        self.trip.host.refund_schedule = accepted_steps
        self.trip.host.save()

        booking = self.book()
        self.trip.host.refund_schedule = [{"label": "Any day", "min_hours_before_departure": 0, "refund_percent": 0}]
        self.trip.host.save()

        booking = TripBooking.objects.get(pk=booking.pk)
        self.assertEqual(booking.refund_schedule, accepted_steps)

    def test_keeps_the_platforms_refund_steps_after_they_change(self):
        self.addCleanup(TieredCache.dangerous_clear_all_tiers)
        booking = self.book()
        CancellationPolicy(description="No refunds", refund_schedule=[]).save()

        booking = TripBooking.objects.get(pk=booking.pk)
        self.assertEqual(booking.schedule.trip.refund_schedule, [])
        self.assertEqual(booking.refund_schedule, default_refund_schedule())

    def test_keeps_that_the_trip_had_no_refund_steps(self):
        self.addCleanup(TieredCache.dangerous_clear_all_tiers)
        CancellationPolicy(description="No refunds", refund_schedule=[]).save()
        booking = self.book()
        CancellationPolicy(description="Refunds").save()

        booking = TripBooking.objects.get(pk=booking.pk)
        self.assertEqual(booking.schedule.trip.refund_schedule, default_refund_schedule())
        self.assertEqual(booking.refund_schedule, [])

    def test_rejects_when_terms_are_not_accepted(self):
        with self.assertRaises(ValidationError) as ctx:
            self.book(terms_accepted=False)

        self.assertIn("terms_accepted", ctx.exception.message_dict)
        self.assertFalse(self.schedule.bookings.exists())

    def test_rejects_a_selection_from_another_trip(self):
        other_package = TripPackageFactory(trip=TripFactory(trip_schedule=None))

        with self.assertRaises(ValidationError) as ctx:
            self.book(package=other_package)

        self.assertIn("package", ctx.exception.message_dict)

    def test_locks_the_schedule_row_before_checking_seats(self):
        original = QuerySet.select_for_update
        with mock.patch.object(
            QuerySet, "select_for_update", autospec=True, side_effect=original
        ) as select_for_update:
            self.book()

        select_for_update.assert_called_once()
        self.assertIs(select_for_update.call_args.args[0].model, TripSchedule)

    def test_rejects_a_departure_that_is_not_published(self):
        for status in (ScheduleStatus.DRAFT, ScheduleStatus.CANCELLED, ScheduleStatus.FULL):
            TripSchedule.objects.filter(pk=self.schedule.pk).update(status=status)

            with self.assertRaises(ValidationError) as ctx:
                self.book()

            self.assertEqual(ctx.exception.message_dict, {"schedule": [SCHEDULE_NOT_BOOKABLE]})

    def test_rejects_a_departure_that_has_already_left(self):
        TripSchedule.objects.filter(pk=self.schedule.pk).update(
            start_date=timezone.now() - timedelta(days=1)
        )

        with self.assertRaises(ValidationError) as ctx:
            self.book()

        self.assertEqual(ctx.exception.message_dict, {"schedule": [SCHEDULE_NOT_BOOKABLE]})
        self.schedule.refresh_from_db()
        self.assertEqual(self.schedule.booked_seats, 0)


class CancelTripBookingTestCase(TestCase):
    def make_booking(self, booked_seats, **kwargs):
        schedule = TripScheduleFactory(available_seats=20, booked_seats=booked_seats)
        return TripBookingFactory(schedule=schedule, adults=2, children=1, **kwargs)

    def test_cancels_and_gives_the_seats_back(self):
        booking = self.make_booking(booked_seats=10)

        cancel_trip_booking(booking)

        booking.refresh_from_db()
        booking.schedule.refresh_from_db()
        self.assertEqual(booking.status, BookingStatus.CANCELLED)
        self.assertIsNotNone(booking.cancelled_at)
        self.assertEqual(booking.schedule.booked_seats, 7)

    def test_records_who_cancelled_and_why(self):
        user = UserFactory()
        booking = self.make_booking(booked_seats=10)

        cancel_trip_booking(booking, changed_by=user, reason="Guest asked")

        event = BookingStatusEvent.objects.filter(booking=booking).latest("pk")
        self.assertEqual(event.changed_by, user)
        self.assertEqual(event.reason, "Guest asked")

    def test_booked_seats_never_go_below_zero(self):
        booking = self.make_booking(booked_seats=1)

        cancel_trip_booking(booking)

        booking.schedule.refresh_from_db()
        self.assertEqual(booking.schedule.booked_seats, 0)

    def test_rejects_an_already_cancelled_booking(self):
        booking = self.make_booking(booked_seats=10, status=BookingStatus.CANCELLED)

        with self.assertRaisesMessage(ValidationError, ALREADY_CANCELLED):
            cancel_trip_booking(booking)

        booking.schedule.refresh_from_db()
        self.assertEqual(booking.schedule.booked_seats, 10)

    def test_a_copy_loaded_before_another_cancel_changes_nothing(self):
        booking = self.make_booking(booked_seats=10)
        older_copy = TripBooking.objects.get(pk=booking.pk)
        cancel_trip_booking(booking)

        with self.assertRaisesMessage(ValidationError, ALREADY_CANCELLED):
            cancel_trip_booking(older_copy)

        booking.schedule.refresh_from_db()
        self.assertEqual(booking.schedule.booked_seats, 7)
        self.assertEqual(booking.status_events.count(), 1)

    def test_a_copy_loaded_before_the_host_confirmed_is_rejected(self):
        booking = self.make_booking(booked_seats=10)
        older_copy = TripBooking.objects.get(pk=booking.pk)
        booking.set_status(BookingStatus.CONFIRMED)

        with self.assertRaisesMessage(ValidationError, CANNOT_BE_CANCELLED):
            cancel_trip_booking(older_copy)

        booking.refresh_from_db()
        self.assertEqual(booking.status, BookingStatus.CONFIRMED)

    def test_keeps_an_edit_made_since_the_copy_was_loaded(self):
        booking = self.make_booking(booked_seats=10)
        older_copy = TripBooking.objects.get(pk=booking.pk)
        TripBooking.objects.filter(pk=booking.pk).update(phone_number="+923001234567")

        cancel_trip_booking(older_copy)

        booking.refresh_from_db()
        self.assertEqual(booking.phone_number, "+923001234567")

    def test_updates_the_callers_copy(self):
        booking = self.make_booking(booked_seats=10)

        cancel_trip_booking(booking)

        saved = TripBooking.objects.get(pk=booking.pk)
        for field in ("status", "cancelled_at", "modified"):
            with self.subTest(field=field):
                self.assertEqual(getattr(booking, field), getattr(saved, field))

    def test_every_change_locks_the_booking(self):
        original = QuerySet.select_for_update
        for change_booking, arguments in (
            (cancel_trip_booking, {}),
            (confirm_trip_booking, {}),
            (refuse_trip_booking, {"reason": "Full"}),
            (delete_trip_booking, {}),
        ):
            with self.subTest(service=change_booking.__name__):
                booking = self.make_booking(booked_seats=10)
                with mock.patch.object(
                    QuerySet, "select_for_update", autospec=True, side_effect=original
                ) as select_for_update:
                    change_booking(booking, **arguments)
                select_for_update.assert_called_once()
                self.assertIs(select_for_update.call_args.args[0].model, TripBooking)

    def test_rejects_a_confirmed_booking(self):
        booking = self.make_booking(booked_seats=10, status=BookingStatus.CONFIRMED)

        with self.assertRaisesMessage(ValidationError, CANNOT_BE_CANCELLED):
            cancel_trip_booking(booking)

        booking.schedule.refresh_from_db()
        self.assertEqual(booking.schedule.booked_seats, 10)


class ConfirmTripBookingTestCase(TestCase):
    def make_booking(self, **kwargs):
        schedule = TripScheduleFactory(available_seats=20, booked_seats=10)
        return TripBookingFactory(schedule=schedule, adults=2, children=1, **kwargs)

    def test_confirms_and_keeps_the_seats_taken(self):
        booking = self.make_booking()

        confirm_trip_booking(booking)

        saved = TripBooking.objects.get(pk=booking.pk)
        self.assertEqual(saved.status, BookingStatus.CONFIRMED)
        self.assertEqual(saved.schedule.booked_seats, 10)

    def test_records_who_confirmed(self):
        user = UserFactory()
        booking = self.make_booking()

        confirm_trip_booking(booking, changed_by=user)

        event = booking.status_events.get()
        self.assertEqual(event.old_status, BookingStatus.PENDING)
        self.assertEqual(event.new_status, BookingStatus.CONFIRMED)
        self.assertEqual(event.changed_by, user)

    def test_rejects_a_booking_that_does_not_wait(self):
        for status in BookingStatus.values:
            if status == BookingStatus.PENDING:
                continue
            with self.subTest(status=status):
                booking = self.make_booking(status=status)
                is_cancelled = status == BookingStatus.CANCELLED
                message = ALREADY_CANCELLED if is_cancelled else NOT_WAITING_FOR_ANSWER

                with self.assertRaisesMessage(ValidationError, message):
                    confirm_trip_booking(booking)

                booking.refresh_from_db()
                self.assertEqual(booking.status, status)
                self.assertFalse(booking.status_events.exists())

    def test_a_copy_loaded_before_another_confirm_is_rejected(self):
        booking = self.make_booking()
        older_copy = TripBooking.objects.get(pk=booking.pk)
        confirm_trip_booking(booking)

        with self.assertRaisesMessage(ValidationError, NOT_WAITING_FOR_ANSWER):
            confirm_trip_booking(older_copy)

        self.assertEqual(booking.status_events.count(), 1)

    def test_a_copy_loaded_before_the_guest_cancelled_is_rejected(self):
        booking = self.make_booking()
        older_copy = TripBooking.objects.get(pk=booking.pk)
        cancel_trip_booking(booking)

        with self.assertRaisesMessage(ValidationError, ALREADY_CANCELLED):
            confirm_trip_booking(older_copy)

        booking.refresh_from_db()
        self.assertEqual(booking.status, BookingStatus.CANCELLED)

    def test_keeps_an_edit_made_since_the_copy_was_loaded(self):
        booking = self.make_booking()
        TripBooking.objects.filter(pk=booking.pk).update(phone_number="+923001234567")

        confirm_trip_booking(booking)

        booking.refresh_from_db()
        self.assertEqual(booking.phone_number, "+923001234567")

    def test_updates_the_callers_copy(self):
        booking = self.make_booking()

        confirm_trip_booking(booking)

        saved = TripBooking.objects.get(pk=booking.pk)
        self.assertEqual(booking.status, saved.status)
        self.assertEqual(booking.modified, saved.modified)

    def test_rejects_a_trip_that_left_before_today(self):
        booking = self.make_booking()
        today = timezone.localdate()
        TripSchedule.objects.filter(pk=booking.schedule_id).update(
            start_date=today - timedelta(days=1), end_date=today + timedelta(days=1)
        )

        with self.assertRaisesMessage(ValidationError, TRIP_HAS_LEFT):
            confirm_trip_booking(booking)

        booking.refresh_from_db()
        self.assertEqual(booking.status, BookingStatus.PENDING)

    def test_confirms_on_the_start_day_and_without_a_date(self):
        for start_date in (timezone.localdate(), None):
            with self.subTest(start_date=start_date):
                booking = self.make_booking()
                TripSchedule.objects.filter(pk=booking.schedule_id).update(start_date=start_date)

                confirm_trip_booking(booking)

                self.assertEqual(booking.status, BookingStatus.CONFIRMED)


class RefuseTripBookingTestCase(TestCase):
    def make_booking(self, **kwargs):
        schedule = TripScheduleFactory(available_seats=20, booked_seats=10)
        return TripBookingFactory(schedule=schedule, adults=2, children=1, **kwargs)

    def test_cancels_gives_the_seats_back_and_records_why(self):
        user = UserFactory()
        booking = self.make_booking()

        refuse_trip_booking(booking, reason="That date is full", changed_by=user)

        self.assertEqual(booking.status, BookingStatus.CANCELLED)
        saved = TripBooking.objects.get(pk=booking.pk)
        self.assertEqual(saved.status, BookingStatus.CANCELLED)
        self.assertEqual(saved.schedule.booked_seats, 7)
        event = booking.status_events.get()
        self.assertEqual((event.changed_by, event.reason), (user, "That date is full"))

    def test_rejects_a_booking_that_does_not_wait(self):
        for status in BookingStatus.values:
            if status == BookingStatus.PENDING:
                continue
            with self.subTest(status=status):
                booking = self.make_booking(status=status)
                is_cancelled = status == BookingStatus.CANCELLED
                message = ALREADY_CANCELLED if is_cancelled else NOT_WAITING_FOR_ANSWER

                with self.assertRaisesMessage(ValidationError, message):
                    refuse_trip_booking(booking, reason="That date is full")

                booking.schedule.refresh_from_db()
                self.assertEqual(booking.schedule.booked_seats, 10)

    def test_a_copy_loaded_before_a_confirm_is_rejected(self):
        booking = self.make_booking()
        older_copy = TripBooking.objects.get(pk=booking.pk)
        booking.set_status(BookingStatus.WAITING_PAYMENT)

        with self.assertRaisesMessage(ValidationError, NOT_WAITING_FOR_ANSWER):
            refuse_trip_booking(older_copy, reason="That date is full")

        booking.refresh_from_db()
        self.assertEqual(booking.status, BookingStatus.WAITING_PAYMENT)

    def test_a_trip_that_has_left_can_still_be_refused(self):
        booking = self.make_booking()
        TripSchedule.objects.filter(pk=booking.schedule_id).update(
            start_date=timezone.localdate() - timedelta(days=1)
        )

        refuse_trip_booking(booking, reason="The trip has left")

        self.assertEqual(booking.status, BookingStatus.CANCELLED)


class StaffCancelAndDeleteTestCase(TestCase):
    def make_booking(self, **kwargs):
        schedule = TripScheduleFactory(available_seats=20, booked_seats=10)
        return TripBookingFactory(schedule=schedule, adults=2, children=1, **kwargs)

    def test_staff_can_cancel_a_confirmed_booking(self):
        booking = self.make_booking(status=BookingStatus.CONFIRMED)

        cancel_trip_booking(booking, check_cancellable=False)

        booking.schedule.refresh_from_db()
        self.assertEqual(booking.status, BookingStatus.CANCELLED)
        self.assertEqual(booking.schedule.booked_seats, 7)

    def test_deleting_an_older_copy_of_a_cancelled_booking_keeps_the_seats(self):
        booking = self.make_booking()
        older_copy = TripBooking.objects.get(pk=booking.pk)
        cancel_trip_booking(booking)

        delete_trip_booking(older_copy)

        booking.schedule.refresh_from_db()
        self.assertEqual(booking.schedule.booked_seats, 7)

    def test_deleting_a_live_booking_gives_its_seats_back(self):
        booking = self.make_booking(status=BookingStatus.CONFIRMED)
        schedule = booking.schedule

        delete_trip_booking(booking)

        schedule.refresh_from_db()
        self.assertEqual(schedule.booked_seats, 7)
        self.assertFalse(TripBooking.objects.filter(pk=booking.pk).exists())

    def test_deleting_a_cancelled_booking_leaves_seats_alone(self):
        booking = self.make_booking(status=BookingStatus.CANCELLED)
        schedule = booking.schedule

        delete_trip_booking(booking)

        schedule.refresh_from_db()
        self.assertEqual(schedule.booked_seats, 10)


class CreateTripTestCase(TestCase):
    def setUp(self):
        super().setUp()
        self.user = UserFactory()
        self.fields = {
            "name": "Hunza in autumn",
            "host": HostFactory(),
            "departure": LocationFactory(),
            "destination": LocationFactory(),
            "duration": timedelta(days=5),
        }

    def test_creates_the_trip_with_its_links_and_itinerary(self):
        facility = FacilityFactory()
        category = CategoryFactory()
        itinerary_category = CategoryFactory()

        trip = create_trip(
            created_by=self.user,
            facilities=[facility],
            categories=[category],
            tags=["mountains"],
            itinerary=[{"day_index": 1, "title": "Arrive", "category": itinerary_category}],
            **self.fields,
        )

        self.assertEqual(trip.created_by, self.user)
        self.assertEqual(list(trip.facilities.all()), [facility])
        self.assertEqual(set(trip.categories.all()), {category, itinerary_category})
        self.assertEqual(list(trip.tags.names()), ["mountains"])
        self.assertEqual(trip.itinerary_days.get().title, "Arrive")

    def test_without_links_creates_a_bare_trip(self):
        trip = create_trip(created_by=self.user, **self.fields)

        self.assertFalse(trip.facilities.exists())
        self.assertFalse(trip.itinerary_days.exists())

    def test_refuses_a_free_age_above_the_oldest_child(self):
        with self.assertRaises(ValidationError) as ctx:
            create_trip(created_by=self.user, free_under_age=12, child_max_age=5, **self.fields)

        self.assertEqual(
            ctx.exception.message_dict,
            {"free_under_age": ["At most 6 here, since the oldest child is 5."]},
        )
        self.assertFalse(Trip.objects.filter(name=self.fields["name"]).exists())


class UpdateTripTestCase(TestCase):
    def setUp(self):
        super().setUp()
        self.trip = TripFactory(trip_schedule=None)

    def test_updates_fields(self):
        update_trip(self.trip, name="Renamed")

        self.trip.refresh_from_db()
        self.assertEqual(self.trip.name, "Renamed")

    def test_refuses_a_free_age_above_the_oldest_child(self):
        update_trip(self.trip, free_under_age=12, child_max_age=11)

        with self.assertRaises(ValidationError) as ctx:
            update_trip(self.trip, child_max_age=5)

        self.assertIn("free_under_age", ctx.exception.message_dict)
        self.trip.refresh_from_db()
        self.assertEqual(self.trip.child_max_age, 11)

    def test_categories_are_only_added_never_removed(self):
        kept = CategoryFactory()
        added = CategoryFactory()
        self.trip.categories.set([kept])

        update_trip(self.trip, categories=[added])

        self.assertEqual(set(self.trip.categories.all()), {kept, added})

    def test_a_given_link_list_replaces_the_current_one(self):
        self.trip.facilities.set([FacilityFactory()])
        replacement = FacilityFactory()

        update_trip(self.trip, facilities=[replacement])

        self.assertEqual(list(self.trip.facilities.all()), [replacement])

    def test_links_left_out_stay_as_they_are(self):
        facility = FacilityFactory()
        self.trip.facilities.set([facility])

        update_trip(self.trip, name="Renamed")

        self.assertEqual(list(self.trip.facilities.all()), [facility])

    def test_itinerary_is_upserted_by_day(self):
        TripItineraryFactory(trip=self.trip, day_index=1, title="Old day one")
        TripItineraryFactory(trip=self.trip, day_index=2, title="Day two")

        update_trip(self.trip, itinerary=[{"day_index": 1, "title": "New day one"}])

        titles = dict(self.trip.itinerary_days.values_list("day_index", "title"))
        self.assertEqual(titles, {1: "New day one", 2: "Day two"})


class SetTripWishlistedTestCase(TestCase):
    def setUp(self):
        super().setUp()
        self.user = UserFactory()
        self.trip = TripFactory(trip_schedule=None)

    def is_saved(self):
        """Whether the trip is on the user's wishlist."""
        return self.trip.wishlisted_by.filter(user=self.user).exists()

    def test_asking_twice_leaves_it_as_asked(self):
        for is_wished in (True, True, False, False):
            with self.subTest(is_wished=is_wished):
                set_trip_wishlisted(self.user, self.trip, is_wished)
                self.assertIs(self.is_saved(), is_wished)

    def test_removing_leaves_other_peoples_wishlists_alone(self):
        other_user = UserFactory()
        set_trip_wishlisted(other_user, self.trip, True)

        set_trip_wishlisted(self.user, self.trip, False)

        self.assertTrue(self.trip.wishlisted_by.filter(user=other_user).exists())


class ToggleTripWishlistTestCase(TestCase):
    def setUp(self):
        super().setUp()
        self.user = UserFactory()
        self.trip = TripFactory(trip_schedule=None)

    def test_adds_a_trip_that_is_not_wished(self):
        self.assertTrue(toggle_trip_wishlist(self.user, self.trip))
        self.assertTrue(self.trip.wishlisted_by.filter(user=self.user).exists())

    def test_removes_a_trip_that_is_already_wished(self):
        toggle_trip_wishlist(self.user, self.trip)

        self.assertFalse(toggle_trip_wishlist(self.user, self.trip))
        self.assertFalse(self.trip.wishlisted_by.filter(user=self.user).exists())
