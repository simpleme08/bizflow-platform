from django.contrib import admin
from .models import ReportRun, SavedReportDefinition


@admin.register(SavedReportDefinition)
class SavedReportDefinitionAdmin(admin.ModelAdmin):
    list_display = ('name', 'dataset', 'organization', 'created_by', 'is_shared', 'created_at')
    list_filter = ('dataset', 'is_shared')
    search_fields = ('name', 'organization__name', 'created_by__username')
    readonly_fields = ('created_at', 'updated_at')


@admin.register(ReportRun)
class ReportRunAdmin(admin.ModelAdmin):
    list_display = ('definition', 'generated_by', 'generated_at', 'row_count', 'output_format')
    readonly_fields = ('created_at', 'updated_at', 'generated_at', 'row_count', 'filters_snapshot', 'output_format')
