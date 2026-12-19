from django.core.management.base import BaseCommand

from apps.bookings.services import expire_offers


class Command(BaseCommand):
    help = "Mark expired accommodation offers as expired and release their dates."

    def handle(self, *args, **options):
        count = expire_offers()
        self.stdout.write(self.style.SUCCESS(f"Expired {count} booking offer(s)."))
