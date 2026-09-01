from django.urls import path

from wallet.views import WalletAPIView, CommissionListAPIView


app_name = "wallet"

urlpatterns = [
    path("", WalletAPIView.as_view(), name="wallet"),
    path(
        "commissions/",
        CommissionListAPIView.as_view(),
        name="commissions",
    ),
]
