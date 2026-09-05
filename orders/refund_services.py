from django.db import transaction
from django.utils import timezone

from wallet.models import (
    CoinPayment,
    CoinTransaction,
    Commission,
)

from .models import Order, RefundRequest
from .services import restore_order_stock


@transaction.atomic
def request_refund(order, user, reason=""):
    if order.user_id != user.id:
        raise ValueError(
            "You cannot request a refund for this order."
        )

    if order.delivered_at is None:
        raise ValueError(
            "A refund can only be requested after the order is delivered."
        )

    deadline = order.delivered_at + timezone.timedelta(days=7)

    if timezone.now() >= deadline:
        raise ValueError(
            "The 7-day refund window has expired."
        )

    if order.status != "DELIVERED":
        raise ValueError(
            "Only delivered orders can be refunded."
        )

    if hasattr(order, "refund_request"):
        raise ValueError(
            "A refund request already exists for this order."
        )

    return RefundRequest.objects.create(
        order=order,
        user=user,
        reason=reason,
        status="PENDING",
    )


@transaction.atomic
def approve_refund(refund_request):
    refund_request = (
        RefundRequest.objects
        .select_for_update()
        .select_related("order", "user")
        .get(pk=refund_request.pk)
    )

    if refund_request.status != "PENDING":
        raise ValueError(
            "Only pending refund requests can be approved."
        )

    order = (
        Order.objects
        .select_for_update()
        .get(pk=refund_request.order_id)
    )

    if order.status != "DELIVERED":
        raise ValueError(
            "Only delivered orders can be refunded."
        )

    commissions = (
        Commission.objects
        .select_for_update()
        .filter(order=order)
        .select_related("recipient__wallet")
        .order_by("id")
    )

    for commission in commissions:
        if commission.status == "CANCELLED":
            continue

        wallet = commission.recipient.wallet

        if commission.status == "PENDING":
            if wallet.pending_coins < commission.coin_amount:
                raise ValueError(
                    f"Insufficient pending commission balance for "
                    f"{commission.recipient.email}."
                )

            wallet.pending_coins -= commission.coin_amount

        elif commission.status == "AVAILABLE":
            if wallet.available_coins < commission.coin_amount:
                raise ValueError(
                    f"Insufficient available commission balance for "
                    f"{commission.recipient.email}."
                )

            wallet.available_coins -= commission.coin_amount

        else:
            continue

        wallet.save(
            update_fields=[
                "pending_coins",
                "available_coins",
                "updated_at",
            ]
        )

        CoinTransaction.objects.create(
            wallet=wallet,
            commission=commission,
            amount=commission.coin_amount,
            transaction_type="CANCEL",
            status="COMPLETED",
            description=(
                f"Commission cancelled due to refund for Order #{order.id} "
                f"(Level {commission.level})"
            ),
        )

        commission.status = "CANCELLED"

        commission.save(
            update_fields=[
                "status",
                "updated_at",
            ]
        )

    coin_payment = (
        CoinPayment.objects
        .select_for_update()
        .filter(order=order)
        .first()
    )

    if coin_payment is not None:
        if coin_payment.status == "CONSUMED":
            wallet = (
                coin_payment.wallet.__class__
                .objects
                .select_for_update()
                .get(pk=coin_payment.wallet_id)
            )

            wallet.available_coins += coin_payment.coin_amount

            wallet.save(
                update_fields=[
                    "available_coins",
                    "updated_at",
                ]
            )

            CoinTransaction.objects.create(
                wallet=wallet,
                order=order,
                amount=coin_payment.coin_amount,
                transaction_type="REFUND",
                status="COMPLETED",
                description=(
                    f"Coins refunded for Order #{order.id}"
                ),
            )

            coin_payment.status = "REFUNDED"

            coin_payment.save(
                update_fields=[
                    "status",
                    "updated_at",
                ]
            )

        elif coin_payment.status == "REFUNDED":
            pass

        else:
            raise ValueError(
                "Coin payment is not in a refundable state."
            )

    restore_order_stock(order)

    order.status = "REFUNDED"
    order.updated_at = timezone.now()

    order.save(
        update_fields=[
            "status",
            "updated_at",
        ]
    )

    order.refresh_from_db()

    if order.status != "REFUNDED":
        raise ValueError(
            f"Failed to persist refund status for Order #{order.id}."
        )

    refund_request.status = "APPROVED"
    refund_request.reviewed_at = timezone.now()

    refund_request.save(
        update_fields=[
            "status",
            "reviewed_at",
        ]
    )

    return refund_request


@transaction.atomic
def reject_refund(refund_request):
    refund_request = (
        RefundRequest.objects
        .select_for_update()
        .get(pk=refund_request.pk)
    )

    if refund_request.status != "PENDING":
        raise ValueError(
            "Only pending refund requests can be rejected."
        )

    refund_request.status = "REJECTED"
    refund_request.reviewed_at = timezone.now()

    refund_request.save(
        update_fields=[
            "status",
            "reviewed_at",
        ]
    )

    return refund_request