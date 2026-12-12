from django.core.management.base import BaseCommand

from apps.accounts.models import Role


class Command(BaseCommand):
    help = "Creates the application's standard roles if they do not exist."

    def handle(self, *args, **options):
        names = (
            "student",
            "accommodation_officer",
            "residence_manager",
            "finance",
            "reception",
            "maintenance",
            "manager",
        )

        created_count = 0
        for name in names:
            _, created = Role.objects.get_or_create(name=name)
            if created:
                created_count += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded roles: {created_count} created, {len(names) - created_count} already existed."
            )
        )
