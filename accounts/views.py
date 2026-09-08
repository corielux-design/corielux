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


@login_required
def referral_view(request):
    from django.db.models import Q
    from orders.models import Order
    from wallet.models import Commission, Wallet

    user = request.user

    wallet, _ = Wallet.objects.get_or_create(
        user=user
    )

    direct_members = user.referrals.all()

    second_level_members = (
        user.__class__.objects.filter(
            referred_by__in=direct_members
        )
    )

    network_members = (
        user.__class__.objects.filter(
            Q(referred_by__in=direct_members)
            | Q(referred_by__in=second_level_members)
        )
        .distinct()
    )

    direct_count = direct_members.count()
    second_level_count = second_level_members.count()

    active_members = (
        user.__class__.objects.filter(
            id__in=network_members.values("id"),
            orders__status__in=[
                "PAID",
                "PROCESSING",
                "SHIPPED",
                "DELIVERED",
            ],
        )
        .distinct()
        .count()
    )

    commissions = (
        Commission.objects.filter(
            recipient=user
        )
        .select_related(
            "buyer",
            "order",
        )
        .order_by("-created_at")
    )

    total_earned = (
        wallet.available_coins
        + wallet.pending_coins
    )

    return render(
        request,
        "6. REFERRAL PAGE.html",
        {
            "wallet": wallet,
            "total_earned": total_earned,
            "direct_count": direct_count,
            "second_level_count": second_level_count,
            "active_members": active_members,
            "commissions": commissions[:20],
            "referral_code": user.referral_code,
        },
    )
