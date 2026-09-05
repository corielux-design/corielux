from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from wallet.models import (
    Commission,
    CoinPayment,
    CoinTransaction,
    Wallet,
)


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

        wallet.save(
            update_fields=[
                "pending_coins",
                "updated_at",
            ]
        )

        created.append(commission)

        referrer = referrer.referred_by

    return created


@transaction.atomic
def reserve_coins_for_order(order, coin_amount):
    """
    Reserve available coins for an order.

    Moves:
        available_coins -> reserved_coins

    Creates a CoinPayment record in RESERVED state.

    Uses a row lock to prevent simultaneous purchases
    from spending the same available coins.
    """

    coin_amount = Decimal(str(coin_amount)).quantize(
        Decimal("0.01")
    )

    if coin_amount <= Decimal("0.00"):
        raise ValueError("Coin amount must be greater than zero.")

    existing_payment = CoinPayment.objects.filter(
        order=order
    ).first()

    if existing_payment:
        if existing_payment.status == "RESERVED":
            if existing_payment.coin_amount == coin_amount:
                return existing_payment

            raise ValueError(
                "A coin payment already exists for this order."
            )

        raise ValueError(
            "A coin payment already exists for this order."
        )

    wallet = (
        Wallet.objects
        .select_for_update()
        .filter(user=order.user)
        .first()
    )

    if wallet is None:
        raise ValueError("Wallet does not exist.")

    if wallet.available_coins < coin_amount:
        raise ValueError("Insufficient available coins.")

    wallet.available_coins -= coin_amount
    wallet.reserved_coins += coin_amount

    wallet.save(
        update_fields=[
            "available_coins",
            "reserved_coins",
            "updated_at",
        ]
    )

    coin_payment = CoinPayment.objects.create(
        order=order,
        wallet=wallet,
        coin_amount=coin_amount,
        status="RESERVED",
    )

    return coin_payment


@transaction.atomic
def consume_reserved_coins(order):
    """
    Consume reserved coins after successful payment.

    Moves:
        reserved_coins -> spent

    Changes CoinPayment:
        RESERVED -> CONSUMED

    Creates:
        CoinTransaction with transaction_type=SPEND

    Safe to call repeatedly. If the payment has already been
    consumed, no additional coins are deducted.
    """

    coin_payment = (
        CoinPayment.objects
        .select_for_update()
        .filter(order=order)
        .first()
    )

    if coin_payment is None:
        return False

    if coin_payment.status == "CONSUMED":
        return False

    if coin_payment.status != "RESERVED":
        raise ValueError(
            "Only reserved coin payments can be consumed."
        )

    wallet = (
        Wallet.objects
        .select_for_update()
        .get(pk=coin_payment.wallet_id)
    )

    if wallet.reserved_coins < coin_payment.coin_amount:
        raise ValueError(
            "Insufficient reserved coin balance."
        )

    wallet.reserved_coins -= coin_payment.coin_amount

    wallet.save(
        update_fields=[
            "reserved_coins",
            "updated_at",
        ]
    )

    CoinTransaction.objects.create(
        wallet=wallet,
        order=order,
        amount=coin_payment.coin_amount,
        transaction_type="SPEND",
        status="COMPLETED",
        description=(
            f"Coins spent for Order #{order.id}"
        ),
    )

    coin_payment.status = "CONSUMED"

    coin_payment.save(
        update_fields=[
            "status",
            "updated_at",
        ]
    )

    return True


@transaction.atomic
def release_reserved_coins(order):
    """
    Release reserved coins when a coin payment is cancelled
    or the associated payment attempt fails.

    Moves:
        reserved_coins -> available_coins

    Changes CoinPayment:
        RESERVED -> RELEASED

    Safe to call repeatedly.
    """

    coin_payment = (
        CoinPayment.objects
        .select_for_update()
        .select_related("wallet")
        .filter(order=order)
        .first()
    )

    if coin_payment is None:
        return False

    if coin_payment.status != "RESERVED":
        return False

    wallet = (
        Wallet.objects
        .select_for_update()
        .get(pk=coin_payment.wallet_id)
    )

    if wallet.reserved_coins < coin_payment.coin_amount:
        raise ValueError(
            "Insufficient reserved coin balance."
        )

    wallet.reserved_coins -= coin_payment.coin_amount
    wallet.available_coins += coin_payment.coin_amount

    wallet.save(
        update_fields=[
            "reserved_coins",
            "available_coins",
            "updated_at",
        ]
    )

    coin_payment.status = "RELEASED"

    coin_payment.save(
        update_fields=[
            "status",
            "updated_at",
        ]
    )

    return True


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