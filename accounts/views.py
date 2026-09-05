from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm
from django.shortcuts import redirect, render


def login_view(request):
    if request.user.is_authenticated:
        return redirect("orders:store")

    if request.method == "POST":
        form = AuthenticationForm(request, data=request.POST)

        if form.is_valid():
            login(request, form.get_user())
            return redirect("orders:store")
    else:
        form = AuthenticationForm()

    return render(
        request,
        "accounts/login.html",
        {"form": form},
    )


def logout_view(request):
    logout(request)
    return redirect("orders:store")


def policy_view(request):
    return render(
        request,
        "accounts/policy.html",
    )


@login_required
def account_view(request):
    from orders.models import Order

    orders = Order.objects.filter(
        user=request.user
    ).prefetch_related(
        "items__product"
    ).order_by("-created_at")

    return render(
        request,
        "7. ACCOUNT PAGE.html",
        {
            "orders": orders,
        },
    )


@login_required
def update_profile(request):
    if request.method == "POST":
        request.user.first_name = request.POST.get("first_name", "").strip()
        request.user.last_name = request.POST.get("last_name", "").strip()
        request.user.phone = request.POST.get("phone", "").strip()
        request.user.country = request.POST.get("country", "").strip()
        request.user.save()

        return redirect("/accounts/account/#profile")

    return redirect("/accounts/account/#profile")