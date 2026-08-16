"""Active-company middleware.

Resolves the Tally-style active company for every authenticated request and
exposes it as ``request.active_company`` so views and services never read the
raw session themselves.

When the user belongs to at least one company but has not selected one
(and cannot be auto-opened), every page except the company-selection flow
redirects to ``company:select`` — the app behaves like Tally: Login ->
Company Selection -> Open Company -> Modules.
"""
from django.shortcuts import redirect

from company.services import get_active_company, has_memberships

# Views that may run without an active company (selection flow + auth).
EXEMPT_PATHS = (
    "/company/select/",
    "/company/open/",
    "/company/add/",
    "/company/close/",
    "/company/switch-company/",
    "/accounts/",
    "/admin/",
)


class ActiveCompanyMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.active_company = None
        if request.user.is_authenticated:
            company = get_active_company(request)
            request.active_company = company
            if (
                company is None
                and has_memberships(request.user)
                and request.method == "GET"
                and not request.path.startswith(EXEMPT_PATHS)
            ):
                return redirect("company:select")
        return self.get_response(request)