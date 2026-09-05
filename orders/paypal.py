from decimal import Decimal

import requests

from django.conf import settings

from paypalserversdk.configuration import Configuration, Environment
from paypalserversdk.http.auth.o_auth_2 import (
    ClientCredentialsAuthCredentials,
)
from paypalserversdk.models.money import Money
from paypalserversdk.models.order_application_context import (
    OrderApplicationContext,
)
from paypalserversdk.models.order_request import OrderRequest
from paypalserversdk.models.purchase_unit_request import PurchaseUnitRequest
from paypalserversdk.paypal_serversdk_client import PaypalServersdkClient


def get_paypal_api_base_url():
    if settings.PAYPAL_ENVIRONMENT.upper() == "SANDBOX":
        return "https://api-m.sandbox.paypal.com"

    return "https://api-m.paypal.com"


def get_paypal_client():
    if not settings.PAYPAL_CLIENT_ID:
        raise ValueError(
            "PayPal client ID is not configured."
        )

    if not settings.PAYPAL_CLIENT_SECRET:
        raise ValueError(
            "PayPal client secret is not configured."
        )

    environment = (
        Environment.SANDBOX
        if settings.PAYPAL_ENVIRONMENT.upper() == "SANDBOX"
        else Environment.PRODUCTION
    )

    credentials = ClientCredentialsAuthCredentials(
        o_auth_client_id=settings.PAYPAL_CLIENT_ID,
        o_auth_client_secret=settings.PAYPAL_CLIENT_SECRET,
    )

    configuration = Configuration(
        environment=environment,
        client_credentials_auth_credentials=credentials,
    )

    return PaypalServersdkClient(
        config=configuration
    )


def get_paypal_access_token():
    if not settings.PAYPAL_CLIENT_ID:
        raise ValueError(
            "PayPal client ID is not configured."
        )

    if not settings.PAYPAL_CLIENT_SECRET:
        raise ValueError(
            "PayPal client secret is not configured."
        )

    response = requests.post(
        f"{get_paypal_api_base_url()}/v1/oauth2/token",
        auth=(
            settings.PAYPAL_CLIENT_ID,
            settings.PAYPAL_CLIENT_SECRET,
        ),
        headers={
            "Accept": "application/json",
            "Accept-Language": "en_US",
        },
        data={
            "grant_type": "client_credentials",
        },
        timeout=15,
    )

    response.raise_for_status()

    data = response.json()

    access_token = data.get("access_token")

    if not access_token:
        raise ValueError(
            "PayPal did not return an access token."
        )

    return access_token


def verify_paypal_webhook_signature(
    webhook_event,
    webhook_headers,
):
    if not settings.PAYPAL_WEBHOOK_ID:
        raise ValueError(
            "PayPal webhook ID is not configured."
        )

    required_headers = [
        "PAYPAL-AUTH-ALGO",
        "PAYPAL-CERT-URL",
        "PAYPAL-TRANSMISSION-ID",
        "PAYPAL-TRANSMISSION-SIG",
        "PAYPAL-TRANSMISSION-TIME",
    ]

    headers = {
        key.upper(): value
        for key, value in webhook_headers.items()
    }

    missing_headers = [
        header
        for header in required_headers
        if not headers.get(header)
    ]

    if missing_headers:
        raise ValueError(
            "Missing PayPal webhook headers: "
            + ", ".join(missing_headers)
        )

    access_token = get_paypal_access_token()

    verification_payload = {
        "transmission_id": headers[
            "PAYPAL-TRANSMISSION-ID"
        ],
        "transmission_time": headers[
            "PAYPAL-TRANSMISSION-TIME"
        ],
        "cert_url": headers[
            "PAYPAL-CERT-URL"
        ],
        "auth_algo": headers[
            "PAYPAL-AUTH-ALGO"
        ],
        "transmission_sig": headers[
            "PAYPAL-TRANSMISSION-SIG"
        ],
        "webhook_id": settings.PAYPAL_WEBHOOK_ID,
        "webhook_event": webhook_event,
    }

    response = requests.post(
        (
            f"{get_paypal_api_base_url()}"
            "/v1/notifications/verify-webhook-signature"
        ),
        headers={
            "Authorization": (
                f"Bearer {access_token}"
            ),
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        json=verification_payload,
        timeout=15,
    )

    response.raise_for_status()

    verification = response.json()

    return (
        verification.get("verification_status")
        == "SUCCESS"
    )


def create_paypal_order(order, request):
    if order.cash_due <= Decimal("0.00"):
        raise ValueError(
            "A PayPal payment requires a cash amount greater than zero."
        )

    if order.paypal_order_id:
        raise ValueError(
            "A PayPal order already exists for this order."
        )

    return_url = request.build_absolute_uri(
        f"/orders/{order.id}/paypal/return/"
    )

    cancel_url = request.build_absolute_uri(
        f"/orders/{order.id}/paypal/cancel/"
    )

    amount = Money(
        currency_code="USD",
        value=str(
            order.cash_due.quantize(
                Decimal("0.01")
            )
        ),
    )

    purchase_unit = PurchaseUnitRequest(
        amount=amount,
        reference_id=str(order.id),
        description=f"CorieLux Order #{order.id}",
    )

    application_context = OrderApplicationContext(
        brand_name="CorieLux",
        user_action="PAY_NOW",
        shipping_preference="NO_SHIPPING",
        return_url=return_url,
        cancel_url=cancel_url,
    )

    paypal_order = OrderRequest(
        intent="CAPTURE",
        purchase_units=[purchase_unit],
        application_context=application_context,
    )

    client = get_paypal_client()

    response = client.orders.create_order(
        {
            "body": paypal_order,
        }
    )

    paypal_order_id = response.body.id

    if not paypal_order_id:
        raise ValueError(
            "PayPal did not return an order ID."
        )

    order.paypal_order_id = paypal_order_id

    order.save(
        update_fields=[
            "paypal_order_id",
            "updated_at",
        ]
    )

    return response


def capture_paypal_order(order):
    if not order.paypal_order_id:
        raise ValueError(
            "PayPal order ID is missing."
        )

    client = get_paypal_client()

    response = client.orders.capture_order(
        {
            "id": order.paypal_order_id,
            "paypal_request_id": (
                f"corielux-order-{order.id}-capture"
            ),
        }
    )

    return response