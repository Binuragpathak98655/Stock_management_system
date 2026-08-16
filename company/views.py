from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from accounts.decorators import role_required
from accounts.models import User

from .forms import CompanyForm, FinancialYearForm
from .models import Company, CompanyMembership, FinancialYear
from .services import (
    SESSION_COMPANY_KEY,
    close_active_company,
    has_memberships,
    set_active_company,
    set_active_financial_year,
    user_companies,
    user_has_company_access,
)


@login_required
def company_select(request):
    """Tally-style 'My Companies' screen shown after login.

    Only companies the user is a member of are shown; legacy users without
    any memberships see all active companies. Each card opens the company
    (and its current financial year). Users who can manage companies also
    get the management table link.
    """
    if has_memberships(request.user):
        companies = user_companies(request.user).prefetch_related("financial_years")
    else:
        companies = Company.objects.filter(is_active=True).prefetch_related("financial_years")
    return render(
        request,
        "company/company_select.html",
        {"companies": companies, "active_menu": "", "standalone": True},
    )


@login_required
def company_open(request, pk):
    """Open a company: set it (and its active financial year) as the session
    context and land on the company dashboard."""
    company = get_object_or_404(Company, pk=pk, is_active=True)
    if not (user_has_company_access(request.user, company) or not has_memberships(request.user)):
        messages.error(request, "You are not a member of that company.")
        return redirect("company:select")
    set_active_company(request, company)
    year = (
        FinancialYear.objects.filter(company=company, is_active=True).first()
        or FinancialYear.objects.filter(company=company).order_by("-end_date").first()
    )
    if year:
        set_active_financial_year(request, year)
    messages.success(request, f"Company opened: {company.name}")
    return redirect("dashboard")


@role_required(User.Role.ADMIN)
def company_list(request):
    companies = Company.objects.prefetch_related("financial_years").all()
    return render(request, "company/company_list.html", {"companies": companies, "active_menu": "company"})


@login_required
def company_create(request):
    """Create a company from the 'My Companies' screen (any logged-in user).

    The new company is opened immediately and the wizard continues to the
    financial-year setup step, which lands on the dashboard once a year
    exists. Full company administration stays ADMIN-only (company_list).
    """
    if request.method == "POST":
        form = CompanyForm(request.POST)
        if form.is_valid():
            company = form.save()
            CompanyMembership.objects.get_or_create(
                user=request.user, company=company, defaults={"role": CompanyMembership.Role.OWNER}
            )
            set_active_company(request, company)
            messages.success(request, f"Company '{company.name}' created. Set up its financial year to begin.")
            return redirect(f"{reverse('company:financial_year_create')}?company={company.pk}")
    else:
        form = CompanyForm()
    return render(request, "company/company_form.html", {"form": form, "title": "Add Company", "active_menu": "company"})


@role_required(User.Role.ADMIN)
def company_edit(request, pk):
    company = get_object_or_404(Company, pk=pk)
    if request.method == "POST":
        form = CompanyForm(request.POST, instance=company)
        if form.is_valid():
            form.save()
            messages.success(request, f"Company '{company.name}' updated.")
            return redirect("company:company_list")
    else:
        form = CompanyForm(instance=company)
    return render(
        request,
        "company/company_form.html",
        {"form": form, "company": company, "title": f"Edit Company: {company.name}", "active_menu": "company"},
    )


@role_required(User.Role.ADMIN)
def financial_year_list(request):
    years = FinancialYear.objects.select_related("company").all()
    return render(request, "company/financial_year_list.html", {"years": years, "active_menu": "company"})


@login_required
def financial_year_create(request):
    """Create a financial year. Part of the company-setup wizard: when the
    year belongs to the session's active company it is activated immediately
    and the user lands on that company's dashboard; the plain ADMIN flow
    still redirects to the management list."""
    initial = {}
    company_id = request.GET.get("company")
    if company_id:
        company = Company.objects.filter(pk=company_id, is_active=True).first()
        if company:
            initial["company"] = company
    if request.method == "POST":
        form = FinancialYearForm(request.POST)
        if form.is_valid():
            year = form.save()
            messages.success(request, f"Financial year {year.name} created.")
            if year.company_id and year.company_id == request.session.get(SESSION_COMPANY_KEY):
                set_active_financial_year(request, year)
                messages.success(request, f"Financial year {year.name} is now active for {year.company.name}.")
                return redirect("dashboard")
            return redirect("company:financial_year_list")
    else:
        form = FinancialYearForm(initial=initial)
    return render(
        request,
        "company/financial_year_form.html",
        {"form": form, "title": "Add Financial Year", "active_menu": "company", "wizard": bool(initial)},
    )


@role_required(User.Role.ADMIN)
def financial_year_edit(request, pk):
    year = get_object_or_404(FinancialYear, pk=pk)
    if request.method == "POST":
        form = FinancialYearForm(request.POST, instance=year)
        if form.is_valid():
            form.save()
            messages.success(request, f"Financial year {year.name} updated.")
            return redirect("company:financial_year_list")
    else:
        form = FinancialYearForm(instance=year)
    return render(
        request,
        "company/financial_year_form.html",
        {"form": form, "year": year, "title": f"Edit Financial Year: {year.name}", "active_menu": "company"},
    )


@role_required(User.Role.ADMIN)
def financial_year_close(request, pk):
    year = get_object_or_404(FinancialYear, pk=pk)
    if request.method == "POST":
        if year.is_closed:
            messages.warning(request, f"Financial year {year.name} is already closed.")
        else:
            from django.utils import timezone

            year.is_closed = True
            year.closed_at = timezone.now()
            year.save(update_fields=["is_closed", "closed_at", "updated_at"])
            messages.success(request, f"Financial year {year.name} closed. Transactions are now blocked.")
        return redirect("company:financial_year_list")
    return render(
        request,
        "company/financial_year_close.html",
        {"year": year, "active_menu": "company"},
    )


@login_required
def switch_company(request):
    company_id = request.POST.get("company_id")
    company = Company.objects.filter(pk=company_id, is_active=True).first()
    if company and (user_has_company_access(request.user, company) or not has_memberships(request.user)):
        set_active_company(request, company)
        messages.success(request, f"Active company set to {company.name}.")
    else:
        messages.error(request, "Company not found, inactive, or you are not a member.")
    return redirect(request.POST.get("next") or "dashboard")


@login_required
def close_company(request):
    """Tally-style Close Company: leave the current company (session context
    cleared) but stay logged in, landing on the 'My Companies' screen."""
    if request.method == "POST":
        close_active_company(request)
        messages.success(request, "Company closed.")
    return redirect("company:select")


@role_required(User.Role.ADMIN)
def company_members(request, pk):
    """Members of a company. Only global ADMINS can manage this page."""
    company = get_object_or_404(Company, pk=pk)
    members = company.memberships.select_related("user").order_by("role", "user__username")
    return render(
        request,
        "company/company_members.html",
        {"company": company, "members": members, "active_menu": "company"},
    )


@login_required
def switch_financial_year(request):
    year_id = request.POST.get("financial_year_id")
    year = FinancialYear.objects.filter(pk=year_id).first()
    if year and year.company.is_active:
        set_active_financial_year(request, year)
        messages.success(request, f"Active financial year set to {year.name}.")
    else:
        messages.error(request, "Financial year not found.")
    return redirect(request.POST.get("next") or "dashboard")