from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from accounts.models import User
from orders.models import Order
from wallet.models import (
    CoinPayment,
    CoinTransaction,
    Commission,
    Wallet,
)
from wallet.services import (
    consume_reserved_coins,
    create_referral_commissions,
    release_available_commissions,
    release_reserved_coins,
    reserve_coins_for_order,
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

        self.assertEqual(
            self.level1.wallet.available_coins,
            Decimal("0.00"),
        )

        self.assertEqual(
            self.level2.wallet.available_coins,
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

        commissions.update(
            available_at=timezone.now() - timedelta(seconds=1)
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


class CoinReservationTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            email="coinbuyer@test.com",
            password="testpass123",
        )

        self.wallet = Wallet.objects.create(
            user=self.user,
            available_coins=Decimal("100.00"),
        )

        self.order = Order.objects.create(
            user=self.user,
            payment_method="PAYPAL",
            subtotal=Decimal("100.00"),
            shipping_cost=Decimal("0.00"),
            total=Decimal("100.00"),
            status="PENDING",
        )

    def test_reserve_coins_moves_available_to_reserved(self):
        payment = reserve_coins_for_order(
            self.order,
            Decimal("50.00"),
        )

        self.wallet.refresh_from_db()

        self.assertEqual(
            self.wallet.available_coins,
            Decimal("50.00"),
        )

        self.assertEqual(
            self.wallet.reserved_coins,
            Decimal("50.00"),
        )

        self.assertEqual(
            payment.coin_amount,
            Decimal("50.00"),
        )

        self.assertEqual(
            payment.status,
            "RESERVED",
        )

    def test_reserve_creates_coin_payment(self):
        payment = reserve_coins_for_order(
            self.order,
            Decimal("50.00"),
        )

        self.assertEqual(
            CoinPayment.objects.count(),
            1,
        )

        self.assertEqual(
            payment.order,
            self.order,
        )

        self.assertEqual(
            payment.wallet,
            self.wallet,
        )

        self.assertEqual(
            payment.status,
            "RESERVED",
        )

    def test_insufficient_balance_is_rejected(self):
        with self.assertRaisesMessage(
            ValueError,
            "Insufficient available coins.",
        ):
            reserve_coins_for_order(
                self.order,
                Decimal("150.00"),
            )

        self.wallet.refresh_from_db()

        self.assertEqual(
            self.wallet.available_coins,
            Decimal("100.00"),
        )

        self.assertEqual(
            self.wallet.reserved_coins,
            Decimal("0.00"),
        )

        self.assertEqual(
            CoinPayment.objects.count(),
            0,
        )

    def test_duplicate_reservation_returns_existing_payment(self):
        first = reserve_coins_for_order(
            self.order,
            Decimal("50.00"),
        )

        second = reserve_coins_for_order(
            self.order,
            Decimal("50.00"),
        )

        self.assertEqual(first.pk, second.pk)

        self.assertEqual(
            CoinPayment.objects.count(),
            1,
        )

        self.wallet.refresh_from_db()

        self.assertEqual(
            self.wallet.available_coins,
            Decimal("50.00"),
        )

        self.assertEqual(
            self.wallet.reserved_coins,
            Decimal("50.00"),
        )

    def test_duplicate_reservation_with_different_amount_is_rejected(self):
        reserve_coins_for_order(
            self.order,
            Decimal("50.00"),
        )

        with self.assertRaisesMessage(
            ValueError,
            "A coin payment already exists for this order.",
        ):
            reserve_coins_for_order(
                self.order,
                Decimal("25.00"),
            )

        self.wallet.refresh_from_db()

        self.assertEqual(
            self.wallet.available_coins,
            Decimal("50.00"),
        )

        self.assertEqual(
            self.wallet.reserved_coins,
            Decimal("50.00"),
        )

    def test_zero_coin_amount_is_rejected(self):
        with self.assertRaisesMessage(
            ValueError,
            "Coin amount must be greater than zero.",
        ):
            reserve_coins_for_order(
                self.order,
                Decimal("0.00"),
            )

    def test_negative_coin_amount_is_rejected(self):
        with self.assertRaisesMessage(
            ValueError,
            "Coin amount must be greater than zero.",
        ):
            reserve_coins_for_order(
                self.order,
                Decimal("-10.00"),
            )

    def test_release_reserved_coins_restores_available_balance(self):
        reserve_coins_for_order(
            self.order,
            Decimal("50.00"),
        )

        result = release_reserved_coins(self.order)

        self.assertTrue(result)

        self.wallet.refresh_from_db()

        self.assertEqual(
            self.wallet.available_coins,
            Decimal("100.00"),
        )

        self.assertEqual(
            self.wallet.reserved_coins,
            Decimal("0.00"),
        )

        payment = CoinPayment.objects.get(
            order=self.order
        )

        self.assertEqual(
            payment.status,
            "RELEASED",
        )

    def test_release_reserved_coins_is_idempotent(self):
        reserve_coins_for_order(
            self.order,
            Decimal("50.00"),
        )

        first = release_reserved_coins(self.order)
        second = release_reserved_coins(self.order)

        self.assertTrue(first)
        self.assertFalse(second)

        self.wallet.refresh_from_db()

        self.assertEqual(
            self.wallet.available_coins,
            Decimal("100.00"),
        )

        self.assertEqual(
            self.wallet.reserved_coins,
            Decimal("0.00"),
        )

        self.assertEqual(
            CoinPayment.objects.count(),
            1,
        )


class CoinConsumptionTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            email="spender@test.com",
            password="testpass123",
        )

        self.wallet = Wallet.objects.create(
            user=self.user,
            available_coins=Decimal("100.00"),
        )

        self.order = Order.objects.create(
            user=self.user,
            payment_method="COINS",
            subtotal=Decimal("100.00"),
            shipping_cost=Decimal("0.00"),
            total=Decimal("100.00"),
            coins_used=Decimal("50.00"),
            cash_due=Decimal("50.00"),
            status="PENDING",
        )

        reserve_coins_for_order(
            self.order,
            Decimal("50.00"),
        )

    def test_consume_moves_reserved_coins_out_of_reserved_balance(self):
        result = consume_reserved_coins(self.order)

        self.assertTrue(result)

        self.wallet.refresh_from_db()

        self.assertEqual(
            self.wallet.available_coins,
            Decimal("50.00"),
        )

        self.assertEqual(
            self.wallet.reserved_coins,
            Decimal("0.00"),
        )

    def test_consume_marks_coin_payment_as_consumed(self):
        consume_reserved_coins(self.order)

        payment = CoinPayment.objects.get(
            order=self.order
        )

        self.assertEqual(
            payment.status,
            "CONSUMED",
        )

    def test_consume_creates_spend_transaction(self):
        consume_reserved_coins(self.order)

        transactions = CoinTransaction.objects.filter(
            order=self.order,
            transaction_type="SPEND",
        )

        self.assertEqual(
            transactions.count(),
            1,
        )

        transaction = transactions.first()

        self.assertEqual(
            transaction.wallet,
            self.wallet,
        )

        self.assertEqual(
            transaction.amount,
            Decimal("50.00"),
        )

        self.assertEqual(
            transaction.status,
            "COMPLETED",
        )

    def test_spend_transaction_is_linked_to_order(self):
        consume_reserved_coins(self.order)

        transaction = CoinTransaction.objects.get(
            order=self.order,
            transaction_type="SPEND",
        )

        self.assertEqual(
            transaction.order,
            self.order,
        )

    def test_consume_is_idempotent(self):
        first = consume_reserved_coins(self.order)
        second = consume_reserved_coins(self.order)

        self.assertTrue(first)
        self.assertFalse(second)

        self.wallet.refresh_from_db()

        self.assertEqual(
            self.wallet.available_coins,
            Decimal("50.00"),
        )

        self.assertEqual(
            self.wallet.reserved_coins,
            Decimal("0.00"),
        )

        self.assertEqual(
            CoinTransaction.objects.filter(
                order=self.order,
                transaction_type="SPEND",
            ).count(),
            1,
        )

    def test_consumed_payment_cannot_be_consumed_again(self):
        consume_reserved_coins(self.order)

        payment = CoinPayment.objects.get(
            order=self.order
        )

        self.assertEqual(
            payment.status,
            "CONSUMED",
        )

        result = consume_reserved_coins(self.order)

        self.assertFalse(result)

        self.assertEqual(
            CoinTransaction.objects.filter(
                order=self.order,
                transaction_type="SPEND",
            ).count(),
            1,
        )

    def test_released_payment_cannot_be_consumed(self):
        release_reserved_coins(self.order)

        with self.assertRaisesMessage(
            ValueError,
            "Only reserved coin payments can be consumed.",
        ):
            consume_reserved_coins(self.order)

        self.wallet.refresh_from_db()

        self.assertEqual(
            self.wallet.available_coins,
            Decimal("100.00"),
        )

        self.assertEqual(
            self.wallet.reserved_coins,
            Decimal("0.00"),
        )

        self.assertEqual(
            CoinTransaction.objects.filter(
                order=self.order,
                transaction_type="SPEND",
            ).count(),
            0,
        )

    def test_insufficient_reserved_balance_is_rejected(self):
        self.wallet.reserved_coins = Decimal("25.00")
        self.wallet.save(
            update_fields=[
                "reserved_coins",
                "updated_at",
            ]
        )

        with self.assertRaisesMessage(
            ValueError,
            "Insufficient reserved coin balance.",
        ):
            consume_reserved_coins(self.order)

        payment = CoinPayment.objects.get(
            order=self.order
        )

        self.assertEqual(
            payment.status,
            "RESERVED",
        )

        self.assertEqual(
            CoinTransaction.objects.filter(
                order=self.order,
                transaction_type="SPEND",
            ).count(),
            0,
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