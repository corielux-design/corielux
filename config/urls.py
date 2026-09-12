from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.shortcuts import render
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.static import serve
from django.urls import include, path, re_path

from accounts.views import account_view
from orders.console_page import console_page
from orders.console_views import contact_inquiry_create_api
from orders.referral_views import referral_redirect, referral_view


def landing_page(request):
    from orders.models import Product

    products = Product.objects.filter(
        is_active=True
    ).order_by("id")

    category_definitions = [
        ("NECKLACE", "Necklace", "/media/categories/necklace.png"),
        ("BRACELET", "Bracelet", "/media/categories/bracelet.png"),
        ("EARRINGS", "Earrings", "/media/categories/earrings.png"),
        ("PENDANTS", "Pendants", "/media/categories/pendants.png"),
    ]

    categories = []
    for code, name, image in category_definitions:
        if products.filter(category=code).exists():
            categories.append({
                "code": code,
                "name": name,
                "image": image,
            })

    return render(
        request,
        "1. LANDING PAGE.html",
        {
            "products": products[:3],
            "categories": categories,
        },
    )
@ensure_csrf_cookie
def contact_page(request):
    return render(request, "5. CONTACT PAGE.html")


urlpatterns = [
    # ============================================================
    # CUSTOMER PAGES
    # ============================================================

    path(
        "",
        landing_page,
        name="landing",
    ),

    path(
        "shop/",
        include("orders.urls"),
    ),

    path(
        "about/",
        lambda request: render(
            request,
            "4. ABOUT PAGE.html",
        ),
        name="about",
    ),

    path(
        "contact/",
        contact_page,
        name="contact",
    ),

    path(
        "referral/",
        referral_view,
        name="referral",
    ),

    path(
        "r/<str:referral_code>/",
        referral_redirect,
        name="referral_redirect",
    ),

    path(
        "faq/",
        lambda request: render(
            request,
            "FAQ.html",
        ),
        name="faq",
    ),

    path(
        "privacy-policy/",
        lambda request: render(
            request,
            "privacy-policy.html",
        ),
        name="privacy_policy",
    ),

    path(
        "return-policy/",
        lambda request: render(
            request,
            "return-policy.html",
        ),
        name="return_policy",
    ),

    path(
        "terms/",
        lambda request: render(
            request,
            "terms.html",
        ),
        name="terms",
    ),

    path(
        "shipping/",
        lambda request: render(
            request,
            "shipping.html",
        ),
        name="shipping",
    ),

    # ============================================================
    # CUSTOMER ACCOUNT
    # ============================================================

    path(
        "account/",
        account_view,
        name="account",
    ),

    # ============================================================
    # ACCOUNTS / CUSTOMER APIs
    # ============================================================

    path(
        "accounts/",
        include("accounts.urls"),
    ),

    path(
        "api/referrals/",
        include("accounts.api_urls"),
    ),

    path(
        "api/wallet/",
        include("wallet.urls"),
    ),

    # Contact Us submission API
    path(
        "api/contact/",
        contact_inquiry_create_api,
        name="contact_inquiry_create",
    ),

    # ============================================================
    # DJANGO ADMIN
    # ============================================================

    path(
        "admin/",
        admin.site.urls,
    ),

    # ============================================================
    # CORIELUX ADMIN CONSOLE
    # ============================================================

    path(
        "admin-console/",
        console_page,
        name="admin_console",
    ),

    path(
        "admin-console/api/",
        include("orders.console_urls"),
    ),
]


urlpatterns += [
    re_path(
        r"^media/(?P<path>.*)$",
        serve,
        {"document_root": settings.MEDIA_ROOT},
    ),
]

