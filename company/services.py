"""Service layer for Company / FinancialYear context and date validation.

Every request resolves an active company + financial year (session choice,
falling back to defaults). All financial/inventory transactions must call
validate_transaction_date() so nothing is posted outside the active year
or into a closed year.

Multi-company rules (Tally-style):

- A user may open only companies they have an active CompanyMembership in
  (superusers bypass membership checks).
- get_active_company() honours the session choice first, then falls back:
  1. the user's single company membership (auto-open, configurable),
  2. the legacy default company when the user has no memberships at all
     (Phase 1-3 bootstrap mode).
- Every company-owned model must carry a company FK; services and views
  filter by the active company so Company A's data never leaks into
  Company B.
"""
from datetime import date

from django.conf import settings

from .models import Company, CompanyMembership, FinancialYear

SESSION_COMPANY_KEY = "active_company_id"
SESSION_YEAR_KEY = "active_financial_year_id"


# ---------------------------------------------------------------------------
# Default company (used as FK default while migrating / direct creation)
# ---------------------------------------------------------------------------

def get_default_company():
    """The legacy fallback company: the flagged default, else the first
    active one. Created lazily so raw model saves (admin, scripts, tests)
    always land in a real company instead of failing."""
    company = Company.objects.filter(is_default=True, is_active=True).first()
    if company:
        return company
    company = Company.objects.filter(is_active=True).order_by("id").first()
    if company:
        return company
    return Company.objects.create(name="Default Company", is_active=True)


def get_default_company_id():
    company = get_default_company()
    return company.pk


# ---------------------------------------------------------------------------
# Membership
# ---------------------------------------------------------------------------

def user_companies(user):
    """Companies the user may open (active memberships; superusers see all)."""
    if user is None:
        return Company.objects.none()
    if user.is_superuser:
        return Company.objects.filter(is_active=True)
    return Company.objects.filter(
        is_active=True,
        memberships__user=user,
        memberships__is_active=True,
    ).distinct()


def user_has_company_access(user, company):
    """True when `user` may operate inside `company` (membership or superuser)."""
    if user is None or company is None:
        return False
    if user.is_superuser:
        return True
    return CompanyMembership.objects.filter(
        user=user, company=company, is_active=True
    ).exists()


def has_memberships(user):
    if user is None:
        return False
    if user.is_superuser:
        return user_companies(user).exists()
    return CompanyMembership.objects.filter(user=user, is_active=True).exists()


# ---------------------------------------------------------------------------
# Active context resolution
# ---------------------------------------------------------------------------

def get_active_company_id(request=None):
    """Company id for the current context.

    - Session choice, validated against the user's memberships.
    - Auto-open when the user has exactly one company (configurable via
      settings.AUTO_OPEN_SINGLE_COMPANY).
    - Legacy fallback (default company / first active) for users that have
      no memberships yet, so Phase 1-3 data keeps working unchanged.
    """
    user = getattr(request, "user", None) if request is not None else None
    if request is not None:
        company_id = request.session.get(SESSION_COMPANY_KEY)
        if company_id:
            company = Company.objects.filter(pk=company_id, is_active=True).first()
            if company and (user_has_company_access(user, company) or not has_memberships(user)):
                return company_id
    if user is not None and has_memberships(user):
        if getattr(settings, "AUTO_OPEN_SINGLE_COMPANY", True):
            companies = list(user_companies(user))
            if len(companies) == 1:
                return companies[0].pk
        return None
    default = Company.objects.filter(is_default=True, is_active=True).first()
    if default:
        return default.pk
    first = Company.objects.filter(is_active=True).first()
    return first.pk if first else None


def get_active_company(request=None):
    company_id = get_active_company_id(request)
    if company_id:
        return Company.objects.filter(pk=company_id, is_active=True).first()
    return None


def require_active_company(request):
    """The active company or None; raises nothing — callers render the
    selection screen when it is missing."""
    return get_active_company(request)


def get_active_financial_year(request=None, company=None):
    company = company or get_active_company(request)
    if company is None:
        return None
    year_id = None
    if request is not None:
        year_id = request.session.get(SESSION_YEAR_KEY)
        year = FinancialYear.objects.filter(pk=year_id, company=company).first()
        if year:
            return year
    return FinancialYear.objects.filter(company=company, is_active=True).first()


def set_active_company(request, company):
    request.session[SESSION_COMPANY_KEY] = company.pk
    request.session.pop(SESSION_YEAR_KEY, None)


def set_active_financial_year(request, financial_year):
    request.session[SESSION_YEAR_KEY] = financial_year.pk
    request.session[SESSION_COMPANY_KEY] = financial_year.company_id


def close_active_company(request):
    """Tally-style 'Close Company': keep the user logged in but return to
    company selection (session context cleared, user session intact)."""
    request.session.pop(SESSION_COMPANY_KEY, None)
    request.session.pop(SESSION_YEAR_KEY, None)


# ---------------------------------------------------------------------------
# Transaction date validation
# ---------------------------------------------------------------------------

def validate_transaction_date(transaction_date, financial_year=None):
    """Reject a transaction date outside the given financial year or in a
    closed year.

    - financial_year is None (bootstrap/legacy mode, no year configured):
      no-op. Callers must pass the year explicitly; this function never
      re-resolves the active year, because doing so without a request picks
      an arbitrary company (and its possibly closed year).
    - Date outside [start, end]: ValueError.
    - Year closed: ValueError.

    Raises ValueError with a user-friendly message on failure.
    """
    if financial_year is None:
        return
    if financial_year.is_closed:
        raise ValueError(
            f"Financial year {financial_year.name} is closed. No transactions can be recorded in it."
        )
    if not financial_year.contains(transaction_date):
        raise ValueError(
            f"Date {transaction_date} is outside the active financial year {financial_year.name} "
            f"({financial_year.start_date_bs} to {financial_year.end_date_bs})."
        )


def validate_transaction_date_for_request(request, transaction_date):
    """Same as validate_transaction_date() but resolves the year from the
    request's active context (use inside views)."""
    return validate_transaction_date(transaction_date, get_active_financial_year(request))


def financial_year_for_date(company, ad_date):
    """The financial year of `company` that contains `ad_date` (if any)."""
    if company is None:
        return None
    return FinancialYear.objects.filter(company=company, start_date__lte=ad_date, end_date__gte=ad_date).first()


def today_bs_display():
    from .nepali_calendar import format_bs, today_bs

    return format_bs(today_bs())