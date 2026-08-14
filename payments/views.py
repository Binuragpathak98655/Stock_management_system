from accounts.decorators import role_required
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy

from .forms import ExpenseForm
from .models import Expense


@login_required
def expense_list(request):
    q = request.GET.get("q", "").strip()
    expenses = Expense.objects.select_related("created_by")
    if q:
        expenses = expenses.filter(title__icontains=q) | expenses.filter(category__icontains=q) | expenses.filter(reference__icontains=q)
    return render(request, "payments/expense_list.html", {"expenses": expenses, "q": q, "active_menu": "expenses"})


@role_required("ADMIN", "MANAGER", "ACCOUNTANT")
def expense_create(request):
    if request.method == "POST":
        form = ExpenseForm(request.POST)
        if form.is_valid():
            expense = form.save(commit=False)
            expense.created_by = request.user
            expense.save()
            messages.success(request, "Expense recorded.")
            return redirect("payments:expense_list")
    else:
        form = ExpenseForm()
    return render(request, "payments/expense_form.html", {"form": form, "title": "Add Expense", "active_menu": "expenses"})


@role_required("ADMIN", "MANAGER", "ACCOUNTANT")
def expense_edit(request, pk):
    expense = get_object_or_404(Expense, pk=pk)
    if request.method == "POST":
        form = ExpenseForm(request.POST, instance=expense)
        if form.is_valid():
            form.save()
            messages.success(request, "Expense updated.")
            return redirect("payments:expense_list")
    else:
        form = ExpenseForm(instance=expense)
    return render(request, "payments/expense_form.html", {"form": form, "title": f"Edit Expense: {expense.title}", "active_menu": "expenses"})


@role_required("ADMIN", "MANAGER", "ACCOUNTANT")
def expense_delete(request, pk):
    expense = get_object_or_404(Expense, pk=pk)
    if request.method == "POST":
        expense.delete()
        messages.success(request, "Expense deleted.")
        return redirect("payments:expense_list")
    return render(request, "confirm_delete.html", {"object": expense, "title": "Delete Expense", "cancel_url": reverse_lazy("payments:expense_list"), "active_menu": "expenses"})