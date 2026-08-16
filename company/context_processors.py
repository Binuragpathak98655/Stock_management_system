from .models import Company, FinancialYear
from .services import get_active_company, get_active_financial_year, has_memberships, today_bs_display, user_companies


def current_context(request):
    """Expose the active Company + FinancialYear (and today's BS date) to
    every template, including the top-bar selectors."""
    if not request.user.is_authenticated:
        return {}
    company = get_active_company(request)
    if has_memberships(request.user):
        companies = user_companies(request.user)
    else:
        companies = Company.objects.filter(is_active=True)
    return {
        "active_company": company,
        "active_financial_year": get_active_financial_year(request, company),
        "companies_list": list(companies) if company else [],
        "financial_years_list": (
            list(FinancialYear.objects.filter(company=company)) if company else []
        ),
        "today_bs": today_bs_display(),
    }