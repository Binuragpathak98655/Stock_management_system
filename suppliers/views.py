from accounts.decorators import role_required
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy

from .forms import SupplierForm, SupplierPaymentForm
from .models import Supplier


@login_required
def supplier_list(request):
    q = request.GET.get("q", "").strip()
    suppliers = Supplier.objects.prefetch_related("purchases", "payments")
    if q:
        suppliers = suppliers.filter(name__icontains=q) | suppliers.filter(company__icontains=q) | suppliers.filter(phone__icontains=q)
    return render(request, "suppliers/supplier_list.html", {"suppliers": suppliers, "q": q, "active_menu": "suppliers"})


@role_required("ADMIN", "MANAGER", "ACCOUNTANT")
def supplier_create(request):
    if request.method == "POST":
        form = SupplierForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Supplier created.")
            return redirect("suppliers:supplier_list")
    else:
        form = SupplierForm()
    return render(request, "suppliers/supplier_form.html", {"form": form, "title": "Add Supplier", "active_menu": "suppliers"})


@role_required("ADMIN", "MANAGER", "ACCOUNTANT")
def supplier_edit(request, pk):
    supplier = get_object_or_404(Supplier, pk=pk)
    if request.method == "POST":
        form = SupplierForm(request.POST, instance=supplier)
        if form.is_valid():
            form.save()
            messages.success(request, "Supplier updated.")
            return redirect("suppliers:supplier_list")
    else:
        form = SupplierForm(instance=supplier)
    return render(request, "suppliers/supplier_form.html", {"form": form, "supplier": supplier, "title": f"Edit: {supplier.name}", "active_menu": "suppliers"})


@login_required
def supplier_detail(request, pk):
    supplier = get_object_or_404(Supplier, pk=pk)
    purchases = supplier.purchases.all().order_by("-purchase_date")
    payments = supplier.payments.all()
    return render(request, "suppliers/supplier_detail.html", {"supplier": supplier, "purchases": purchases, "payments": payments, "active_menu": "suppliers"})


@role_required("ADMIN", "MANAGER")
def supplier_delete(request, pk):
    supplier = get_object_or_404(Supplier, pk=pk)
    if request.method == "POST":
        supplier.delete()
        messages.success(request, "Supplier deleted.")
        return redirect("suppliers:supplier_list")
    return render(request, "confirm_delete.html", {"object": supplier, "title": "Delete Supplier", "cancel_url": reverse_lazy("suppliers:supplier_list"), "active_menu": "suppliers"})


@role_required("ADMIN", "MANAGER", "ACCOUNTANT")
def supplier_payment_create(request, pk):
    supplier = get_object_or_404(Supplier, pk=pk)
    if request.method == "POST":
        form = SupplierPaymentForm(request.POST)
        if form.is_valid():
            payment = form.save(commit=False)
            payment.supplier = supplier
            payment.created_by = request.user
            payment.save()
            messages.success(request, "Payment recorded.")
            return redirect("suppliers:supplier_detail", pk=supplier.pk)
    else:
        form = SupplierPaymentForm()
    return render(request, "suppliers/payment_form.html", {"form": form, "supplier": supplier, "title": f"Payment to: {supplier.name}", "current_balance": supplier.outstanding_balance, "active_menu": "suppliers"})