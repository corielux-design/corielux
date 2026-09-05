from django.contrib import admin
from django.urls import include, path
from django.shortcuts import render


def landing_page(request):
    return render(request, "1. LANDING PAGE.html")


urlpatterns = [
    path("", landing_page, name="landing"),

    path("admin/", admin.site.urls),

    path("accounts/", include("accounts.urls")),

    path("api/referrals/", include("accounts.api_urls")),

    path("api/wallet/", include("wallet.urls")),

    path("shop/", include("orders.urls")),

    path(
        "faq/",
        lambda request: render(request, "FAQ.html"),
        name="faq",
    ),

    path(
        "privacy-policy/",
        lambda request: render(request, "privacy-policy.html"),
        name="privacy_policy",
    ),

    path(
        "return-policy/",
        lambda request: render(request, "return-policy.html"),
        name="return_policy",
    ),

    path(
        "terms/",
        lambda request: render(request, "terms.html"),
        name="terms",
    ),

    path(
        "shipping/",
        lambda request: render(request, "shipping.html"),
        name="shipping",
    ),
]