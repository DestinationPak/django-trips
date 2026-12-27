from django.contrib import admin
from django.test import RequestFactory, TestCase

from django_trips.choices import ScheduleStatus
from django_trips.models import CustomTrip, Trip, TripWishlist
from django_trips.services import cancel_trip_booking, create_trip_booking, set_trip_wishlisted
from django_trips.tests.factories import (
    CustomTripFactory,
    TripFactory,
    TripScheduleFactory,
    UserFactory,
)


class UserDeletionTestCase(TestCase):
    """Deleting a user keeps the trips they added and the bookings they made."""

    @classmethod
    def setUpTestData(cls):
        """A guest's booking on a trip that someone else added."""
        cls.trip_creator = UserFactory()
        cls.guest = UserFactory()
        cls.trip = TripFactory(created_by=cls.trip_creator, trip_schedule=None)
        cls.schedule = TripScheduleFactory(
            trip=cls.trip, status=ScheduleStatus.PUBLISHED, available_seats=10, booked_seats=0
        )
        cls.booking = create_trip_booking(
            cls.trip,
            cls.schedule,
            full_name="Ayesha Khan",
            email="ayesha@example.com",
            phone_number="+923001234567",
            target_date=cls.schedule.start_date,
            adults=2,
            terms_accepted=True,
            created_by=cls.guest,
        )

    def test_deleting_the_creator_keeps_the_trip_and_its_bookings(self):
        """The trip loses only its creator, and its booking keeps its guest."""
        self.trip_creator.delete()

        self.trip.refresh_from_db()
        self.booking.refresh_from_db()
        self.assertIsNone(self.trip.created_by)
        self.assertEqual(self.booking.created_by, self.guest)

    def test_deleting_the_guest_keeps_the_booking_and_its_seats(self):
        """The booking still holds its seats, and cancelling gives them back once."""
        self.guest.delete()

        self.booking.refresh_from_db()
        self.schedule.refresh_from_db()
        self.assertIsNone(self.booking.created_by)
        self.assertEqual(self.booking.email, "ayesha@example.com")
        self.assertEqual(self.schedule.booked_seats, 2)

        cancel_trip_booking(self.booking)
        self.schedule.refresh_from_db()
        self.assertEqual(self.schedule.booked_seats, 0)

    def test_deleting_a_user_deletes_their_wishlist_and_custom_trips(self):
        """What only that person used goes with them, and the saved trip stays."""
        set_trip_wishlisted(self.guest, self.trip, True)
        CustomTripFactory(user=self.guest)

        self.guest.delete()

        self.assertFalse(TripWishlist.objects.exists())
        self.assertFalse(CustomTrip.objects.exists())
        self.assertTrue(Trip.objects.filter(pk=self.trip.pk).exists())

    def test_the_admin_saves_a_trip_without_a_creator(self):
        """Staff can still edit a trip whose creator was deleted."""
        request = RequestFactory().get("/")
        request.user = UserFactory(is_staff=True, is_superuser=True)
        form_class = admin.site.get_model_admin(Trip).get_form(request)
        self.assertFalse(form_class.base_fields["created_by"].required)
