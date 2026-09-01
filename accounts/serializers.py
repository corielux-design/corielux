from rest_framework import serializers

from accounts.models import User


class ReferralUserSerializer(serializers.ModelSerializer):
    referral_level = serializers.IntegerField(read_only=True)
    referral_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "first_name",
            "last_name",
            "country",
            "referral_code",
            "referral_level",
            "referral_count",
            "date_joined",
        ]
