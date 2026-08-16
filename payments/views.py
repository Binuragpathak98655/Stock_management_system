from accounts.decorators import role_required
from company.services import validate_transaction_date_for_request
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy

from .forms import ExpenseForm
from .models import Expense


def _scoped(request, qs):
    return qs.filter(company=request.active_company) if request.active_company else qs


@login_required
def expense_list(request):
    q = request.GET.get("q", "").strip()
    expenses = _scoped(request, Expense.objects.select_related("created_by"))
    if q:
        expenses = expenses.filter(title__icontains=q) | expenses.filter(category__icontains=q) | expenses.filter(reference__icontains=q)
    return render(request, "payments/expense_list.html", {"expenses": expenses, "q": q, "active_menu": "expenses"})


@role_required("ADMIN", "MANAGER", "ACCOUNTANT")
def expense_create(request):
    if request.method == "POST":
        form = ExpenseForm(request.POST)
        if form.is_valid():
            expense = form.save(commit=False)
            try:
                validate_transaction_date_for_request(request, expense.expense_date)
            except ValueError as exc:
                messages.error(request, str(exc))
                return render(request, "payments/expense_form.html", {"form": form, "title": "Add Expense", "active_menu": "expenses"})
            expense.created_by = request.user
            if request.active_company:
                expense.company = request.active_company
            expense.save()
            from accounting.integration import post_expense_voucher

            post_expense_voucher(expense, created_by=request.user)
            messages.success(request, "Expense recorded.")
            return redirect("payments:expense_list")
    else:
        form = ExpenseForm()
    return render(request, "payments/expense_form.html", {"form": form, "title": "Add Expense", "active_menu": "expenses"})


@role_required("ADMIN", "MANAGER", "ACCOUNTANT")
def expense_edit(request, pk):
    expense = get_object_or_404(_scoped(request, Expense.objects), pk=pk)
    if request.method == "POST":
        form = ExpenseForm(request.POST, instance=expense)
        if form.is_valid():
            from accounting.integration import cancel_expense_voucher, post_expense_voucher

            cancel_expense_voucher(expense, created_by=request.user)
            form.save()
            post_expense_voucher(expense, created_by=request.user)
            messages.success(request, "Expense updated.")
            return redirect("payments:expense_list")
    else:
        form = ExpenseForm(instance=expense)
    return render(request, "payments/expense_form.html", {"form": form, "title": f"Edit Expense: {expense.title}", "active_menu": "expenses"})


@role_required("ADMIN", "MANAGER", "ACCOUNTANT")
def expense_delete(request, pk):
    expense = get_object_or_404(_scoped(request, Expense.objects), pk=pk)
    if request.method == "POST":
        from accounting.integration import cancel_expense_voucher

        cancel_expense_voucher(expense, created_by=request.user)
        expense.delete()
        messages.success(request, "Expense deleted.")
        return redirect("payments:expense_list")
    return render(request, "confirm_delete.html", {"object": expense, "title": "Delete Expense", "cancel_url": reverse_lazy("payments:expense_list"), "active_menu": "expenses"})