from django.contrib.auth import get_user_model
from django.test import TestCase

from .models import Favourite


class FavouritePrimaryKeyTests(TestCase):
    def test_user_and_feature_key_form_the_primary_key(self):
        user = get_user_model().objects.create_user(email="student@example.com")
        favourite = Favourite.objects.create(
            user=user, feature_key="maintenance", position=1
        )

        self.assertEqual(favourite.pk, (user.pk, "maintenance"))
        self.assertEqual(Favourite.objects.get(pk=favourite.pk), favourite)
