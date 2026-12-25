from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Q
from django.utils import timezone

from apps.attendance.models import AttendanceRecord


class Command(BaseCommand):
    help = 'Preview or clear attendance GPS fields older than the configured retention period.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--days',
            type=int,
            default=90,
            help='Retain Clock In GPS data for this many days (default: 90).',
        )
        parser.add_argument(
            '--execute',
            action='store_true',
            help='Actually clear expired GPS fields. Without this flag, only preview the count.',
        )

    def handle(self, *args, **options):
        days = options['days']
        if days < 1:
            raise CommandError('--days must be at least 1.')

        cutoff = timezone.now() - timedelta(days=days)
        expired = AttendanceRecord.objects.filter(
            clock_in_location_captured_at__lt=cutoff,
        ).filter(
            Q(clock_in_latitude__isnull=False)
            | Q(clock_in_longitude__isnull=False)
            | Q(clock_in_accuracy_meters__isnull=False)
        )
        count = expired.count()

        if options['execute']:
            updated = expired.update(
                clock_in_latitude=None,
                clock_in_longitude=None,
                clock_in_accuracy_meters=None,
                clock_in_location_captured_at=None,
            )
            self.stdout.write(self.style.SUCCESS(
                f'Cleared GPS fields from {updated} attendance record(s) older than {days} days.'
            ))
        else:
            self.stdout.write(
                f'DRY RUN: {count} attendance record(s) have GPS data older than {days} days. '
                'No data changed. Re-run with --execute to clear GPS fields.'
            )
