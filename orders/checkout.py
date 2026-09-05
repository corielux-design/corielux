from decimal import Decimal

from django.db import transaction

from wallet.services import reserve_coins_for_order

from .models import Cart, Order, OrderItem, Product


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
    coins_used=Decimal("0.00"),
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

    if payment_method not in {"PAYPAL", "XENDIT", "COINS"}:
        raise ValueError("Invalid payment method.")

    coins_used = Decimal(str(coins_used)).quantize(
        Decimal("0.01")
    )

    if coins_used < Decimal("0.00"):
        raise ValueError("Coin amount cannot be negative.")

    subtotal = Decimal("0.00")

    locked_products = {}

    for cart_item in items:
        product = (
            Product.objects
            .select_for_update()
            .get(pk=cart_item.product_id)
        )

        locked_products[product.id] = product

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

    if coins_used > total:
        raise ValueError(
            "Coins used cannot exceed the order total."
        )

    if payment_method == "COINS":
        if coins_used != total:
            raise ValueError(
                "A coin-only order must use enough coins to cover the full total."
            )
    else:
        if coins_used >= total:
            raise ValueError(
                "PayPal or Xendit orders must have a cash amount due."
            )

    cash_due = (
        total - coins_used
    ).quantize(Decimal("0.01"))

    order = Order.objects.create(
        user=user,
        payment_method=payment_method,
        subtotal=subtotal,
        shipping_cost=shipping_cost,
        total=total,
        coins_used=coins_used,
        cash_due=cash_due,
        status="PENDING",
        full_name=full_name,
        phone=phone,
        address=address,
        city=city,
        province=province,
        postal_code=postal_code,
    )

    for cart_item in items:
        product = locked_products[cart_item.product_id]

        OrderItem.objects.create(
            order=order,
            product=product,
            product_name=product.name,
            price=product.price,
            quantity=cart_item.quantity,
            subtotal=product.price * cart_item.quantity,
        )

        product.stock -= cart_item.quantity

        product.save(
            update_fields=[
                "stock",
            ]
        )

    if coins_used > Decimal("0.00"):
        reserve_coins_for_order(
            order=order,
            coin_amount=coins_used,
        )

    cart.items.all().delete()

    return order