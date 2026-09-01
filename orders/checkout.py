from decimal import Decimal

from django.db import transaction

from .models import Cart, Order, OrderItem


@transaction.atomic
def create_order_from_cart(
    user,
    payment_method="PAYPAL",
    full_name="",
    phone="",
    address="",
    city="",
    province="",
    postal_code="",
):
    cart = (
        Cart.objects
        .select_related("user")
        .prefetch_related("items__product")
        .get(user=user)
    )

    items = list(cart.items.all())

    if not items:
        raise ValueError("Cart is empty.")

    if payment_method not in {"PAYPAL", "XENDIT"}:
        raise ValueError("Invalid payment method.")

    subtotal = Decimal("0.00")

    for cart_item in items:
        product = cart_item.product

        if not product.is_active:
            raise ValueError(
                f"{product.name} is no longer available."
            )

        if cart_item.quantity > product.stock:
            raise ValueError(
                f"Not enough stock for {product.name}."
            )

        subtotal += product.price * cart_item.quantity

    shipping_cost = Decimal("0.00")
    total = subtotal + shipping_cost

    order = Order.objects.create(
        user=user,
        payment_method=payment_method,
        subtotal=subtotal,
        shipping_cost=shipping_cost,
        total=total,
        status="PENDING",
        full_name=full_name,
        phone=phone,
        address=address,
        city=city,
        province=province,
        postal_code=postal_code,
    )

    for cart_item in items:
        product = cart_item.product

        OrderItem.objects.create(
            order=order,
            product=product,
            product_name=product.name,
            price=product.price,
            quantity=cart_item.quantity,
            subtotal=product.price * cart_item.quantity,
        )

        product.stock -= cart_item.quantity
        product.save(update_fields=["stock"])

    cart.items.all().delete()

    return order
