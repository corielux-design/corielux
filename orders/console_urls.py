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
    path(
        "products/import/preview/",
        console_views.product_import_preview_api,
        name="product_import_preview",
    ),

    path(
        "products/import/commit/",
        console_views.product_import_commit_api,
        name="product_import_commit",
    ),
    path(
    "products/images/bulk-attach/",
    console_views.product_image_bulk_attach_api,
    name="product_image_bulk_attach",
    ),
]
