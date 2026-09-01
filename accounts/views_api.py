from collections import deque

from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from accounts.serializers import ReferralUserSerializer


class ReferralNetworkAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        direct_referrals = list(
            request.user.referrals.all().order_by("date_joined")
        )

        network = []

        queue = deque(
            (user, 1)
            for user in direct_referrals
        )

        while queue:
            user, level = queue.popleft()

            user.referral_level = level
            user.referral_count = user.referrals.count()

            network.append(user)

            for child in user.referrals.all().order_by("date_joined"):
                queue.append((child, level + 1))

        for user in direct_referrals:
            user.referral_level = 1
            user.referral_count = user.referrals.count()

        return Response(
            {
                "referral_code": request.user.referral_code,
                "direct_referrals": ReferralUserSerializer(
                    direct_referrals,
                    many=True,
                ).data,
                "total_referrals": len(network),
                "network": ReferralUserSerializer(
                    network,
                    many=True,
                ).data,
            }
        )
