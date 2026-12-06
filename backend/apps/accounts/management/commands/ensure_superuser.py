from django.core.management.base import BaseCommand

from apps.accounts.superuser import ensure_initial_superuser


class Command(BaseCommand):
    help = (
        "Create a Django superuser from DJANGO_SUPERUSER_* (or INITIAL_ADMIN_*) "
        "environment variables only if no superuser exists."
    )

    def add_arguments(self, parser):
        parser.add_argument("--username", type=str, default=None)
        parser.add_argument("--password", type=str, default=None)
        parser.add_argument("--email", type=str, default=None)
        parser.add_argument("--full-name", type=str, default=None)

    def handle(self, *args, **options):
        result = ensure_initial_superuser(
            username=options["username"],
            password=options["password"],
            email=options["email"],
            full_name=options["full_name"],
        )
        if result.status == "created":
            self.stdout.write(self.style.SUCCESS(result.message))
        elif result.status == "skipped_exists":
            self.stdout.write(result.message)
        else:
            self.stdout.write(self.style.WARNING(result.message))
