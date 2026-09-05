from django.contrib import admin

from .models import Wallet, CoinTransaction, Commission, CoinPayment


@admin.register(Wallet)
class WalletAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "user",
        "available_coins",
        "pending_coins",
        "reserved_coins",
        "created_at",
        "updated_at",
    )

    search_fields = (
        "user__email",
        "user__first_name",
        "user__last_name",
    )

    readonly_fields = (
        "user",
        "available_coins",
        "pending_coins",
        "reserved_coins",
        "created_at",
        "updated_at",
    )

    ordering = (
        "-id",
    )


@admin.register(Commission)
class CommissionAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "order",
        "recipient",
        "buyer",
        "level",
        "percentage",
        "order_amount",
        "coin_amount",
        "status",
        "available_at",
        "created_at",
    )

    list_filter = (
        "status",
        "level",
        "percentage",
    )

    search_fields = (
        "recipient__email",
        "recipient__first_name",
        "recipient__last_name",
        "buyer__email",
        "buyer__first_name",
        "buyer__last_name",
        "order__id",
    )

    readonly_fields = (
        "order",
        "recipient",
        "buyer",
        "level",
        "percentage",
        "order_amount",
        "coin_amount",
        "status",
        "available_at",
        "created_at",
        "updated_at",
    )

    ordering = (
        "-id",
    )


@admin.register(CoinTransaction)
class CoinTransactionAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "wallet",
        "order",
        "commission",
        "amount",
        "transaction_type",
        "status",
        "created_at",
    )

    list_filter = (
        "transaction_type",
        "status",
    )

    search_fields = (
        "wallet__user__email",
        "order__id",
        "commission__recipient__email",
        "description",
    )

    readonly_fields = (
        "wallet",
        "order",
        "commission",
        "amount",
        "transaction_type",
        "status",
        "description",
        "created_at",
    )

    ordering = (
        "-id",
    )


@admin.register(CoinPayment)
class CoinPaymentAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "order",
        "wallet",
        "coin_amount",
        "status",
        "created_at",
        "updated_at",
    )

    list_filter = (
        "status",
    )

    search_fields = (
        "order__id",
        "wallet__user__email",
    )

    readonly_fields = (
        "order",
        "wallet",
        "coin_amount",
        "status",
        "created_at",
        "updated_at",
    )

    ordering = (
        "-id",
    )
