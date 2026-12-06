import datetime
from decimal import Decimal
from django.db.models import Sum
from django.test import TestCase
from django.utils import timezone

from apps.analytics.services import build_dashboard_payload
from apps.cashbook.models import CashbookEntry
from apps.cashbook.services import compute_cashbook_summary
from apps.customers.models import Customer
from apps.loans.models import Loan
from apps.loans.services import create_loan
from apps.payments.services import record_payment
from apps.transactions.models import FinancialTransaction
from apps.trust_score.models import TrustScoreHistory
from apps.trust_score.services import recalculate_customer_trust_score


class TrustCashbookAnalyticsTests(TestCase):
    def setUp(self):
        self.customer = Customer.objects.create(full_name="Suresh Kumar", primary_mobile="9988776655")

    def test_cashbook_example_and_income_separation(self):
        today = timezone.localdate()
        CashbookEntry.objects.create(
            entry_date=today,
            entry_type=CashbookEntry.EntryType.OPENING_BALANCE,
            flow_direction=CashbookEntry.FlowDirection.OPENING,
            amount=Decimal("50000.00"),
            payment_mode="CASH",
            description="Opening balance",
            is_system_generated=False,
        )
        loan = create_loan(
            validated_data={
                "customer": self.customer,
                "loan_type": Loan.LoanType.INTEREST_BASED,
                "principal_amount": Decimal("20000.00"),
                "monthly_interest_amount": Decimal("2000.00"),
                "loan_start_date": today,
            },
            record_in_cashbook=True,
        )
        record_payment(
            customer=self.customer,
            loan=loan,
            payment_date=today,
            total_amount=Decimal("8000.00"),
            payment_category="PRINCIPAL",
            record_in_cashbook=True,
        )
        record_payment(
            customer=self.customer,
            loan=loan,
            payment_date=today,
            total_amount=Decimal("2000.00"),
            payment_category="INTEREST",
            record_in_cashbook=True,
        )
        summary = compute_cashbook_summary(date_from=today, date_to=today)
        self.assertEqual(summary["opening_cash"], "50000.00")
        self.assertEqual(summary["new_loans_given"], "20000.00")
        self.assertEqual(summary["principal_received"], "8000.00")
        self.assertEqual(summary["interest_received"], "2000.00")
        self.assertEqual(summary["closing_cash"], "40000.00")
        self.assertEqual(summary["business_interest_income"], "2000.00")

    def test_dashboard_matches_underlying_transaction_ledger(self):
        today = timezone.localdate()
        loan = create_loan(
            validated_data={
                "customer": self.customer,
                "loan_type": Loan.LoanType.INTEREST_BASED,
                "principal_amount": Decimal("30000.00"),
                "monthly_interest_amount": Decimal("1000.00"),
                "loan_start_date": today,
            },
            record_in_cashbook=True,
        )
        record_payment(
            customer=self.customer,
            loan=loan,
            payment_date=today,
            total_amount=Decimal("5000.00"),
            payment_category="PRINCIPAL",
            record_in_cashbook=True,
        )
        record_payment(
            customer=self.customer,
            loan=loan,
            payment_date=today,
            total_amount=Decimal("1000.00"),
            payment_category="INTEREST",
            record_in_cashbook=True,
        )
        dash = build_dashboard_payload(range_key="this_month")
        cards = dash["cards"]

        ledger_disbursed = FinancialTransaction.objects.filter(
            transaction_type=FinancialTransaction.TransactionType.LOAN_DISBURSEMENT
        ).aggregate(t=Sum("principal_delta"))["t"]
        ledger_p_out = FinancialTransaction.objects.aggregate(t=Sum("principal_delta"))["t"]

        self.assertEqual(Decimal(cards["total_principal_disbursed"]), ledger_disbursed)
        self.assertEqual(Decimal(cards["total_principal_returned"]), Decimal("5000.00"))
        self.assertEqual(Decimal(cards["total_interest_collected"]), Decimal("1000.00"))
        self.assertEqual(Decimal(cards["total_principal_outstanding"]), ledger_p_out)

    def test_trust_score_multiple_loans_both_types_and_manual_adjustment(self):
        today = timezone.localdate()
        create_loan(
            validated_data={
                "customer": self.customer,
                "loan_type": Loan.LoanType.INTEREST_BASED,
                "principal_amount": Decimal("10000.00"),
                "monthly_interest_amount": Decimal("300.00"),
                "loan_start_date": today,
                "due_date": today + datetime.timedelta(days=30),
            },
            record_in_cashbook=False,
        )
        create_loan(
            validated_data={
                "customer": self.customer,
                "loan_type": Loan.LoanType.FINANCE,
                "principal_amount": Decimal("10000.00"),
                "total_repayment_amount": Decimal("12000.00"),
                "loan_start_date": today,
                "due_date": today + datetime.timedelta(days=60),
            },
            record_in_cashbook=False,
        )
        ts = recalculate_customer_trust_score(self.customer)
        self.assertGreaterEqual(ts.score, 75)
        self.assertEqual(ts.missed_payments_count, 0)

        ts.manual_adjustment = 10
        ts.manual_adjustment_reason = "Long-standing reliable customer"
        ts.save()
        ts = recalculate_customer_trust_score(
            self.customer,
            trigger_event=TrustScoreHistory.TriggerEvent.MANUAL_ADJUSTMENT,
            reason=ts.manual_adjustment_reason,
        )
        self.assertGreaterEqual(ts.score, 85)
        self.assertTrue(TrustScoreHistory.objects.filter(customer=self.customer, trigger_event="MANUAL_ADJUSTMENT").exists())
