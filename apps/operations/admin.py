from django.contrib import admin
from .models import ApprovalRequest, Announcement, CompensationChange, DocumentAcknowledgement, EmployeeDocument, ExternalConnector, OffboardingTask, ProfileChangeRequest, Project, TimesheetEntry

# Confidential Employee Relations records are intentionally not registered in
# the generic Django admin. Access is controlled by organization membership and
# per-case grants in the Employee Relations workspace.
admin.site.register([ApprovalRequest, Announcement, CompensationChange, DocumentAcknowledgement, EmployeeDocument, ExternalConnector, OffboardingTask, ProfileChangeRequest, Project, TimesheetEntry])
