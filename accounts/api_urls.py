from django.urls import path

from accounts.views_api import ReferralNetworkAPIView


urlpatterns = [
    path(
        "",
        ReferralNetworkAPIView.as_view(),
        name="referral-network",
    ),
]
