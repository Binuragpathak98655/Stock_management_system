from accounts.decorators import role_required
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy

from .forms import CustomerForm, CustomerPaymentForm
from .models import Customer


@login_required
def customer_list(request):
    q = request.GET.get("q", "").strip()
    customers = Customer.objects.prefetch_related("sales", "payments")
    if q:
        customers = customers.filter(name__icontains=q) | customers.filter(company__icontains=q) | customers.filter(phone__icontains=q)
    return render(request, "customers/customer_list.html", {"customers": customers, "q": q, "active_menu": "customers"})


@role_required("ADMIN", "MANAGER", "STAFF")
def customer_create(request):
    if request.method == "POST":
        form = CustomerForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Customer created.")
            return redirect("customers:customer_list")
    else:
        form = CustomerForm()
    return render(request, "customers/customer_form.html", {"form": form, "title": "Add Customer", "active_menu": "customers"})


@role_required("ADMIN", "MANAGER", "STAFF")
def customer_edit(request, pk):
    customer = get_object_or_404(Customer, pk=pk)
    if request.method == "POST":
        form = CustomerForm(request.POST, instance=customer)
        if form.is_valid():
            form.save()
            messages.success(request, "Customer updated.")
            return redirect("customers:customer_list")
    else:
        form = CustomerForm(instance=customer)
    return render(request, "customers/customer_form.html", {"form": form, "customer": customer, "title": f"Edit: {customer.name}", "active_menu": "customers"})


@login_required
def customer_detail(request, pk):
    customer = get_object_or_404(Customer, pk=pk)
    sales = customer.sales.all().order_by("-sale_date")
    payments = customer.payments.all()
    return render(request, "customers/customer_detail.html", {"customer": customer, "sales": sales, "payments": payments, "active_menu": "customers"})


@role_required("ADMIN", "MANAGER")
def customer_delete(request, pk):
    customer = get_object_or_404(Customer, pk=pk)
    if request.method == "POST":
        customer.delete()
        messages.success(request, "Customer deleted.")
        return redirect("customers:customer_list")
    return render(request, "confirm_delete.html", {"object": customer, "title": "Delete Customer", "cancel_url": reverse_lazy("customers:customer_list"), "active_menu": "customers"})


@role_required("ADMIN", "MANAGER", "ACCOUNTANT")
def customer_payment_create(request, pk):
    customer = get_object_or_404(Customer, pk=pk)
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