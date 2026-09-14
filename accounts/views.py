from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm
from django.db.models import Sum
from django.shortcuts import redirect, render

from .forms import SignupForm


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


def signup_view(request):
    if request.user.is_authenticated:
        return redirect("accounts:account")

    if request.method == "POST":
        form = SignupForm(request.POST)

        if form.is_valid():
            form.save()
            messages.success(
                request,
                "Sign Up Successful - your account has been created. Please log in.",
            )
            return redirect("accounts:login")
    else:
        form = SignupForm()

    return render(
        request,
        "accounts/signup.html",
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
    from orders.models import Order, RefundRequest
    from wallet.models import CoinTransaction, Commission, Wallet

    user = request.user

    wallet, _ = Wallet.objects.get_or_create(user=user)

    orders = (
        Order.objects.filter(user=user)
        .prefetch_related("items__product")
        .order_by("-created_at")
    )

    recent_order = orders.first()
    order_count = orders.count()

    direct_referrals = user.referrals.all()
    direct_referral_count = direct_referrals.count()

    second_level_referral_count = user.__class__.objects.filter(
        referred_by__in=direct_referrals
    ).count()

    pending_referral_coins = (
        Commission.objects.filter(
            recipient=user,
            status="PENDING",
        )
        .aggregate(total=Sum("coin_amount"))["total"]
        or 0
    )

    transactions = (
        CoinTransaction.objects.filter(wallet=wallet)
        .select_related("order", "commission")
        .order_by("-created_at")
    )

    return_requests = (
        RefundRequest.objects.filter(user=user)
        .select_related("order")
        .prefetch_related("order__items__product")
        .order_by("-requested_at")
    )

    active_returns = return_requests.filter(
        status__in=["PENDING", "APPROVED"]
    )

    return_history = return_requests.filter(
        status__in=["REJECTED", "COMPLETED"]
    )

    # Store Credit does not have a backend model yet.
    # Keep this at zero until the Store Credit system is implemented.
    store_credit = 0

    return render(
        request,
        "7. ACCOUNT PAGE.html",
        {
            "orders": orders,
            "recent_order": recent_order,
            "order_count": order_count,

            "wallet": wallet,
            "available_coins": wallet.available_coins,
            "pending_coins": wallet.pending_coins,
            "store_credit": store_credit,
            "transactions": transactions,

            "direct_referral_count": direct_referral_count,
            "second_level_referral_count": second_level_referral_count,
            "pending_referral_coins": pending_referral_coins,

            "return_requests": return_requests,
            "active_returns": active_returns,
            "return_history": return_history,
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
