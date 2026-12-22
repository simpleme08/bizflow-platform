from datetime import datetime, timedelta

from django.db import transaction
from django.utils import timezone

from apps.employees.models import Employee

from .models import AttendanceRecord


class AttendanceCalculator:
    @staticmethod
    def calculate(record, records=None):
        is_saved = not record._state.adding
        if records is None:
            records = (
                list(AttendanceRecord.objects.filter(
                    employee_id=record.employee_id,
                    attendance_date=record.attendance_date,
                ).order_by('time_in', 'segment_number'))
                if is_saved else [record]
            )
        completed = [item for item in records if item.time_in and item.time_out]
        if not completed:
            return {'late_minutes': 0, 'undertime_minutes': 0, 'overtime_minutes': 0}

        first = min(completed, key=lambda item: (item.time_in, item.segment_number))
        last = max(completed, key=lambda item: (item.time_out, item.segment_number))
        has_open_segment = any(item.time_in and not item.time_out for item in records)
        late = undertime = overtime = 0

        first_shift = first.effective_shift
        is_first = record.pk == first.pk if is_saved else record is first
        if first_shift and is_first:
            scheduled_start = timezone.make_aware(
                datetime.combine(first.attendance_date, first_shift.start_time)
            )
            late = max(0, int((first.time_in - scheduled_start).total_seconds() // 60))

        last_shift = last.effective_shift
        is_last = record.pk == last.pk if is_saved else record is last
        if last_shift and is_last and not has_open_segment:
            scheduled_end = timezone.make_aware(
                datetime.combine(last.attendance_date, last_shift.end_time)
            )
            if last_shift.end_time <= last_shift.start_time:
                scheduled_end += timedelta(days=1)
            undertime = max(0, int((scheduled_end - last.time_out).total_seconds() // 60))
            overtime = max(0, int((last.time_out - scheduled_end).total_seconds() // 60))

        return {
            'late_minutes': late,
            'undertime_minutes': undertime,
            'overtime_minutes': overtime,
        }

    @classmethod
    def update_record(cls, record):
        if record._state.adding:
            metrics = cls.calculate(record, records=[record])
            for field, value in metrics.items():
                setattr(record, field, value)
            return record

        with transaction.atomic():
            Employee.objects.select_for_update().get(pk=record.employee_id)
            records = list(
                AttendanceRecord.objects.select_for_update(of=('self',))
                .filter(employee_id=record.employee_id, attendance_date=record.attendance_date)
                .select_related('assignment__shift_template', 'clock_shift')
                .order_by('time_in', 'segment_number')
            )
            for item in records:
                metrics = cls.calculate(item, records=records)
                for field, value in metrics.items():
                    setattr(item, field, value)
            if records:
                AttendanceRecord.objects.bulk_update(
                    records,
                    ('late_minutes', 'undertime_minutes', 'overtime_minutes'),
                )
                current = next((item for item in records if item.pk == record.pk), None)
                if current is not None:
                    record.late_minutes = current.late_minutes
                    record.undertime_minutes = current.undertime_minutes
                    record.overtime_minutes = current.overtime_minutes
        return record
