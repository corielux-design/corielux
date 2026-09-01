from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from wallet.models import Commission, Wallet
from wallet.serializers import WalletSerializer, CommissionSerializer


class WalletAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        wallet, created = Wallet.objects.get_or_create(
            user=request.user
        )

        return Response(
            WalletSerializer(wallet).data
        )


class CommissionListAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        commissions = (
            Commission.objects
            .filter(recipient=request.user)
            .select_related("recipient", "order", "buyer")
            .order_by("-created_at")
        )

        return Response(
            CommissionSerializer(
                commissions,
                many=True,
            ).data
        )
