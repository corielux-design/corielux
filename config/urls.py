from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/", include("accounts.urls")),
    path("api/referrals/", include("accounts.api_urls")),
    path("", include("orders.urls")),
    path("api/wallet/", include("wallet.urls")),
]


