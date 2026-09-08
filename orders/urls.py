from django.urls import path

from . import views
from .referral_views import referral_view, referral_redirect

app_name = "orders"

urlpatterns = [
    path(
        "product/<int:product_id>/",
        views.product_detail,
        name="product_detail",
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
        "",
        views.store,
        name="store",
    ),

    path(
        "cart/",
        views.cart_view,
        name="cart",
    ),

    path(
        "cart/data/",
        views.cart_data_api,
        name="cart_data",
    ),

    path(
        "cart/item/<int:item_id>/update/",
        views.cart_update_api,
        name="cart_update",
    ),

    path(
        "cart/item/<int:item_id>/remove/",
        views.cart_remove_api,
        name="cart_remove",
    ),

    path(
        "cart/add/<int:product_id>/",
        views.add_to_cart,
        name="add_to_cart",
    ),

    path(
        "cart/remove/<int:product_id>/",
        views.remove_from_cart,
        name="remove_from_cart",
    ),

    path(
        "checkout/",
        views.checkout_view,
        name="checkout",
    ),

    path(
        "orders/",
        views.my_orders,
        name="my_orders",
    ),

    path(
        "orders/<int:order_id>/",
        views.order_detail,
        name="order_detail",
    ),

    path(
        "orders/<int:order_id>/refund/",
        views.request_refund_view,
        name="request_refund",
    ),

    path(
        "orders/<int:order_id>/pay/",
        views.pay_test_order,
        name="pay_test_order",
    ),

    path(
        "orders/<int:order_id>/paypal/",
        views.paypal_start,
        name="paypal_start",
    ),

    path(
        "orders/<int:order_id>/paypal/return/",
        views.paypal_return,
        name="paypal_return",
    ),

    path(
        "orders/<int:order_id>/paypal/cancel/",
        views.paypal_cancel,
        name="paypal_cancel",
    ),

    path(
        "paypal/webhook/",
        views.paypal_webhook,
        name="paypal_webhook",
    ),
]
