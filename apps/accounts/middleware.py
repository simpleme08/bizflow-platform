from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import reverse

from .models import AccountSecurity


class ForcePasswordChangeMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        if not request.user.is_authenticated:
            return None
        if request.path.startswith(('/password-change/', '/logout/', '/static/', '/media/')):
            return None
        try:
            required = request.user.account_security.force_password_change
        except AccountSecurity.DoesNotExist:
            required = False
        if required:
            if 'application/json' in request.headers.get('Accept', ''):
                return JsonResponse({
                    'detail': 'Change your temporary password before using the time clock.',
                    'password_change_required': True,
                    'change_password_url': reverse('password-change'),
                }, status=403)
            return redirect('password-change')
        return None
