import os

from django.core.management.base import BaseCommand, CommandError

from accounts.models import AuthUser


class Command(BaseCommand):
    help = "Create the first Super Admin (no branch). Safe to re-run: does nothing if the email already exists."

    def add_arguments(self, parser):
        parser.add_argument("--email", default=os.environ.get("SUPERADMIN_EMAIL"))
        parser.add_argument("--password", default=os.environ.get("SUPERADMIN_PASSWORD"))

    def handle(self, *args, **opts):
        email, password = opts["email"], opts["password"]
        if not email or not password:
            raise CommandError("Provide --email and --password (or SUPERADMIN_EMAIL / SUPERADMIN_PASSWORD).")
        if AuthUser.objects.filter(email=email).exists():
            self.stdout.write(self.style.WARNING(f"{email} already exists - nothing to do."))
            return

        extra = {}
        if any(f.name == "is_verified" for f in AuthUser._meta.get_fields()):
            extra["is_verified"] = True
        user = AuthUser(email=email, role="super_admin", branch=None, is_staff=True, is_superuser=True, **extra)
        user.set_password(password)
        user.save()
        self.stdout.write(self.style.SUCCESS(f"Super Admin created: {email}"))