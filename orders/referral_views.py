from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import redirect, render

from accounts.models import User
from wallet.models import Commission, Wallet


@login_required
def referral_view(request):
    user = request.user

    wallet, _ = Wallet.objects.get_or_create(user=user)

    direct_members = User.objects.filter(
        referred_by=user
    ).order_by("-date_joined")

    second_level_members = User.objects.filter(
        referred_by__in=direct_members
    ).order_by("-date_joined")

    network_user_ids = list(
        direct_members.values_list("id", flat=True)
    ) + list(
        second_level_members.values_list("id", flat=True)
    )

    active_members = User.objects.filter(
        id__in=network_user_ids,
        is_active=True,
    ).count()

    commissions = (
        Commission.objects
        .filter(recipient=user)
        .select_related("buyer", "order")
        .order_by("-created_at")[:10]
    )

    total_earned = (
        wallet.available_coins +
        wallet.pending_coins
    )

    context = {
        "wallet": wallet,
        "total_earned": total_earned,
        "direct_members_count": direct_members.count(),
        "second_level_count": second_level_members.count(),
        "active_members_count": active_members,
        "commissions": commissions,
        "referral_url": request.build_absolute_uri(
            f"/r/{user.referral_code}/"
        ),
    }

    return render(
        request,
        "6. REFERRAL PAGE.html",
        context,
    )


def referral_redirect(request, referral_code):
    try:
        referrer = User.objects.get(
            referral_code=referral_code
        )
    except User.DoesNotExist:
        return redirect("orders:store")

    if request.user.is_authenticated:
        if request.user != referrer and request.user.referred_by is None:
            request.user.referred_by = referrer
            request.user.save(update_fields=["referred_by"])

        return redirect("orders:store")

    request.session["referral_code"] = referral_code

    return redirect("orders:store")
