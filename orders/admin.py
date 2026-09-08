from django.contrib import admin, messages

from .models import Product, Order, OrderItem, RefundRequest
from .refund_services import approve_refund, reject_refund


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "name",
        "price",
        "stock",
        "is_active",
        "image",
        "created_at",
    )

    list_filter = (
        "is_active",
    )

    search_fields = (
        "name",
        "description",
    )

    ordering = (
        "-id",
    )


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0

    readonly_fields = (
        "product",
        "product_name",
        "price",
        "quantity",
        "subtotal",
    )


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "user",
        "full_name",
        "status",
        "payment_method",
        "total",
        "created_at",
        "delivered_at",
    )

    list_filter = (
        "status",
        "payment_method",
    )

    search_fields = (
        "user__email",
        "user__username",
        "full_name",
        "phone",
        "address",
        "city",
        "province",
        "postal_code",
    )

    readonly_fields = (
        "user",
        "subtotal",
        "shipping_cost",
        "total",
        "created_at",
        "updated_at",
        "delivered_at",
    )

    fieldsets = (
        (
            "Customer",
            {
                "fields": (
                    "user",
                    "full_name",
                    "phone",
                )
            },
        ),
        (
            "Shipping Information",
            {
                "fields": (
                    "address",
                    "city",
                    "province",
                    "postal_code",
                )
            },
        ),
        (
            "Payment & Order",
            {
                "fields": (
                    "status",
                    "payment_method",
                    "subtotal",
                    "shipping_cost",
                    "total",
                )
            },
        ),
        (
            "Timeline",
            {
                "fields": (
                    "created_at",
                    "updated_at",
                    "delivered_at",
                )
            },
        ),
    )

    inlines = [
        OrderItemInline,
    ]

    ordering = (
        "-id",
    )


@admin.register(OrderItem)
class OrderItemAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "order",
        "product_name",
        "quantity",
        "price",
        "subtotal",
    )

    search_fields = (
        "product_name",
        "order__user__email",
    )

    ordering = (
        "-id",
    )


@admin.register(RefundRequest)
class RefundRequestAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "order",
        "user",
        "status",
        "requested_at",
        "reviewed_at",
        "completed_at",
    )

    list_filter = (
        "status",
    )

    search_fields = (
        "order__id",
        "user__email",
        "reason",
    )

    readonly_fields = (
        "order",
        "user",
        "reason",
        "requested_at",
        "reviewed_at",
        "completed_at",
    )

    actions = (
        "approve_selected_refunds",
        "reject_selected_refunds",
    )

    ordering = (
        "-id",
    )

    @admin.action(description="Approve selected refund requests")
    def approve_selected_refunds(self, request, queryset):
        approved = 0

        for refund_request in queryset.filter(status="PENDING"):
            try:
                approve_refund(refund_request)
                approved += 1
            except ValueError as exc:
                self.message_user(
                    request,
                    f"Order #{refund_request.order_id}: {exc}",
                    level=messages.ERROR,
                )

        if approved:
            self.message_user(
                request,
                f"{approved} refund request(s) approved.",
                level=messages.SUCCESS,
            )

    @admin.action(description="Reject selected refund requests")
    def reject_selected_refunds(self, request, queryset):
        rejected = 0

        for refund_request in queryset.filter(status="PENDING"):
            try:
                reject_refund(refund_request)
                rejected += 1
            except ValueError as exc:
                self.message_user(
                    request,
                    f"Order #{refund_request.order_id}: {exc}",
                    level=messages.ERROR,
                )

        if rejected:
            self.message_user(
                request,
                f"{rejected} refund request(s) rejected.",
                level=messages.SUCCESS,
            )
