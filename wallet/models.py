from django.conf import settings
from django.db import models


class Wallet(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="wallet"
    )

    available_coins = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0
    )

    pending_coins = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0
    )

    reserved_coins = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    def __str__(self):
        return f"{self.user.email} Wallet"


class CoinTransaction(models.Model):
    TRANSACTION_TYPES = [
        ("COMMISSION", "Commission"),
        ("RELEASE", "Commission Released"),
        ("CANCEL", "Commission Cancelled"),
        ("SPEND", "Coins Spent"),
        ("REFUND", "Coins Refunded"),
        ("CONVERSION", "Coin Conversion"),
        ("ADJUSTMENT", "Admin Adjustment"),
    ]

    STATUS_CHOICES = [
        ("PENDING", "Pending"),
        ("COMPLETED", "Completed"),
        ("CANCELLED", "Cancelled"),
    ]

    wallet = models.ForeignKey(
        Wallet,
        on_delete=models.CASCADE,
        related_name="transactions"
    )

    order = models.ForeignKey(
        "orders.Order",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="coin_transactions",
    )

    commission = models.ForeignKey(
        "Commission",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="transactions",
    )

    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2
    )

    transaction_type = models.CharField(
        max_length=20,
        choices=TRANSACTION_TYPES
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="PENDING"
    )

    description = models.CharField(
        max_length=255,
        blank=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["commission"],
                condition=models.Q(
                    commission__isnull=False,
                    transaction_type="RELEASE",
                ),
                name="unique_release_transaction_per_commission",
            ),
            models.UniqueConstraint(
                fields=["order"],
                condition=models.Q(
                    order__isnull=False,
                    transaction_type="SPEND",
                ),
                name="unique_spend_transaction_per_order",
            ),
        ]

    def __str__(self):
        return f"{self.wallet.user.email} - {self.amount} coins"


class Commission(models.Model):
    STATUS_CHOICES = [
        ("PENDING", "Pending"),
        ("AVAILABLE", "Available"),
        ("CANCELLED", "Cancelled"),
    ]

    order = models.ForeignKey(
        "orders.Order",
        on_delete=models.CASCADE,
        related_name="commissions",
        null=True,
        blank=True,
    )

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="commissions"
    )

    buyer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="generated_commissions"
    )

    level = models.PositiveSmallIntegerField()

    percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2
    )

    order_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2
    )

    coin_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="PENDING"
    )

    available_at = models.DateTimeField(
        null=True,
        blank=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["order", "recipient", "level"],
                condition=models.Q(order__isnull=False),
                name="unique_order_commission_per_recipient_level",
            ),
        ]

    def __str__(self):
        return (
            f"{self.recipient.email} - "
            f"{self.coin_amount} coins - "
            f"Level {self.level}"
        )


class CoinPayment(models.Model):
    STATUS_CHOICES = [
        ("RESERVED", "Reserved"),
        ("CONSUMED", "Consumed"),
        ("RELEASED", "Released"),
        ("REFUNDED", "Refunded"),
    ]

    order = models.OneToOneField(
        "orders.Order",
        on_delete=models.CASCADE,
        related_name="coin_payment",
    )

    wallet = models.ForeignKey(
        Wallet,
        on_delete=models.PROTECT,
        related_name="coin_payments",
    )

    coin_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="RESERVED",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    def __str__(self):
        return (
            f"Order #{self.order_id} - "
            f"{self.coin_amount} coins - "
            f"{self.status}"
        )