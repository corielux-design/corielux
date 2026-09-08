from django.urls import path

from . import console_views


app_name = "console"


urlpatterns = [
    path(
        "products/",
        console_views.product_list_api,
        name="product_list",
    ),
    path(
        "products/save/",
        console_views.product_save_api,
        name="product_save",
    ),
    path(
        "products/<int:product_id>/toggle/",
        console_views.product_toggle_api,
        name="product_toggle",
    ),
    path(
        "inquiries/",
        console_views.inquiry_list_api,
        name="inquiry_list",
    ),
    path(
        "inquiries/<int:inquiry_id>/read/",
        console_views.inquiry_mark_read_api,
        name="inquiry_mark_read",
    ),
]
