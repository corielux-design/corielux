from decimal import Decimal
import json

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from wallet.models import Wallet

from .cart_models import Cart, CartItem
from .checkout import create_order_from_cart
from .models import (
    Order,
    OrderItem,
    PayPalWebhookEvent,
    Product,
)
from .paypal import (
    capture_paypal_order,
    create_paypal_order,
    verify_paypal_webhook_signature,
)
from .refund_services import request_refund
from .services import (
    get_refund_deadline,
    is_refund_window_open,
    mark_order_paid,
    mark_order_payment_failed,
)


def store(request):
    products = Product.objects.filter(
        is_active=True
    ).order_by("id")

    selected_category = request.GET.get("category", "").strip().upper()

    if selected_category:
        products = products.filter(category=selected_category)

    return render(
        request,
        "2. SHOP PAGE.html",
        {
            "products": products,
            "selected_category": selected_category,
        },
    )

@login_required
def add_to_cart(request, product_id):
    product = get_object_or_404(
        Product,
        id=product_id,
        is_active=True,
    )

    if product.stock < 1:
        return HttpResponse(
            "Product is out of stock.",
            status=400,
        )

    try:
        quantity = int(
            request.POST.get("quantity", "1")
        )
    except (TypeError, ValueError):
        quantity = 1

    if quantity < 1:
        quantity = 1

    if quantity > product.stock:
        return HttpResponse(
            "Not enough stock.",
            status=400,
        )

    cart, _ = Cart.objects.get_or_create(
        user=request.user
    )

    item, created = CartItem.objects.get_or_create(
        cart=cart,
        product=product,
        defaults={"quantity": quantity},
    )

    if not created:
        new_quantity = item.quantity + quantity

        if new_quantity > product.stock:
            return HttpResponse(
                "Not enough stock.",
                status=400,
            )

        item.quantity = new_quantity

        item.save(
            update_fields=["quantity"]
        )

    return redirect("orders:cart")

@login_required

def cart_data_api(request):
    cart, _ = Cart.objects.get_or_create(
        user=request.user
    )

    items = (
        cart.items
        .select_related("product")
        .order_by("id")
    )

    data = []

    for item in items:
        product = item.product

        data.append(
            {
                "id": item.id,
                "product_id": product.id,
                "name": product.name,
                "price": str(product.price),
                "quantity": item.quantity,
                "stock": product.stock,
                "image": (
                    request.build_absolute_uri(
                        product.image.url
                    )
                    if product.image
                    else None
                ),
                "is_active": product.is_active,
            }
        )

    return JsonResponse(
        {
            "success": True,
            "items": data,
        }
    )


@login_required
@require_POST
def cart_update_api(request, item_id):
    try:
        item = (
            CartItem.objects
            .select_related("product")
            .get(
                id=item_id,
                cart__user=request.user,
            )
        )

    except CartItem.DoesNotExist:
        return JsonResponse(
            {
                "success": False,
                "message": "Cart item not found.",
            },
            status=404,
        )

    try:
        quantity = int(
            request.POST.get("quantity", "1")
        )

    except (TypeError, ValueError):
        return JsonResponse(
            {
                "success": False,
                "message": "Invalid quantity.",
            },
            status=400,
        )

    if quantity < 1:
        return JsonResponse(
            {
                "success": False,
                "message": "Quantity must be at least 1.",
            },
            status=400,
        )

    if not item.product.is_active:
        return JsonResponse(
            {
                "success": False,
                "message": "This product is no longer available.",
            },
            status=400,
        )

    if quantity > item.product.stock:
        return JsonResponse(
            {
                "success": False,
                "message": "Not enough stock.",
            },
            status=400,
        )

    item.quantity = quantity

    item.save(
        update_fields=["quantity"]
    )

    return JsonResponse(
        {
            "success": True,
            "quantity": item.quantity,
        }
    )


@login_required
@require_POST
def cart_remove_api(request, item_id):
    try:
        item = CartItem.objects.get(
            id=item_id,
            cart__user=request.user,
        )

    except CartItem.DoesNotExist:
        return JsonResponse(
            {
                "success": False,
                "message": "Cart item not found.",
            },
            status=404,
        )

    item.delete()

    return JsonResponse(
        {
            "success": True,
        }
    )

@login_required
def cart_view(request):
    cart, _ = Cart.objects.get_or_create(
        user=request.user
    )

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
        subtotal = (
            item.product.price * item.quantity
        )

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
    cart, _ = Cart.objects.get_or_create(
        user=request.user
    )

    CartItem.objects.filter(
        cart=cart,
        product_id=product_id,
    ).delete()

    return redirect("orders:cart")


@login_required
def checkout_view(request):
    cart, _ = Cart.objects.get_or_create(
        user=request.user
    )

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

    wallet = Wallet.objects.filter(
        user=request.user
    ).first()

    available_coins = (
        wallet.available_coins
        if wallet
        else Decimal("0.00")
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

            <h3>Wallet</h3>

            <p>
                Available coins:
                <strong>{available_coins}</strong>
            </p>

            <p>
                <label>
                    Coins to use<br>
                    <input type="number"
                           name="coins_used"
                           value="0.00"
                           min="0"
                           max="{min(available_coins, subtotal)}"
                           step="0.01">
                </label>
            </p>

            <p>
                1 coin = $1.00
            </p>

            <p>
                Use 0 coins to pay entirely with PayPal or Xendit.
                Use the full order total to pay entirely with coins.
            </p>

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

            <br>

            <label>
                <input type="radio"
                       name="payment_method"
                       value="COINS">
                Coins
            </label>

            <br><br>

            <button type="submit">
                Place Order
            </button>
        </form>

        <p>
            <a href="/cart/">Back to Cart</a>
        </p>
        """

        return HttpResponse(html)

    payment_method = request.POST.get(
        "payment_method"
    )

    if payment_method not in {
        "PAYPAL",
        "XENDIT",
        "COINS",
    }:
        return HttpResponse(
            "Invalid payment method.",
            status=400,
        )

    try:
        coins_used = Decimal(
            request.POST.get(
                "coins_used",
                "0.00",
            )
        ).quantize(
            Decimal("0.01")
        )

    except Exception:
        return HttpResponse(
            "Invalid coin amount.",
            status=400,
        )

    try:
        order = create_order_from_cart(
            request.user,
            payment_method=payment_method,
            full_name=request.POST.get(
                "full_name",
                "",
            ),
            phone=request.POST.get(
                "phone",
                "",
            ),
            address=request.POST.get(
                "address",
                "",
            ),
            city=request.POST.get(
                "city",
                "",
            ),
            province=request.POST.get(
                "province",
                "",
            ),
            postal_code=request.POST.get(
                "postal_code",
                "",
            ),
            coins_used=coins_used,
        )

    except ValueError as exc:
        return HttpResponse(
            str(exc),
            status=400,
        )

    if payment_method == "PAYPAL":
        return redirect(
            "orders:paypal_start",
            order_id=order.id,
        )

    return HttpResponse(
        f"""
        <h1>Order Created</h1>

        <p>Order #{order.id}</p>
        <p>Status: {order.status}</p>
        <p>Payment method: {order.payment_method}</p>
        <p>Total: ${order.total}</p>
        <p>Coins used: {order.coins_used}</p>
        <p>Cash due: ${order.cash_due}</p>

        <p>
            <a href="{reverse('orders:order_detail', args=[order.id])}">
                View Order
            </a>
        </p>
        """
    )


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
    <p>Coins used: ${order.coins_used}</p>
    <p>Cash due: ${order.cash_due}</p>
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
            Refund deadline:
            <strong>{refund_deadline}</strong>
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
                <strong>
                    The 7-day refund / return period has expired.
                </strong>
            </p>

            <p>
                Refund requests can no longer be submitted for this order.
            </p>
            """

    if order.status == "PENDING":
        csrf_token = get_token(request)

        if order.payment_method == "PAYPAL":
            html += f"""
            <hr>

            <h2>Payment</h2>

            <p>
                Cash due:
                <strong>${order.cash_due}</strong>
            </p>

            <p>
                <a href="{reverse('orders:paypal_start', args=[order.id])}">
                    Pay with PayPal
                </a>
            </p>
            """

        else:
            html += f"""
            <hr>

            <h2>Payment</h2>

            <p>
                Payment method:
                <strong>{order.payment_method}</strong>
            </p>

            <p>
                Coins used:
                <strong>{order.coins_used}</strong>
            </p>

            <p>
                Cash due:
                <strong>${order.cash_due}</strong>
            </p>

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
        return HttpResponse(
            "Refund requests must use POST.",
            status=405,
        )

    order = get_object_or_404(
        Order,
        id=order_id,
        user=request.user,
    )

    try:
        refund_request = request_refund(
            order,
            request.user,
            reason=request.POST.get(
                "reason",
                "",
            ).strip(),
        )

    except ValueError as exc:
        return HttpResponse(
            str(exc),
            status=400,
        )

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


@login_required
def paypal_start(request, order_id):
    order = get_object_or_404(
        Order,
        id=order_id,
        user=request.user,
    )

    if order.status != "PENDING":
        return HttpResponse(
            "Only pending orders can be paid.",
            status=400,
        )

    if order.payment_method != "PAYPAL":
        return HttpResponse(
            "This order is not configured for PayPal.",
            status=400,
        )

    try:
        response = create_paypal_order(
            order,
            request,
        )

    except ValueError as exc:
        return HttpResponse(
            str(exc),
            status=400,
        )

    approval_url = None

    for link in response.body.links or []:
        if link.rel == "approve":
            approval_url = link.href
            break

    if not approval_url:
        return HttpResponse(
            "PayPal approval URL was not returned.",
            status=502,
        )

    return redirect(approval_url)


@login_required
def paypal_return(request, order_id):
    order = get_object_or_404(
        Order,
        id=order_id,
        user=request.user,
    )

    if order.status == "PAID":
        return redirect(
            "orders:order_detail",
            order_id=order.id,
        )

    if order.payment_method != "PAYPAL":
        return HttpResponse(
            "This order is not configured for PayPal.",
            status=400,
        )

    if not order.paypal_order_id:
        return HttpResponse(
            "PayPal order ID is missing.",
            status=400,
        )

    try:
        response = capture_paypal_order(order)

    except Exception:
        return HttpResponse(
            "PayPal payment capture failed.",
            status=502,
        )

    paypal_order = response.body

    if paypal_order.status != "COMPLETED":
        return HttpResponse(
            "PayPal payment was not completed.",
            status=400,
        )

    try:
        paypal_amount = Decimal(
            str(
                paypal_order.purchase_units[0]
                .payments
                .captures[0]
                .amount
                .value
            )
        ).quantize(
            Decimal("0.01")
        )

    except Exception:
        return HttpResponse(
            "Unable to verify PayPal payment amount.",
            status=502,
        )

    expected_amount = order.cash_due.quantize(
        Decimal("0.01")
    )

    if paypal_amount != expected_amount:
        return HttpResponse(
            "PayPal payment amount does not match the order.",
            status=400,
        )

    try:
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


@login_required
def paypal_cancel(request, order_id):
    order = get_object_or_404(
        Order,
        id=order_id,
        user=request.user,
    )

    if order.status == "PAID":
        return HttpResponse(
            "This order has already been paid and cannot be cancelled.",
            status=400,
        )

    if order.status != "PENDING":
        return HttpResponse(
            "Only pending orders can be cancelled.",
            status=400,
        )

    if order.payment_method != "PAYPAL":
        return HttpResponse(
            "This order is not configured for PayPal.",
            status=400,
        )

    try:
        mark_order_payment_failed(order)

    except ValueError as exc:
        return HttpResponse(
            str(exc),
            status=400,
        )

    return redirect(
        "orders:order_detail",
        order_id=order.id,
    )


@csrf_exempt
@require_POST
def paypal_webhook(request):
    """
    Receive and securely process PayPal webhook events.

    PayPal webhook requests are not authenticated with Django
    sessions or CSRF tokens. Authenticity is established by
    PayPal's webhook signature verification API.

    Webhook event recording and order processing are handled
    atomically so unexpected failures do not leave a permanently
    recorded but unprocessed webhook event.
    """

    try:
        webhook_event = json.loads(
            request.body.decode("utf-8")
        )

    except (UnicodeDecodeError, json.JSONDecodeError):
        return JsonResponse(
            {
                "status": "invalid",
                "message": "Invalid JSON payload.",
            },
            status=400,
        )

    if not isinstance(webhook_event, dict):
        return JsonResponse(
            {
                "status": "invalid",
                "message": "PayPal webhook payload must be a JSON object.",
            },
            status=400,
        )

    event_id = webhook_event.get("id")
    event_type = webhook_event.get("event_type")

    if not event_id or not event_type:
        return JsonResponse(
            {
                "status": "invalid",
                "message": "PayPal webhook event ID or type is missing.",
            },
            status=400,
        )

    try:
        verified = verify_paypal_webhook_signature(
            webhook_event=webhook_event,
            webhook_headers=request.headers,
        )

    except ValueError:
        return JsonResponse(
            {
                "status": "invalid",
                "message": "PayPal webhook verification failed.",
            },
            status=400,
        )

    except Exception:
        return JsonResponse(
            {
                "status": "error",
                "message": "PayPal webhook verification service is unavailable.",
            },
            status=500,
        )

    if not verified:
        return JsonResponse(
            {
                "status": "invalid",
                "message": "PayPal webhook signature is invalid.",
            },
            status=400,
        )

    resource = webhook_event.get(
        "resource",
        {},
    )

    if not isinstance(resource, dict):
        return JsonResponse(
            {
                "status": "invalid",
                "message": "PayPal webhook resource is invalid.",
            },
            status=400,
        )

    resource_id = resource.get(
        "id",
        "",
    )

    try:
        with transaction.atomic():
            webhook_event_record, created = (
                PayPalWebhookEvent.objects.get_or_create(
                    event_id=event_id,
                    defaults={
                        "event_type": event_type,
                        "resource_id": resource_id,
                    },
                )
            )

            webhook_event_record = (
                PayPalWebhookEvent.objects
                .select_for_update()
                .get(pk=webhook_event_record.pk)
            )

            if (
                not created
                and webhook_event_record.processed_at is not None
            ):
                return JsonResponse(
                    {
                        "status": "duplicate",
                        "message": "Webhook event has already been processed.",
                    },
                    status=200,
                )

            if event_type == "PAYMENT.CAPTURE.COMPLETED":
                related_ids = (
                    resource
                    .get("supplementary_data", {})
                    .get("related_ids", {})
                )

                if not isinstance(related_ids, dict):
                    raise ValueError(
                        "PayPal related IDs are invalid."
                    )

                paypal_order_id = related_ids.get(
                    "order_id"
                )

                if paypal_order_id:
                    order = (
                        Order.objects
                        .filter(
                            paypal_order_id=paypal_order_id,
                            payment_method="PAYPAL",
                        )
                        .first()
                    )

                    if order:
                        capture_amount = (
                            resource
                            .get("amount", {})
                            .get("value")
                        )

                        capture_currency = (
                            resource
                            .get("amount", {})
                            .get("currency_code")
                        )

                        if (
                            capture_amount is None
                            or capture_currency != "USD"
                        ):
                            raise ValueError(
                                "Invalid PayPal capture amount or currency."
                            )

                        webhook_amount = Decimal(
                            str(capture_amount)
                        ).quantize(
                            Decimal("0.01")
                        )

                        expected_amount = (
                            order.cash_due
                            .quantize(Decimal("0.01"))
                        )

                        if webhook_amount != expected_amount:
                            raise ValueError(
                                "PayPal webhook payment amount does not match the order."
                            )

                        mark_order_paid(order)

            elif event_type == "PAYMENT.CAPTURE.DENIED":
                related_ids = (
                    resource
                    .get("supplementary_data", {})
                    .get("related_ids", {})
                )

                if not isinstance(related_ids, dict):
                    raise ValueError(
                        "PayPal related IDs are invalid."
                    )

                paypal_order_id = related_ids.get(
                    "order_id"
                )

                if paypal_order_id:
                    order = (
                        Order.objects
                        .filter(
                            paypal_order_id=paypal_order_id,
                            payment_method="PAYPAL",
                        )
                        .first()
                    )

                    if order and order.status == "PENDING":
                        mark_order_payment_failed(order)

            webhook_event_record.processed_at = timezone.now()

            webhook_event_record.save(
                update_fields=[
                    "processed_at",
                ]
            )

    except ValueError:
        return JsonResponse(
            {
                "status": "invalid",
                "message": "PayPal webhook could not be processed.",
            },
            status=400,
        )

    except Exception:
        return JsonResponse(
            {
                "status": "error",
                "message": "PayPal webhook processing failed.",
            },
            status=500,
        )

    return JsonResponse(
        {
            "status": "processed",
        },
        status=200,
    )



@login_required
def product_detail(request, product_id):
    product = get_object_or_404(
        Product,
        id=product_id,
        is_active=True,
    )

    related_products = (
        Product.objects
        .filter(
            is_active=True,
            category=product.category,
        )
        .exclude(id=product.id)
        .order_by("-id")[:4]
    )

    return render(
        request,
        "3. PRODUCT PAGE.html",
        {
            "product": product,
            "related_products": related_products,
        },
    )



