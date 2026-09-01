from django.core.management.base import BaseCommand

from wallet.services import release_available_commissions


class Command(BaseCommand):
    help = "Release commissions whose holding period has expired."

    def handle(self, *args, **options):
        released = release_available_commissions()

        self.stdout.write(
            self.style.SUCCESS(
                f"Released {len(released)} commission(s)."
            )
        )
