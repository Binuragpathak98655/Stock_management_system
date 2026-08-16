from decimal import Decimal

from accounts.decorators import role_required
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy

from sales.models import Sale, SaleReturn

from .forms import CustomerForm, CustomerPaymentForm
from .models import Customer


def _scoped(request, qs):
    return qs.filter(company=request.active_company) if request.active_company else qs


@login_required
def customer_list(request):
    q = request.GET.get("q", "").strip()
    status = request.GET.get("status", "").strip()
    customers = _scoped(request, Customer.objects.prefetch_related("sales", "payments"))
    if q:
        customers = (
            customers.filter(name__icontains=q)
            | customers.filter(customer_code__icontains=q)
            | customers.filter(company__icontains=q)
            | customers.filter(phone__icontains=q)
            | customers.filter(mobile__icontains=q)
        )
    if status == "active":
        customers = customers.filter(is_active=True)
    elif status == "inactive":
        customers = customers.filter(is_active=False)
    return render(request, "customers/customer_list.html", {"customers": customers, "q": q, "status": status, "active_menu": "customers"})


@role_required("ADMIN", "MANAGER", "STAFF")
def customer_create(request):
    if request.method == "POST":
        form = CustomerForm(request.POST)
        if form.is_valid():
            if request.active_company:
                form.instance.company = request.active_company
            form.save()
            messages.success(request, "Customer created.")
            return redirect("customers:customer_list")
    else:
        form = CustomerForm()
    return render(request, "customers/customer_form.html", {"form": form, "title": "Add Customer", "active_menu": "customers"})


@role_required("ADMIN", "MANAGER", "STAFF")
def customer_edit(request, pk):
    customer = get_object_or_404(_scoped(request, Customer.objects), pk=pk)
    if request.method == "POST":
        form = CustomerForm(request.POST, instance=customer)
        if form.is_valid():
            form.save()
            messages.success(request, "Customer updated.")
            return redirect("customers:customer_detail", pk=customer.pk)
    else:
        form = CustomerForm(instance=customer)
    return render(request, "customers/customer_form.html", {"form": form, "customer": customer, "title": f"Edit: {customer.name}", "active_menu": "customers"})


@login_required
def customer_detail(request, pk):
    customer = get_object_or_404(_scoped(request, Customer.objects), pk=pk)
    sales = customer.sales.all().order_by("-sale_date")
    payments = customer.payments.all()
    returns = SaleReturn.objects.filter(customer=customer).order_by("-return_date")
    return render(
        request,
        "customers/customer_detail.html",
        {"customer": customer, "sales": sales, "payments": payments, "returns": returns, "active_menu": "customers"},
    )


@role_required("ADMIN", "MANAGER")
def customer_delete(request, pk):
    customer = get_object_or_404(_scoped(request, Customer.objects), pk=pk)
    if request.method == "POST":
        customer.is_active = False
        customer.save(update_fields=["is_active", "updated_at"])
        messages.success(request, f"Customer {customer.name} deactivated (soft delete).")
        return redirect("customers:customer_list")
    return render(request, "confirm_delete.html", {"object": customer, "title": f"Deactivate Customer {customer.name}", "cancel_url": reverse_lazy("customers:customer_detail", args=[customer.pk]), "active_menu": "customers"})


@role_required("ADMIN", "MANAGER")
def customer_activate(request, pk):
    customer = get_object_or_404(_scoped(request, Customer.objects), pk=pk)
    if request.method == "POST":
        customer.is_active = True
        customer.save(update_fields=["is_active", "updated_at"])
        messages.success(request, f"Customer {customer.name} reactivated.")
        return redirect("customers:customer_detail", pk=customer.pk)
    return render(request, "confirm_delete.html", {"object": customer, "title": f"Reactivate Customer {customer.name}", "cancel_url": reverse_lazy("customers:customer_detail", args=[customer.pk]), "active_menu": "customers"})


@login_required
def customer_ledger(request, pk):
    customer = get_object_or_404(_scoped(request, Customer.objects), pk=pk)
    rows = []

    sales = customer.sales.filter(status__in=[Sale.Status.POSTED, Sale.Status.RETURNED]).order_by("sale_date", "id")
    for s in sales:
        rows.append({"date": s.sale_date, "ref": s.invoice_no, "description": f"Sale ({s.get_sale_type_display()})", "debit": s.grand_total, "credit": Decimal("0"), "order": (s.sale_date, s.pk, 1)})

    returns = SaleReturn.objects.filter(customer=customer).order_by("return_date", "id")
    for r in returns:
        rows.append({"date": r.return_date, "ref": r.return_number, "description": "Sale return", "debit": Decimal("0"), "credit": r.grand_total, "order": (r.return_date, r.pk, 2)})

    payments = customer.payments.all().order_by("payment_date", "id")
    for p in payments:
        rows.append({"date": p.payment_date, "ref": f"PAY-{p.pk:04d}", "description": f"Payment ({p.get_payment_method_display()})", "debit": Decimal("0"), "credit": p.amount, "order": (p.payment_date, p.pk, 3)})

    rows.sort(key=lambda r: r["order"])
    running = customer.opening_balance
    for row in rows:
        running += row["debit"] - row["credit"]
        row["balance"] = running

    return render(request, "customers/customer_ledger.html", {"customer": customer, "rows": rows, "active_menu": "customers"})


@role_required("ADMIN", "MANAGER", "ACCOUNTANT")
def customer_payment_create(request, pk):
    customer = get_object_or_404(_scoped(request, Customer.objects), pk=pk)
    if request.method == "POST":
        form = CustomerPaymentForm(request.POST)
        if form.is_valid():
            payment = form.save(commit=False)
            payment.customer = customer
            payment.created_by = request.user
            payment.save()
            messages.success(request, "Payment received.")
            return redirect("customers:customer_detail", pk=customer.pk)
    else:
        form = CustomerPaymentForm()
    return render(request, "customers/payment_form.html", {"form": form, "customer": customer, "title": f"Receive payment: {customer.name}", "current_balance": customer.receivables, "active_menu": "customers"})