from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from wallet.models import Commission
from wallet.services import create_referral_commissions


COMMISSION_HOLDING_DAYS = 7


def get_refund_deadline(order):
    if order.delivered_at is None:
        return None
    return order.delivered_at + timedelta(days=COMMISSION_HOLDING_DAYS)


def is_refund_window_open(order):
    deadline = get_refund_deadline(order)
    if deadline is None:
        return False
    return timezone.now() < deadline


@transaction.atomic
def mark_order_paid(order):
    """
    Mark an order as paid and create referral commissions.

    Commissions are created only once.
    """

    if order.status == "PAID":
        return False

    if order.status != "PENDING":
        raise ValueError(
            "Only pending orders can be marked as paid."
        )

    order.status = "PAID"
    order.save(
        update_fields=[
            "status",
            "updated_at",
        ]
    )

    create_referral_commissions(order)

    return True


@transaction.atomic
def mark_order_delivered(order):
    if order.status == "DELIVERED":
        return False

    if order.status not in {
        "PAID",
        "PROCESSING",
        "SHIPPED",
    }:
        raise ValueError(
            "Order must be paid, processing, or shipped before delivery."
        )

    delivered_at = timezone.now()

    order.status = "DELIVERED"
    order.delivered_at = delivered_at

    order.save(
        update_fields=[
            "status",
            "delivered_at",
            "updated_at",
        ]
    )

    commissions = Commission.objects.filter(
        order=order,
        status="PENDING",
        available_at__isnull=True,
    )

    for commission in commissions:
        commission.available_at = (
            delivered_at + timedelta(days=COMMISSION_HOLDING_DAYS)
        )

        commission.save(
            update_fields=["available_at"]
        )

    return True