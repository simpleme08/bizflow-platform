import csv
from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal
from io import StringIO

from django.db.models import Sum
from django.http import HttpResponse, JsonResponse

from apps.core.models import AuditEvent
from django.views.decorators.http import require_GET

from .models import PayrollPeriod, PayrollRecord
from .services import PayrollCalculator, PhilippinePayrollRules
from .views import _membership


EXPORT_TYPES = {'sss', 'philhealth', 'pagibig', 'bir-1601c'}
ZERO = Decimal('0.00')


def _csv_response(filename, headers, rows):
    buffer = StringIO()
    writer = csv.writer(buffer)
    writer.writerow(headers)
    writer.writerows(rows)
    response = HttpResponse(buffer.getvalue(), content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    response['Cache-Control'] = 'private, no-store'
    response['Pragma'] = 'no-cache'
    response['X-Content-Type-Options'] = 'nosniff'
    return response


def _remittance_csv_response(request, period, export_type, filename, headers, rows):
    response = _csv_response(filename, headers, rows)
    AuditEvent.objects.create(
        organization=period.organization,
        actor=request.user,
        action='payroll.remittance_exported',
        entity_type='PayrollPeriod',
        entity_id=str(period.id),
        details={'export_type': export_type},
    )
    return response


def _period_records(period):
    return PayrollRecord.objects.filter(
        payroll_period=period,
        employee__organization=period.organization,
    ).select_related('employee', 'employee__payroll_profile')


def _employee_name(employee):
    return f'{employee.last_name}, {employee.first_name}'.strip(', ')


@require_GET
def payroll_remittance_export(request, period_id, export_type):
    if not request.user.is_authenticated:
        return JsonResponse({'detail': 'Authentication credentials were not provided.'}, status=401)
    membership = _membership(request, 'manage_payroll')
    if membership is None:
        return JsonResponse({'detail': 'Payroll management permission is required.'}, status=403)
    if export_type not in EXPORT_TYPES:
        return JsonResponse({'detail': 'Unsupported remittance export type.'}, status=404)
    try:
        period = PayrollPeriod.objects.get(id=period_id, organization=membership.organization)
    except PayrollPeriod.DoesNotExist:
        return JsonResponse({'detail': 'Payroll period not found.'}, status=404)

    if export_type != 'bir-1601c':
        if period.status not in (PayrollPeriod.Status.APPROVED, PayrollPeriod.Status.PAID):
            return JsonResponse(
                {'detail': 'Payroll remittance exports are available only after the entire period is approved or paid.'},
                status=409,
            )

        records_queryset = _period_records(period)
        if records_queryset.exclude(status__in=(PayrollRecord.Status.APPROVED, PayrollRecord.Status.PAID)).exists():
            return JsonResponse(
                {'detail': 'Every payroll record must be approved or paid before remittance export.'},
                status=409,
            )
        records = list(records_queryset)
    if export_type == 'sss':
        rows = []
        for record in records:
            profile = getattr(record.employee, 'payroll_profile', None)
            rows.append([
                getattr(profile, 'sss_number', '') if profile else '',
                record.employee.employee_number,
                _employee_name(record.employee),
                period.start_date.isoformat(),
                period.end_date.isoformat(),
                f'{record.sss_employee:.2f}',
                f'{record.sss_employer:.2f}',
                f'{(record.sss_employee + record.sss_employer):.2f}',
            ])
        return _remittance_csv_response(
            request, period, export_type, f'sss-remittance-{period.end_date:%Y-%m}.csv',
            ['SSS Number', 'Employee Number', 'Employee Name', 'Period Start', 'Period End', 'EE Share', 'ER Share', 'Total'],
            rows,
        )

    if export_type == 'philhealth':
        rows = []
        for record in records:
            profile = getattr(record.employee, 'payroll_profile', None)
            rows.append([
                getattr(profile, 'philhealth_number', '') if profile else '',
                record.employee.employee_number,
                _employee_name(record.employee),
                period.start_date.strftime('%Y%m'),
                f'{record.philhealth_employee:.2f}',
                f'{record.philhealth_employer:.2f}',
                f'{(record.philhealth_employee + record.philhealth_employer):.2f}',
            ])
        return _remittance_csv_response(
            request, period, export_type, f'philhealth-remittance-{period.end_date:%Y-%m}.csv',
            ['PhilHealth Number', 'Employee Number', 'Employee Name', 'Period Covered', 'EE Share', 'ER Share', 'Total'],
            rows,
        )

    if export_type == 'pagibig':
        rows = []
        for record in records:
            profile = getattr(record.employee, 'payroll_profile', None)
            rows.append([
                getattr(profile, 'pagibig_number', '') if profile else '',
                record.employee.employee_number,
                _employee_name(record.employee),
                period.end_date.strftime('%Y%m'),
                f'{record.pagibig_employee:.2f}',
                f'{record.pagibig_employer:.2f}',
                '',
            ])
        return _remittance_csv_response(
            request, period, export_type, f'pagibig-remittance-{period.end_date:%Y-%m}.csv',
            ['Pag-IBIG ID/RTN', 'Employee Number', 'Employee Name', 'Percov', 'EE Share', 'ER Share', 'Remarks'],
            rows,
        )

    # BIR 1601-C is a monthly aggregate calculation sheet, not a claimed
    # eFPS upload layout. A semi-monthly export must include both finalized
    # periods so the same monthly return is not generated from half a month.
    period_month_start = period.start_date.replace(day=1)
    month_end = date(
        period_month_start.year,
        period_month_start.month,
        monthrange(period_month_start.year, period_month_start.month)[1],
    )
    if period.end_date != month_end:
        return JsonResponse(
            {'detail': 'BIR 1601-C export requires the month-end payroll period to be finalized.'},
            status=409,
        )

    monthly_periods = PayrollPeriod.objects.filter(
        organization=period.organization,
        frequency=period.frequency,
        start_date__year=period_month_start.year,
        start_date__month=period_month_start.month,
    )
    expected_start = period_month_start
    for monthly_period in monthly_periods.order_by('start_date', 'end_date'):
        if monthly_period.start_date != expected_start or monthly_period.end_date > month_end:
            return JsonResponse(
                {'detail': 'BIR 1601-C export requires payroll periods to cover the complete calendar month without gaps or overlaps.'},
                status=409,
            )
        expected_start = monthly_period.end_date + timedelta(days=1)
    if expected_start != month_end + timedelta(days=1):
        return JsonResponse(
            {'detail': 'BIR 1601-C export requires payroll periods to cover the complete calendar month without gaps or overlaps.'},
            status=409,
        )
    if monthly_periods.exclude(
        status__in=(PayrollPeriod.Status.APPROVED, PayrollPeriod.Status.PAID)
    ).exists():
        return JsonResponse(
            {'detail': 'BIR 1601-C export is available only after every payroll period in the month is approved or paid.'},
            status=409,
        )

    monthly_records = PayrollRecord.objects.filter(
        payroll_period__in=monthly_periods,
        employee__organization=period.organization,
    ).select_related('employee', 'employee__payroll_profile', 'payroll_period')
    if monthly_records.exclude(
        status__in=(PayrollRecord.Status.APPROVED, PayrollRecord.Status.PAID)
    ).exists():
        return JsonResponse(
            {'detail': 'Every payroll record in the month must be approved or paid before BIR 1601-C export.'},
            status=409,
        )
    records = list(monthly_records)

    total_compensation = sum((r.gross_pay for r in records), ZERO)
    total_statutory = sum((r.statutory_deductions for r in records), ZERO)
    total_tax = sum((r.withholding_tax for r in records), ZERO)
    total_thirteenth = sum((r.thirteenth_month for r in records), ZERO)

    # The ₱90,000 exemption is per employee and annual. Allocate only the
    # remaining exemption to each employee's 13th-month benefits this month.
    current_thirteenth_by_employee = {}
    for record in records:
        current_thirteenth_by_employee[record.employee_id] = (
            current_thirteenth_by_employee.get(record.employee_id, ZERO)
            + record.thirteenth_month
        )
    prior_thirteenth_by_employee = {
        row['employee_id']: row['total'] or ZERO
        for row in PayrollRecord.objects.filter(
            employee_id__in=current_thirteenth_by_employee,
            employee__organization=period.organization,
            payroll_period__end_date__year=period_month_start.year,
            payroll_period__end_date__lt=period_month_start,
            status__in=(PayrollRecord.Status.APPROVED, PayrollRecord.Status.PAID),
        ).values('employee_id').annotate(total=Sum('thirteenth_month'))
    }
    exempt_thirteenth = sum((
        min(
            current_amount,
            max(
                ZERO,
                PhilippinePayrollRules.THIRTEENTH_MONTH_EXEMPTION
                - prior_thirteenth_by_employee.get(employee_id, ZERO),
            ),
        )
        for employee_id, current_amount in current_thirteenth_by_employee.items()
    ), ZERO)

    mwe_basic = ZERO
    mwe_ot_holiday_nd = ZERO
    for record in records:
        profile = getattr(record.employee, 'payroll_profile', None)
        if not profile or not profile.minimum_wage_earner:
            continue
        record_period = record.payroll_period
        wage_rate = PayrollCalculator._wage_rate_for_employee(record.employee, record_period)
        salary = PayrollCalculator._salary_for_period(record.employee, record_period)
        if wage_rate is None or salary is None:
            continue
        daily_rate = salary.basic_salary / PayrollCalculator.WORKING_DAYS
        if daily_rate <= wage_rate.daily_rate:
            periods = PayrollCalculator.periods_per_month(record_period)
            qualifying_regular = min(record.basic_pay, PhilippinePayrollRules.money(wage_rate.daily_rate * PayrollCalculator.WORKING_DAYS / periods))
            mwe_basic += qualifying_regular
            mwe_ot_holiday_nd += record.overtime_pay + record.holiday_pay + record.night_differential

    # taxable_supplementary is taxable by definition, so it must never be reported
    # as "other non-taxable compensation".
    other_non_taxable = ZERO
    total_non_taxable = mwe_basic + mwe_ot_holiday_nd + exempt_thirteenth + total_statutory + other_non_taxable
    taxable_compensation = max(ZERO, total_compensation - total_non_taxable)
    rows = [[
        period_month_start.strftime('%m/%Y'),
        f'{total_compensation:.2f}',
        f'{mwe_basic:.2f}',
        f'{mwe_ot_holiday_nd:.2f}',
        f'{total_thirteenth:.2f}',
        '0.00',
        f'{total_statutory:.2f}',
        f'{other_non_taxable:.2f}',
        f'{total_non_taxable:.2f}',
        f'{taxable_compensation:.2f}',
        f'{total_tax:.2f}',
        '0.00',
        f'{total_tax:.2f}',
        '',
    ]]
    return _remittance_csv_response(
        request, period, export_type, f'bir-1601c-{period_month_start:%Y-%m}.csv',
        ['For the Month', 'Total Compensation', 'MWE Statutory Minimum Wage', 'MWE Holiday/OT/NSD', '13th Month and Other Benefits', 'De Minimis Benefits', 'Employee Statutory Contributions', 'Other Non-Taxable Compensation', 'Total Non-Taxable Compensation', 'Net/Taxable Compensation Basis', 'Total Taxes Withheld', 'Prior-Period Adjustment', 'Tax Required for Remittance', 'Notes'],
        rows,
    )
