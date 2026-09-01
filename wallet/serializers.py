from rest_framework import serializers

from wallet.models import Wallet, Commission


class WalletSerializer(serializers.ModelSerializer):
    class Meta:
        model = Wallet
        fields = [
            "available_coins",
            "pending_coins",
            "created_at",
            "updated_at",
        ]


class CommissionSerializer(serializers.ModelSerializer):
    recipient_email = serializers.EmailField(
        source="recipient.email",
        read_only=True,
    )

    class Meta:
        model = Commission
        fields = [
            "id",
            "order",
            "recipient_email",
            "level",
            "percentage",
            "order_amount",
            "coin_amount",
            "status",
            "available_at",
            "created_at",
        ]
