from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse

from .cart_models import Cart, CartItem
from .checkout import create_order_from_cart
from .refund_services import request_refund
from .services import get_refund_deadline, is_refund_window_open
from .models import Product, Order


def store(request):
    products = Product.objects.filter(is_active=True).order_by("id")

    html = "<h1>CorieLux Store</h1>"

    for product in products:
        html += f"""
        <div style="margin-bottom:20px">
            <h2>{product.name}</h2>
            <p>{product.description}</p>
            <p>Price: ${product.price}</p>
            <p>Stock: {product.stock}</p>
            <a href="{reverse('orders:add_to_cart', args=[product.id])}">
                Add to Cart
            </a>
        </div>
        """

    html += f'<p><a href="{reverse("orders:cart")}">View Cart</a></p>'

    if request.user.is_authenticated:
        html += f"""
        <p>
            Logged in as: <strong>{request.user.email}</strong>
            |
            <a href="{reverse('accounts:logout')}">
                Logout
            </a>
        </p>
        """
    else:
        html += f"""
        <p>
            <a href="{reverse('accounts:login')}">
                Login
            </a>
        </p>
        """

    if request.user.is_authenticated:
        html += f"""
        <p>
            <a href="{reverse('orders:my_orders')}">
                My Orders
            </a>
        </p>
        """

    return HttpResponse(html)


@login_required
def add_to_cart(request, product_id):
    product = get_object_or_404(
        Product,
        id=product_id,
        is_active=True,
    )

    if product.stock < 1:
        return HttpResponse("Product is out of stock.", status=400)

    cart, _ = Cart.objects.get_or_create(user=request.user)

    item, created = CartItem.objects.get_or_create(
        cart=cart,
        product=product,
        defaults={"quantity": 1},
    )

    if not created:
        if item.quantity >= product.stock:
            return HttpResponse("Not enough stock.", status=400)

        item.quantity += 1
        item.save(update_fields=["quantity"])

    return redirect("orders:cart")


@login_required
def cart_view(request):
    cart, _ = Cart.objects.get_or_create(user=request.user)
    items = cart.items.select_related("product")

    total = sum(
        (
            item.product.price * item.quantity
            for item in items
        ),
        Decimal("0.00"),
    )

    html = "<h1>Your Cart</h1>"

    for item in items:
        subtotal = item.product.price * item.quantity

        html += f"""
        <div style="margin-bottom:20px">
            <h2>{item.product.name}</h2>
            <p>Price: ${item.product.price}</p>
            <p>Quantity: {item.quantity}</p>
            <p>Subtotal: ${subtotal}</p>
            <a href="{reverse('orders:remove_from_cart', args=[item.product.id])}">
                Remove
            </a>
        </div>
        """

    html += f"""
        <hr>
        <h2>Total: ${total}</h2>
        <p><a href="{reverse('orders:store')}">Continue Shopping</a></p>
        <p><a href="{reverse('orders:checkout')}">Checkout</a></p>
        <p><a href="{reverse('orders:my_orders')}">My Orders</a></p>
    """

    return HttpResponse(html)


@login_required
def remove_from_cart(request, product_id):
    cart, _ = Cart.objects.get_or_create(user=request.user)

    CartItem.objects.filter(
        cart=cart,
        product_id=product_id,
    ).delete()

    return redirect("orders:cart")


@login_required
def checkout_view(request):
    cart, _ = Cart.objects.get_or_create(user=request.user)
    items = cart.items.select_related("product")

    if not items.exists():
        return HttpResponse(
            "<h1>Your cart is empty</h1>"
            '<p><a href="/">Back to store</a></p>'
        )

    subtotal = sum(
        (
            item.product.price * item.quantity
            for item in items
        ),
        Decimal("0.00"),
    )

    if request.method == "GET":
        csrf_token = get_token(request)

        html = f"""
        <h1>Checkout</h1>

        <h2>Shipping Information</h2>

        <form method="post">
            <input type="hidden"
                   name="csrfmiddlewaretoken"
                   value="{csrf_token}">

            <p>
                <label>
                    Full Name<br>
                    <input type="text"
                           name="full_name"
                           required>
                </label>
            </p>

            <p>
                <label>
                    Phone<br>
                    <input type="text"
                           name="phone"
                           required>
                </label>
            </p>

            <p>
                <label>
                    Address<br>
                    <textarea name="address"
                              rows="4"
                              required></textarea>
                </label>
            </p>

            <p>
                <label>
                    City<br>
                    <input type="text"
                           name="city"
                           required>
                </label>
            </p>

            <p>
                <label>
                    Province<br>
                    <input type="text"
                           name="province"
                           required>
                </label>
            </p>

            <p>
                <label>
                    Postal Code<br>
                    <input type="text"
                           name="postal_code"
                           required>
                </label>
            </p>

            <h2>Order Summary</h2>
        """

        for item in items:
            html += f"""
            <p>
                {item.product.name}
                x {item.quantity}
                - ${item.product.price * item.quantity}
            </p>
            """

        html += f"""
            <hr>

            <h2>Subtotal: ${subtotal}</h2>
            <h2>Shipping: $0.00</h2>
            <h2>Total: ${subtotal}</h2>

            <h3>Payment Method</h3>

            <label>
                <input type="radio"
                       name="payment_method"
                       value="PAYPAL"
                       checked>
                PayPal
            </label>

            <br>

            <label>
                <input type="radio"
                       name="payment_method"
                       value="XENDIT">
                Xendit
            </label>

            <br><br>

            <button type="submit">
                Place Test Order
            </button>
        </form>

        <p>
            <a href="/cart/">Back to Cart</a>
        </p>
        """

        return HttpResponse(html)

    payment_method = request.POST.get("payment_method")

    if payment_method not in {"PAYPAL", "XENDIT"}:
        return HttpResponse("Invalid payment method.", status=400)

    try:
        order = create_order_from_cart(
            request.user,
            payment_method=payment_method,
            full_name=request.POST.get("full_name", ""),
            phone=request.POST.get("phone", ""),
            address=request.POST.get("address", ""),
            city=request.POST.get("city", ""),
            province=request.POST.get("province", ""),
            postal_code=request.POST.get("postal_code", ""),
        )
    except ValueError as exc:
        return HttpResponse(str(exc), status=400)

    return HttpResponse(f"""
        <h1>Test Order Created</h1>

        <p>Order #{order.id}</p>
        <p>Status: {order.status}</p>
        <p>Payment method: {order.payment_method}</p>
        <p>Total: ${order.total}</p>

        <h2>Shipping Information</h2>

        <p>Name: {order.full_name}</p>
        <p>Phone: {order.phone}</p>
        <p>Address: {order.address}</p>
        <p>City: {order.city}</p>
        <p>Province: {order.province}</p>
        <p>Postal Code: {order.postal_code}</p>

        <p>This is currently a test payment.</p>

        <p>
            <a href="{reverse('orders:my_orders')}">
                View My Orders
            </a>
        </p>
    """)


@login_required
def my_orders(request):
    orders = Order.objects.filter(
        user=request.user
    ).order_by("-created_at")

    html = """
    <h1>My Orders</h1>
    """

    if not orders.exists():
        html += """
        <p>You have no orders yet.</p>
        """

    for order in orders:
        html += f"""
        <div style="border:1px solid #ccc;
                    padding:15px;
                    margin-bottom:15px">

            <h2>Order #{order.id}</h2>

            <p>Status: {order.status}</p>
            <p>Payment: {order.payment_method}</p>
            <p>Total: ${order.total}</p>
            <p>Created: {order.created_at}</p>
        """

        if order.delivered_at:
            html += f"""
            <p>Delivered: {order.delivered_at}</p>
            """

        html += f"""
            <p>
                <a href="{reverse('orders:order_detail', args=[order.id])}">
                    View Order
                </a>
            </p>
        </div>
        """

    html += f"""
    <p>
        <a href="{reverse('orders:store')}">
            Back to Store
        </a>
    </p>
    """

    return HttpResponse(html)


@login_required
def order_detail(request, order_id):
    order = get_object_or_404(
        Order.objects.prefetch_related("items"),
        id=order_id,
        user=request.user,
    )

    html = f"""
    <h1>Order #{order.id}</h1>

    <p>Status: {order.status}</p>
    <p>Payment method: {order.payment_method}</p>

    <h2>Shipping Information</h2>

    <p>Name: {order.full_name}</p>
    <p>Phone: {order.phone}</p>
    <p>Address: {order.address}</p>
    <p>City: {order.city}</p>
    <p>Province: {order.province}</p>
    <p>Postal Code: {order.postal_code}</p>

    <h2>Items</h2>
    """

    for item in order.items.all():
        html += f"""
        <div style="margin-bottom:15px">
            <strong>{item.product_name}</strong>
            <p>Quantity: {item.quantity}</p>
            <p>Price: ${item.price}</p>
            <p>Subtotal: ${item.subtotal}</p>
        </div>
        """

    html += f"""
    <hr>

    <p>Subtotal: ${order.subtotal}</p>
    <p>Shipping: ${order.shipping_cost}</p>
    <h2>Total: ${order.total}</h2>
    """

    if order.delivered_at:
        html += f"""
        <p>Delivered: {order.delivered_at}</p>
        """

    if order.delivered_at:
        refund_deadline = get_refund_deadline(order)
        refund_window_open = is_refund_window_open(order)

        html += f"""
        <hr>

        <h2>Refund / Return</h2>

        <p>
            You have 7 days from the delivery date to request a refund.
        </p>

        <p>
            Refund deadline: <strong>{refund_deadline}</strong>
        </p>
        """

        try:
            existing_refund = order.refund_request
        except Exception:
            existing_refund = None

        if existing_refund:
            html += f"""
            <p>
                Refund request status:
                <strong>{existing_refund.status}</strong>
            </p>
            """

        elif refund_window_open:
            csrf_token = get_token(request)

            html += f"""
            <form method="post"
                  action="{reverse('orders:request_refund', args=[order.id])}">

                <input type="hidden"
                       name="csrfmiddlewaretoken"
                       value="{csrf_token}">

                <p>
                    <label>
                        Reason for refund / return<br>
                        <textarea name="reason"
                                  rows="4"
                                  cols="50"
                                  placeholder="Please explain why you would like to return this product."></textarea>
                    </label>
                </p>

                <button type="submit">
                    Request Refund / Return
                </button>
            </form>
            """

        else:
            html += """
            <p>
                <strong>The 7-day refund / return period has expired.</strong>
            </p>

            <p>
                Refund requests can no longer be submitted for this order.
            </p>
            """

    if order.status == "PENDING":
        csrf_token = get_token(request)

        html += f"""
        <hr>

        <h2>Payment</h2>

        <form method="post"
              action="{reverse('orders:pay_test_order', args=[order.id])}">

            <input type="hidden"
                   name="csrfmiddlewaretoken"
                   value="{csrf_token}">

            <button type="submit">
                Pay Test Order
            </button>

        </form>
        """

    html += f"""
    <p>
        <a href="{reverse('orders:my_orders')}">
            Back to My Orders
        </a>
    </p>
    """

    return HttpResponse(html)

@login_required
def request_refund_view(request, order_id):
    if request.method != "POST":
        return HttpResponse("Refund requests must use POST.", status=405)

    order = get_object_or_404(
        Order,
        id=order_id,
        user=request.user,
    )

    try:
        refund_request = request_refund(
            order,
            request.user,
            reason=request.POST.get("reason", "").strip(),
        )
    except ValueError as exc:
        return HttpResponse(str(exc), status=400)

    return HttpResponse(
        f"<h1>Refund Request Submitted</h1>"
        f"<p>Order #{order.id}</p>"
        f"<p>Status: {refund_request.status}</p>"
        "<p>Your refund request has been submitted for review.</p>"
        f"<p><a href='{reverse('orders:order_detail', args=[order.id])}'>Back to Order</a></p>"
    )


@login_required
def pay_test_order(request, order_id):
    order = get_object_or_404(
        Order,
        id=order_id,
        user=request.user,
    )

    if request.method != "POST":
        return HttpResponse(
            "Test payment must use POST.",
            status=405,
        )

    try:
        from .services import mark_order_paid

        mark_order_paid(order)

    except ValueError as exc:
        return HttpResponse(
            str(exc),
            status=400,
        )

    return redirect(
        "orders:order_detail",
        order_id=order.id,
    )

