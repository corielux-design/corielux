from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from accounts.models import User
from orders.models import Order
from wallet.models import CoinTransaction, Commission, Wallet
from wallet.services import (
    create_referral_commissions,
    release_available_commissions,
)


class ReferralCommissionTests(TestCase):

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
            status="PAID",
        )

    def test_creates_level_1_and_level_2_commissions(self):
        commissions = create_referral_commissions(self.order)

        self.assertEqual(len(commissions), 2)

        level1 = Commission.objects.get(
            order=self.order,
            level=1,
        )

        level2 = Commission.objects.get(
            order=self.order,
            level=2,
        )

        self.assertEqual(level1.recipient, self.level1)
        self.assertEqual(level1.percentage, Decimal("20.00"))
        self.assertEqual(level1.coin_amount, Decimal("20.00"))

        self.assertEqual(level2.recipient, self.level2)
        self.assertEqual(level2.percentage, Decimal("10.00"))
        self.assertEqual(level2.coin_amount, Decimal("10.00"))

    def test_commissions_start_as_pending(self):
        create_referral_commissions(self.order)

        commissions = Commission.objects.filter(order=self.order)

        self.assertEqual(commissions.count(), 2)

        for commission in commissions:
            self.assertEqual(commission.status, "PENDING")
            self.assertIsNone(commission.available_at)

    def test_coins_are_added_to_pending_wallet_balance(self):
        create_referral_commissions(self.order)

        level1_wallet = self.level1.wallet
        level2_wallet = self.level2.wallet

        level1_wallet.refresh_from_db()
        level2_wallet.refresh_from_db()

        self.assertEqual(
            level1_wallet.pending_coins,
            Decimal("20.00"),
        )

        self.assertEqual(
            level2_wallet.pending_coins,
            Decimal("10.00"),
        )

        self.assertEqual(
            level1_wallet.available_coins,
            Decimal("0.00"),
        )

        self.assertEqual(
            level2_wallet.available_coins,
            Decimal("0.00"),
        )

    def test_duplicate_commission_creation_is_prevented(self):
        first = create_referral_commissions(self.order)
        second = create_referral_commissions(self.order)

        self.assertEqual(len(first), 2)
        self.assertEqual(len(second), 2)

        self.assertEqual(
            Commission.objects.filter(order=self.order).count(),
            2,
        )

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

    def test_release_moves_pending_coins_to_available(self):
        create_referral_commissions(self.order)

        commissions = Commission.objects.filter(
            order=self.order
        )

        available_time = timezone.now() - timedelta(seconds=1)

        commissions.update(
            available_at=available_time
        )

        released = release_available_commissions()

        self.assertEqual(len(released), 2)

        self.level1.wallet.refresh_from_db()
        self.level2.wallet.refresh_from_db()

        self.assertEqual(
            self.level1.wallet.pending_coins,
            Decimal("0.00"),
        )

        self.assertEqual(
            self.level1.wallet.available_coins,
            Decimal("20.00"),
        )

        self.assertEqual(
            self.level2.wallet.pending_coins,
            Decimal("0.00"),
        )

        self.assertEqual(
            self.level2.wallet.available_coins,
            Decimal("10.00"),
        )

    def test_release_marks_commissions_available(self):
        create_referral_commissions(self.order)

        Commission.objects.filter(
            order=self.order
        ).update(
            available_at=timezone.now() - timedelta(seconds=1)
        )

        release_available_commissions()

        commissions = Commission.objects.filter(
            order=self.order
        )

        for commission in commissions:
            self.assertEqual(
                commission.status,
                "AVAILABLE",
            )

    def test_release_creates_coin_transactions(self):
        create_referral_commissions(self.order)

        Commission.objects.filter(
            order=self.order
        ).update(
            available_at=timezone.now() - timedelta(seconds=1)
        )

        release_available_commissions()

        transactions = CoinTransaction.objects.filter(
            commission__order=self.order,
            transaction_type="RELEASE",
        )

        self.assertEqual(transactions.count(), 2)

        for transaction in transactions:
            self.assertEqual(
                transaction.status,
                "COMPLETED",
            )

    def test_release_is_idempotent(self):
        create_referral_commissions(self.order)

        Commission.objects.filter(
            order=self.order
        ).update(
            available_at=timezone.now() - timedelta(seconds=1)
        )

        first_release = release_available_commissions()
        second_release = release_available_commissions()

        self.assertEqual(len(first_release), 2)
        self.assertEqual(len(second_release), 0)

        self.assertEqual(
            CoinTransaction.objects.filter(
                commission__order=self.order,
                transaction_type="RELEASE",
            ).count(),
            2,
        )


class ReferralEdgeCaseTests(TestCase):

    def test_order_without_referrer_creates_no_commission(self):
        buyer = User.objects.create_user(
            email="buyer@test.com",
            password="testpass123",
        )

        order = Order.objects.create(
            user=buyer,
            payment_method="PAYPAL",
            subtotal=Decimal("100.00"),
            shipping_cost=Decimal("0.00"),
            total=Decimal("100.00"),
            status="PAID",
        )

        commissions = create_referral_commissions(order)

        self.assertEqual(commissions, [])
        self.assertEqual(
            Commission.objects.filter(order=order).count(),
            0,
        )
