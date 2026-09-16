from .models import Cart, Product


def cart_recommendations(request):
    products = Product.objects.filter(
        is_active=True
    )

    if request.user.is_authenticated:
        cart, _ = Cart.objects.get_or_create(user=request.user)
        cart_product_ids = cart.items.values_list(
            "product_id",
            flat=True,
        )
        products = products.exclude(
            id__in=cart_product_ids
        )

    return {
        "cart_recommendations": products.order_by("-id")[:3],
    }
