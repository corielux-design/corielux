from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from wallet.models import Commission, CoinTransaction, Wallet


COMMISSION_RATES = {
    1: Decimal("20.00"),
    2: Decimal("10.00"),
}


@transaction.atomic
def create_referral_commissions(order):
    buyer = order.user
    referrer = buyer.referred_by

    if not referrer:
        return []

    # Prevent duplicate commissions for the same order.
    if Commission.objects.filter(order=order).exists():
        return list(
            Commission.objects.filter(order=order).order_by("level")
        )

    created = []

    for level in (1, 2):
        if not referrer:
            break

        percentage = COMMISSION_RATES[level]

        coin_amount = (
            order.total * percentage / Decimal("100")
        ).quantize(Decimal("0.01"))

        commission = Commission.objects.create(
            order=order,
            recipient=referrer,
            buyer=buyer,
            level=level,
            percentage=percentage,
            order_amount=order.total,
            coin_amount=coin_amount,
            status="PENDING",
            available_at=None,
        )

        wallet, _ = Wallet.objects.get_or_create(user=referrer)
        wallet.pending_coins += coin_amount
        wallet.save(update_fields=["pending_coins"])

        created.append(commission)

        referrer = referrer.referred_by

    return created


@transaction.atomic
def release_available_commissions():
    """
    Release all pending commissions whose holding period has expired.

    Moves coins:
        pending_coins -> available_coins

    Also creates a RELEASE transaction for each commission.

    Safe to run repeatedly because only PENDING commissions
    whose available_at has passed are processed.
    """

    now = timezone.now()

    commissions = (
        Commission.objects
        .select_related("recipient")
        .select_for_update()
        .filter(
            status="PENDING",
            available_at__isnull=False,
            available_at__lte=now,
        )
        .order_by("id")
    )

    released = []

    for commission in commissions:
        wallet = commission.recipient.wallet

        wallet.pending_coins -= commission.coin_amount
        wallet.available_coins += commission.coin_amount

        wallet.save(
            update_fields=[
                "pending_coins",
                "available_coins",
            ]
        )

        CoinTransaction.objects.create(
            wallet=wallet,
            commission=commission,
            amount=commission.coin_amount,
            transaction_type="RELEASE",
            status="COMPLETED",
            description=(
                f"Commission released for Order #{commission.order_id} "
                f"(Level {commission.level})"
            ),
        )

        commission.status = "AVAILABLE"

        commission.save(
            update_fields=[
                "status",
                "updated_at",
            ]
        )

        released.append(commission)

    return released

