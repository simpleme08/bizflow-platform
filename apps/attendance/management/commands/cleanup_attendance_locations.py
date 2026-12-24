from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.attendance.models import AttendanceRecord
from apps.organization.models import Organization


class Command(BaseCommand):
    help = 'Clear expired attendance GPS coordinates while preserving attendance records and timestamps.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Report how many GPS location sets would be cleared without changing records.',
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        now = timezone.now()
        clock_in_cleared = 0
        clock_out_cleared = 0

        for organization in Organization.objects.only('id', 'name', 'attendance_location_retention_days').iterator():
            cutoff = now - timedelta(days=organization.attendance_location_retention_days)
            expired_clock_in = AttendanceRecord.objects.filter(
                employee__organization_id=organization.id,
                clock_in_location_captured_at__lt=cutoff,
            )
            expired_clock_out = AttendanceRecord.objects.filter(
                employee__organization_id=organization.id,
                clock_out_location_captured_at__lt=cutoff,
            )

            clock_in_cleared += expired_clock_in.count()
            clock_out_cleared += expired_clock_out.count()

            if not dry_run:
                expired_clock_in.update(
                    clock_in_latitude=None,
                    clock_in_longitude=None,
                    clock_in_accuracy_meters=None,
                    clock_in_location_captured_at=None,
                )
                expired_clock_out.update(
                    clock_out_latitude=None,
                    clock_out_longitude=None,
                    clock_out_accuracy_meters=None,
                    clock_out_location_captured_at=None,
                )

        action = 'Would clear' if dry_run else 'Cleared'
        self.stdout.write(
            self.style.SUCCESS(
                f'{action} {clock_in_cleared} expired clock-in GPS sets and '
                f'{clock_out_cleared} expired clock-out GPS sets.'
            )
        )
