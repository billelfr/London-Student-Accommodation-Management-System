from django.contrib import admin
from django.test import SimpleTestCase

from .admin import AccommodationAdmin, AccommodationFacilityInline
from .models import Accommodation, AccommodationFacility


class AccommodationFacilityAdminTests(SimpleTestCase):
    def test_facility_links_are_editable_inline_on_accommodation(self):
        inline_models = {inline.model for inline in AccommodationAdmin.inlines}

        self.assertIn(AccommodationFacility, inline_models)
        self.assertEqual(AccommodationFacilityInline.model, AccommodationFacility)
        self.assertIn(Accommodation, admin.site._registry)
        self.assertTrue(
            any(
                inline.model is AccommodationFacility
                for inline in admin.site._registry[Accommodation].inlines
            )
        )

    def test_duplicate_accommodation_facility_pair_is_database_constrained(self):
        unique_pairs = {
            tuple(constraint.fields)
            for constraint in AccommodationFacility._meta.constraints
            if constraint.__class__.__name__ == "UniqueConstraint"
        }

        self.assertIn(("accommodation", "facility"), unique_pairs)
