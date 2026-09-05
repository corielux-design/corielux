from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from wallet.models import Commission
from wallet.services import (
    consume_reserved_coins,
    create_referral_commissions,
    release_reserved_coins,
)

from .models import Order, OrderItem


COMMISSION_HOLDING_DAYS = 7


def get_refund_deadline(order):
    if order.delivered_at is None:
        return None

    return order.delivered_at + timedelta(
        days=COMMISSION_HOLDING_DAYS
    )


def is_refund_window_open(order):
    deadline = get_refund_deadline(order)

    if deadline is None:
        return False

    return timezone.now() < deadline


@transaction.atomic
def restore_order_stock(order):
    """
    Restore inventory for all items belonging to an order.

    This function must only be called when an order is transitioning
    into a state where its previously reserved inventory should become
    available again.

    Product rows are locked while stock is restored.
    """

    items = (
        OrderItem.objects
        .select_for_update()
        .filter(order=order)
        .order_by("id")
    )

    restored = []

    for item in items:
        product = (
            item.product.__class__
            .objects
            .select_for_update()
            .get(pk=item.product_id)
        )

        product.stock += item.quantity

        product.save(
            update_fields=[
                "stock",
            ]
        )

        restored.append(
            {
                "product_id": product.id,
                "quantity": item.quantity,
            }
        )

    return restored


@transaction.atomic
def mark_order_paid(order):
    """
    Mark an order as paid.

    The order row is locked before checking or changing its status.
    This prevents simultaneous payment-success requests, such as
    a browser return and a PayPal webhook, from both processing
    the same order.

    If the order uses coins, the reserved coin payment must
    be consumed successfully before the order is marked PAID.

    Referral commissions are created only after the payment
    succeeds.

    Safe to call repeatedly:
        PAID -> False
    """

    locked_order = (
        Order.objects
        .select_for_update()
        .get(pk=order.pk)
    )

    if locked_order.status == "PAID":
        return False

    if locked_order.status != "PENDING":
        raise ValueError(
            "Only pending orders can be marked as paid."
        )

    if locked_order.coins_used > 0:
        consumed = consume_reserved_coins(locked_order)

        if not consumed:
            coin_payment = getattr(
                locked_order,
                "coin_payment",
                None,
            )

            if coin_payment is None:
                raise ValueError(
                    "Coin payment is missing."
                )

            if coin_payment.status != "CONSUMED":
                raise ValueError(
                    "Coin payment could not be consumed."
                )

    locked_order.status = "PAID"

    locked_order.save(
        update_fields=[
            "status",
            "updated_at",
        ]
    )

    create_referral_commissions(locked_order)

    # Keep the caller's model instance synchronized with the
    # database after changing the locked instance.
    order.status = locked_order.status
    order.updated_at = locked_order.updated_at

    return True


@transaction.atomic
def mark_order_payment_failed(order):
    """
    Mark a pending order as cancelled because its external
    payment attempt failed or was cancelled.

    If coins were reserved for the order, release them back
    to the customer's available wallet balance.

    Inventory is also restored.

    Safe behavior:
        PENDING -> CANCELLED
        CANCELLED -> error
        PAID -> error
    """

    locked_order = (
        Order.objects
        .select_for_update()
        .get(pk=order.pk)
    )

    if locked_order.status == "PAID":
        raise ValueError(
            "Paid orders cannot have their payment failed."
        )

    if locked_order.status != "PENDING":
        raise ValueError(
            "Only pending orders can have their payment marked as failed."
        )

    if locked_order.coins_used > 0:
        release_reserved_coins(locked_order)

    restore_order_stock(locked_order)

    locked_order.status = "CANCELLED"

    locked_order.save(
        update_fields=[
            "status",
            "updated_at",
        ]
    )

    order.status = locked_order.status
    order.updated_at = locked_order.updated_at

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
            delivered_at
            + timedelta(days=COMMISSION_HOLDING_DAYS)
        )

        commission.save(
            update_fields=["available_at"]
        )

    return True