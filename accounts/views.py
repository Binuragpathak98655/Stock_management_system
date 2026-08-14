from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.contrib import messages
from django.shortcuts import redirect, render
from django.urls import reverse_lazy

from .decorators import role_required
from .forms import CreateUserForm, LoginForm, UserForm
from .models import User


class UserLoginView(LoginView):
    template_name = "accounts/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True


@login_required
def user_logout(request):
    logout(request)
    return redirect("accounts:login")


@login_required
def profile(request):
    return render(request, "accounts/profile.html", {"active_menu": "profile"})


@role_required(User.Role.ADMIN)
def user_list(request):
    users = User.objects.select_related().order_by("-is_active", "username")
    return render(request, "accounts/user_list.html", {"users": users, "active_menu": "users"})


@role_required(User.Role.ADMIN)
def user_create(request):
    if request.method == "POST":
        form = CreateUserForm(request.POST)
        if form.is_valid():
            user = form.save()
            messages.success(request, f"User '{user.username}' created.")
            return redirect("accounts:user_list")
    else:
        form = CreateUserForm()
    return render(request, "accounts/user_form.html", {"form": form, "title": "Create User", "active_menu": "users"})


@role_required(User.Role.ADMIN)
def user_edit(request, pk):
    user = User.objects.get(pk=pk)
    if request.method == "POST":
        form = UserForm(request.POST, instance=user)
        if form.is_valid():
            form.save()
            messages.success(request, "User updated.")
            return redirect("accounts:user_list")
    else:
        form = UserForm(instance=user)
    return render(request, "accounts/user_form.html", {"form": form, "user": user, "title": f"Edit User: {user.username}", "active_menu": "users"})


@role_required(User.Role.ADMIN)
def user_delete(request, pk):
    user = User.objects.get(pk=pk)
    if request.method == "POST":
        if user == request.user:
            messages.error(request, "You cannot delete your own account.")
        else:
            user.delete()
            messages.success(request, "User deleted.")
        return redirect("accounts:user_list")
    return render(request, "accounts/confirm_delete.html", {"object": user, "title": "Delete User", "cancel_url": reverse_lazy("accounts:user_list"), "active_menu": "users"})