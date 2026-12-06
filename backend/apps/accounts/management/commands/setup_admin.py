import os
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

User = get_user_model()


class Command(BaseCommand):
    help = "Create an administrator account (supports multiple admins)."

    def add_arguments(self, parser):
        parser.add_argument("--username", type=str, default=os.getenv("INITIAL_ADMIN_USERNAME", ""))
        parser.add_argument("--password", type=str, default=os.getenv("INITIAL_ADMIN_PASSWORD", ""))
        parser.add_argument("--email", type=str, default=os.getenv("INITIAL_ADMIN_EMAIL", ""))
        parser.add_argument("--full-name", type=str, default="Administrator")

    def handle(self, *args, **options):
        username = (options["username"] or "").strip()
        password = options["password"] or ""
        if not username or not password:
            raise CommandError(
                "Provide --username and --password or set INITIAL_ADMIN_USERNAME and INITIAL_ADMIN_PASSWORD."
            )

        if User.objects.filter(username=username).exists():
            self.stdout.write(self.style.WARNING(f"User '{username}' already exists. Skipped."))
            return

        user = User.objects.create_superuser(
            username=username,
            email=options["email"] or "",
            password=password,
            full_name=options["full_name"],
            role=User.Role.ADMIN,
        )
        self.stdout.write(self.style.SUCCESS(f"Administrator '{user.username}' created successfully."))
