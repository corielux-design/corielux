from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from accounts.models import User
from wallet.models import CoinTransaction, Commission, Wallet

from .checkout import create_order_from_cart
from .models import Cart, CartItem, Order, Product, RefundRequest
from .refund_services import (
    approve_refund,
    reject_refund,
    request_refund,
)
from .services import mark_order_delivered, mark_order_paid


class OrderCheckoutTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            email="buyer@test.com",
            password="testpass123",
        )

        self.product = Product.objects.create(
            name="Test Product",
            description="Test product",
            price=Decimal("100.00"),
            stock=10,
            is_active=True,
        )

        self.cart = Cart.objects.create(
            user=self.user,
        )

    def test_order_is_created_from_cart(self):
        CartItem.objects.create(
            cart=self.cart,
            product=self.product,
            quantity=2,
        )

        order = create_order_from_cart(
            self.user,
            payment_method="PAYPAL",
            full_name="Test Buyer",
        )

        self.assertEqual(order.status, "PENDING")
        self.assertEqual(order.subtotal, Decimal("200.00"))
        self.assertEqual(order.total, Decimal("200.00"))

        self.assertEqual(
            order.items.count(),
            1,
        )

        item = order.items.first()

        self.assertEqual(item.quantity, 2)
        self.assertEqual(item.subtotal, Decimal("200.00"))

    def test_stock_decreases_when_order_is_created(self):
        CartItem.objects.create(
            cart=self.cart,
            product=self.product,
            quantity=3,
        )

        create_order_from_cart(self.user)

        self.product.refresh_from_db()

        self.assertEqual(
            self.product.stock,
            7,
        )

    def test_cart_is_cleared_after_order_creation(self):
        CartItem.objects.create(
            cart=self.cart,
            product=self.product,
            quantity=2,
        )

        create_order_from_cart(self.user)

        self.assertEqual(
            self.cart.items.count(),
            0,
        )

    def test_empty_cart_is_rejected(self):
        with self.assertRaisesMessage(
            ValueError,
            "Cart is empty.",
        ):
            create_order_from_cart(self.user)

    def test_invalid_payment_method_is_rejected(self):
        CartItem.objects.create(
            cart=self.cart,
            product=self.product,
            quantity=1,
        )

        with self.assertRaisesMessage(
            ValueError,
            "Invalid payment method.",
        ):
            create_order_from_cart(
                self.user,
                payment_method="INVALID",
            )

    def test_inactive_product_is_rejected(self):
        self.product.is_active = False
        self.product.save(update_fields=["is_active"])

        CartItem.objects.create(
            cart=self.cart,
            product=self.product,
            quantity=1,
        )

        with self.assertRaisesMessage(
            ValueError,
            "Test Product is no longer available.",
        ):
            create_order_from_cart(self.user)

    def test_insufficient_stock_is_rejected(self):
        CartItem.objects.create(
            cart=self.cart,
            product=self.product,
            quantity=11,
        )

        with self.assertRaisesMessage(
            ValueError,
            "Not enough stock for Test Product.",
        ):
            create_order_from_cart(self.user)


class OrderPaymentAndDeliveryTests(TestCase):

    def setUp(self):
        self.level2 = User.objects.create_user(
            email="level2@test.com",
            password="testpass123",
        )

        self.level1 = User.objects.create_user(
            email="level1@test.com",
            password="testpass123",
            referred_by=self.level2,
        )

        self.buyer = User.objects.create_user(
            email="buyer@test.com",
            password="testpass123",
            referred_by=self.level1,
        )

        Wallet.objects.create(user=self.level1)
        Wallet.objects.create(user=self.level2)

        self.order = Order.objects.create(
            user=self.buyer,
            payment_method="PAYPAL",
            subtotal=Decimal("100.00"),
            shipping_cost=Decimal("0.00"),
            total=Decimal("100.00"),
            status="PENDING",
        )

    def test_payment_changes_pending_order_to_paid(self):
        result = mark_order_paid(self.order)

        self.assertTrue(result)

        self.order.refresh_from_db()

        self.assertEqual(
            self.order.status,
            "PAID",
        )

    def test_payment_creates_referral_commissions(self):
        mark_order_paid(self.order)

        self.assertEqual(
            Commission.objects.filter(order=self.order).count(),
            2,
        )

        commissions = Commission.objects.filter(
            order=self.order
        ).order_by("level")

        self.assertEqual(
            commissions[0].coin_amount,
            Decimal("20.00"),
        )

        self.assertEqual(
            commissions[1].coin_amount,
            Decimal("10.00"),
        )

    def test_payment_cannot_be_repeated(self):
        first = mark_order_paid(self.order)
        second = mark_order_paid(self.order)

        self.assertTrue(first)
        self.assertFalse(second)

        self.assertEqual(
            Commission.objects.filter(order=self.order).count(),
            2,
        )

    def test_delivery_sets_delivered_at(self):
        mark_order_paid(self.order)

        result = mark_order_delivered(self.order)

        self.assertTrue(result)

        self.order.refresh_from_db()

        self.assertEqual(
            self.order.status,
            "DELIVERED",
        )

        self.assertIsNotNone(
            self.order.delivered_at,
        )

    def test_delivery_sets_commission_available_at(self):
        mark_order_paid(self.order)
        mark_order_delivered(self.order)

        self.order.refresh_from_db()

        commissions = Commission.objects.filter(
            order=self.order
        )

        for commission in commissions:
            expected = (
                self.order.delivered_at
                + timedelta(days=7)
            )

            self.assertEqual(
                commission.available_at,
                expected,
            )

            self.assertEqual(
                commission.status,
                "PENDING",
            )

    def test_delivery_cannot_be_repeated(self):
        mark_order_paid(self.order)
        mark_order_delivered(self.order)

        result = mark_order_delivered(self.order)

        self.assertFalse(result)


class RefundRequestTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            email="buyer@test.com",
            password="testpass123",
        )

        self.order = Order.objects.create(
            user=self.user,
            payment_method="PAYPAL",
            subtotal=Decimal("100.00"),
            shipping_cost=Decimal("0.00"),
            total=Decimal("100.00"),
            status="DELIVERED",
            delivered_at=timezone.now(),
        )

    def test_refund_request_is_created(self):
        refund = request_refund(
            self.order,
            self.user,
            reason="Product is defective.",
        )

        self.assertEqual(
            refund.status,
            "PENDING",
        )

        self.assertEqual(
            refund.reason,
            "Product is defective.",
        )

        self.assertEqual(
            refund.order,
            self.order,
        )

    def test_refund_requires_delivery(self):
        self.order.status = "PAID"
        self.order.delivered_at = None
        self.order.save(
            update_fields=[
                "status",
                "delivered_at",
            ]
        )

        with self.assertRaisesMessage(
            ValueError,
            "A refund can only be requested after the order is delivered.",
        ):
            request_refund(
                self.order,
                self.user,
            )

    def test_refund_requires_correct_user(self):
        other_user = User.objects.create_user(
            email="other@test.com",
            password="testpass123",
        )

        with self.assertRaisesMessage(
            ValueError,
            "You cannot request a refund for this order.",
        ):
            request_refund(
                self.order,
                other_user,
            )

    def test_refund_window_expires_after_seven_days(self):
        self.order.delivered_at = (
            timezone.now() - timedelta(days=8)
        )

        self.order.save(
            update_fields=["delivered_at"]
        )

        with self.assertRaisesMessage(
            ValueError,
            "The 7-day refund window has expired.",
        ):
            request_refund(
                self.order,
                self.user,
            )

    def test_duplicate_refund_request_is_rejected(self):
        request_refund(
            self.order,
            self.user,
            reason="First request",
        )

        with self.assertRaisesMessage(
            ValueError,
            "A refund request already exists for this order.",
        ):
            request_refund(
                self.order,
                self.user,
                reason="Second request",
            )


class RefundApprovalTests(TestCase):

    def setUp(self):
        self.level2 = User.objects.create_user(
            email="level2@test.com",
            password="testpass123",
        )

        self.level1 = User.objects.create_user(
            email="level1@test.com",
            password="testpass123",
            referred_by=self.level2,
        )

        self.buyer = User.objects.create_user(
            email="buyer@test.com",
            password="testpass123",
            referred_by=self.level1,
        )

        Wallet.objects.create(
            user=self.level1,
            available_coins=Decimal("0.00"),
            pending_coins=Decimal("0.00"),
        )

        Wallet.objects.create(
            user=self.level2,
            available_coins=Decimal("0.00"),
            pending_coins=Decimal("0.00"),
        )

        self.order = Order.objects.create(
            user=self.buyer,
            payment_method="PAYPAL",
            subtotal=Decimal("100.00"),
            shipping_cost=Decimal("0.00"),
            total=Decimal("100.00"),
            status="PENDING",
        )

        mark_order_paid(self.order)
        mark_order_delivered(self.order)

        self.refund = request_refund(
            self.order,
            self.buyer,
            reason="I want to return this product.",
        )

    def test_approved_refund_changes_order_to_refunded(self):
        approve_refund(self.refund)

        self.order.refresh_from_db()

        self.assertEqual(
            self.order.status,
            "REFUNDED",
        )

    def test_approved_refund_changes_request_to_approved(self):
        approve_refund(self.refund)

        self.refund.refresh_from_db()

        self.assertEqual(
            self.refund.status,
            "APPROVED",
        )

        self.assertIsNotNone(
            self.refund.reviewed_at,
        )

    def test_approved_refund_cancels_commissions(self):
        approve_refund(self.refund)

        commissions = Commission.objects.filter(
            order=self.order
        )

        self.assertEqual(
            commissions.count(),
            2,
        )

        for commission in commissions:
            self.assertEqual(
                commission.status,
                "CANCELLED",
            )

    def test_approved_refund_reverses_pending_wallet_coins(self):
        self.level1.wallet.refresh_from_db()
        self.level2.wallet.refresh_from_db()

        self.assertEqual(
            self.level1.wallet.pending_coins,
            Decimal("20.00"),
        )

        self.assertEqual(
            self.level2.wallet.pending_coins,
            Decimal("10.00"),
        )

        approve_refund(self.refund)

        self.level1.wallet.refresh_from_db()
        self.level2.wallet.refresh_from_db()

        self.assertEqual(
            self.level1.wallet.pending_coins,
            Decimal("0.00"),
        )

        self.assertEqual(
            self.level2.wallet.pending_coins,
            Decimal("0.00"),
        )

    def test_approved_refund_creates_cancel_transactions(self):
        approve_refund(self.refund)

        transactions = CoinTransaction.objects.filter(
            commission__order=self.order,
            transaction_type="CANCEL",
        )

        self.assertEqual(
            transactions.count(),
            2,
        )

        for transaction in transactions:
            self.assertEqual(
                transaction.status,
                "COMPLETED",
            )

    def test_rejected_refund_does_not_cancel_commissions(self):
        reject_refund(self.refund)

        self.order.refresh_from_db()
        self.refund.refresh_from_db()

        self.assertEqual(
            self.order.status,
            "DELIVERED",
        )

        self.assertEqual(
            self.refund.status,
            "REJECTED",
        )

        commissions = Commission.objects.filter(
            order=self.order
        )

        for commission in commissions:
            self.assertEqual(
                commission.status,
                "PENDING",
            )

        self.assertEqual(
            CoinTransaction.objects.filter(
                commission__order=self.order,
                transaction_type="CANCEL",
            ).count(),
            0,
        )

