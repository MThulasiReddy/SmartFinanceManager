import datetime
from decimal import Decimal
from django.test import TestCase

from apps.customers.models import Customer
from apps.interest.engine import (
    calculate_loan_financial_summary,
    compute_simple_or_compound_interest,
    estimate_loan_returns,
)
from apps.loans.models import Loan
from apps.loans.services import create_loan, update_loan_terms
from apps.payments.services import record_payment


class InterestCalculationEngineTests(TestCase):
    def setUp(self):
        self.customer = Customer.objects.create(full_name="Test Borrower", primary_mobile="9876543210")

    def test_interest_based_loan_monthly_tracking_and_principal_isolation(self):
        """
        Principal: ₹1,00,000, Monthly interest: ₹3,000.
        Paying ₹3,000 interest must NOT reduce ₹1,00,000 principal.
        """
        loan = create_loan(
            validated_data={
                "customer": self.customer,
                "loan_type": Loan.LoanType.INTEREST_BASED,
                "principal_amount": Decimal("100000.00"),
                "monthly_interest_amount": Decimal("3000.00"),
                "loan_start_date": datetime.date(2026, 1, 1),
            },
            record_in_cashbook=False,
        )
        # Month 1 interest due = 3,000
        s1 = calculate_loan_financial_summary(loan, as_of_date=datetime.date(2026, 2, 1))
        self.assertEqual(s1.accrued_interest, Decimal("3000.00"))
        self.assertEqual(s1.outstanding_principal, Decimal("100000.00"))

        # Pay ₹3,000 interest -> principal stays ₹1,00,000
        record_payment(
            customer=self.customer,
            loan=loan,
            payment_date=datetime.date(2026, 2, 1),
            total_amount=Decimal("3000.00"),
            payment_category="INTEREST",
            record_in_cashbook=False,
        )
        s2 = calculate_loan_financial_summary(loan, as_of_date=datetime.date(2026, 2, 1))
        self.assertEqual(s2.outstanding_principal, Decimal("100000.00"))
        self.assertEqual(s2.interest_received, Decimal("3000.00"))
        self.assertEqual(s2.outstanding_interest, Decimal("0.00"))

    def test_finance_loan_no_extra_monthly_or_compound_interest(self):
        """
        Finance Loan: ₹10,000 given, ₹12,000 fixed total repayment -> profit ₹2,000.
        Even after 12 months, total payable remains ₹12,000 (no extra monthly or compound interest).
        """
        loan = create_loan(
            validated_data={
                "customer": self.customer,
                "loan_type": Loan.LoanType.FINANCE,
                "principal_amount": Decimal("10000.00"),
                "total_repayment_amount": Decimal("12000.00"),
                "repayment_schedule": Loan.RepaymentSchedule.WEEKLY,
                "loan_start_date": datetime.date(2025, 1, 1),
            },
            record_in_cashbook=False,
        )
        s = calculate_loan_financial_summary(loan, as_of_date=datetime.date(2026, 1, 1))
        self.assertEqual(s.agreed_interest_amount, Decimal("2000.00"))
        self.assertEqual(s.total_repayment_amount, Decimal("12000.00"))
        self.assertEqual(s.remaining_payable, Decimal("12000.00"))
        self.assertEqual(s.accrued_interest, Decimal("2000.00"))

    def test_add_loan_estimator_both_types(self):
        est_int = estimate_loan_returns(
            loan_type="INTEREST_BASED",
            principal=Decimal("100000.00"),
            monthly_interest_amount=Decimal("3000.00"),
            duration_months=Decimal("6"),
        )
        self.assertEqual(est_int["estimated_interest"], "18000.00")
        self.assertEqual(est_int["total_return"], "118000.00")

        est_fin = estimate_loan_returns(
            loan_type="FINANCE",
            principal=Decimal("10000.00"),
            total_repayment_amount=Decimal("12000.00"),
        )
        self.assertEqual(est_fin["estimated_interest"], "2000.00")
        self.assertEqual(est_fin["total_return"], "12000.00")

    def test_edit_interest_based_loan_preserves_historical_interest(self):
        past_start = datetime.date.today() - datetime.timedelta(days=62)
        loan = create_loan(
            validated_data={
                "customer": self.customer,
                "loan_type": Loan.LoanType.INTEREST_BASED,
                "principal_amount": Decimal("50000.00"),
                "monthly_interest_amount": Decimal("1500.00"),
                "loan_start_date": past_start,
            },
            record_in_cashbook=False,
        )
        before_sum = calculate_loan_financial_summary(loan)
        self.assertGreater(before_sum.accrued_interest, Decimal("0.00"))

        update_loan_terms(
            loan=loan,
            validated_data={"monthly_interest_amount": Decimal("2500.00")},
            change_reason="Revised monthly interest from today onward",
        )
        after_sum = calculate_loan_financial_summary(loan)
        self.assertEqual(after_sum.locked_accrued_interest, before_sum.accrued_interest)
        self.assertEqual(after_sum.accrued_interest, before_sum.accrued_interest)

    def test_leap_year_calendar_month_precision(self):
        feb_leap = compute_simple_or_compound_interest(
            principal=Decimal("50000.00"),
            rate_percent=Decimal("2.00"),
            fixed_amount=None,
            method="MONTHLY_PERCENTAGE",
            interest_period="MONTHLY",
            day_count_convention="CALENDAR_MONTH",
            rounding_mode="ROUND_HALF_UP",
            start_date=datetime.date(2024, 1, 31),
            end_date=datetime.date(2024, 2, 29),
        )
        self.assertEqual(feb_leap, Decimal("1000.00"))

    def test_partial_principal_repayment_recalculates_future_interest_example(self):
        """
        Original principal: ₹20,000, Monthly interest: ₹1,000 (5%), 6 months.
        Month 1 interest: ₹1,000, Month 2 interest: ₹1,000.
        Month 3 principal repayment (effective 2026-03-01): ₹15,000 ->
        remaining principal ₹5,000, future monthly interest ₹250.
        Historical M1-M2 interest stays ₹2,000; Months 3-6 accrue ₹250/mo.
        """
        loan = create_loan(
            validated_data={
                "customer": self.customer,
                "loan_type": Loan.LoanType.INTEREST_BASED,
                "principal_amount": Decimal("20000.00"),
                "interest_rate": Decimal("5.00"),
                "loan_start_date": datetime.date(2026, 1, 1),
                "due_date": datetime.date(2026, 7, 1),
            },
            record_in_cashbook=False,
        )
        self.assertEqual(loan.monthly_interest_amount, Decimal("1000.00"))

        # Month 1 & Month 2 interest payments (must NOT reduce principal)
        record_payment(
            customer=self.customer,
            loan=loan,
            payment_date=datetime.date(2026, 2, 1),
            total_amount=Decimal("1000.00"),
            payment_category="INTEREST",
            record_in_cashbook=False,
        )
        record_payment(
            customer=self.customer,
            loan=loan,
            payment_date=datetime.date(2026, 3, 1),
            total_amount=Decimal("1000.00"),
            payment_category="INTEREST",
            record_in_cashbook=False,
        )
        s_m2 = calculate_loan_financial_summary(loan, as_of_date=datetime.date(2026, 3, 1))
        self.assertEqual(s_m2.outstanding_principal, Decimal("20000.00"))
        self.assertEqual(s_m2.interest_received, Decimal("2000.00"))
        self.assertEqual(s_m2.outstanding_interest, Decimal("0.00"))

        # Month 3 principal repayment of ₹15,000 effective 2026-03-01
        record_payment(
            customer=self.customer,
            loan=loan,
            payment_date=datetime.date(2026, 3, 1),
            total_amount=Decimal("15000.00"),
            payment_category="PRINCIPAL",
            record_in_cashbook=False,
        )
        loan.refresh_from_db()
        self.assertEqual(loan.principal_amount, Decimal("20000.00"))
        self.assertEqual(loan.interest_rate, Decimal("5.0000"))
        self.assertNotEqual(loan.status, Loan.Status.CLOSED)

        # Immediately after principal repayment: pending principal ₹5,000, current monthly interest ₹250
        s_after = calculate_loan_financial_summary(loan, as_of_date=datetime.date(2026, 3, 1))
        self.assertEqual(s_after.original_principal, Decimal("20000.00"))
        self.assertEqual(s_after.outstanding_principal, Decimal("5000.00"))
        self.assertEqual(s_after.original_monthly_interest_amount, Decimal("1000.00"))
        self.assertEqual(s_after.monthly_interest_amount, Decimal("250.00"))
        self.assertEqual(s_after.interest_received, Decimal("2000.00"))
        self.assertEqual(s_after.outstanding_interest, Decimal("0.00"))

        # End of Month 3 (2026-04-01): accrues ₹250 on remaining ₹5,000
        s_m3 = calculate_loan_financial_summary(loan, as_of_date=datetime.date(2026, 4, 1))
        self.assertEqual(s_m3.accrued_interest, Decimal("2250.00"))
        self.assertEqual(s_m3.outstanding_interest, Decimal("250.00"))

        # End of Month 6 (2026-07-01): 2 months @ ₹1,000 + 4 months @ ₹250 = ₹3,000 total interest
        s_m6 = calculate_loan_financial_summary(loan, as_of_date=datetime.date(2026, 7, 1))
        self.assertEqual(s_m6.accrued_interest, Decimal("3000.00"))

        # Multiple partial principal repayments: repay another ₹3,000 on 2026-04-01 -> ₹2,000 left -> ₹100/mo
        record_payment(
            customer=self.customer,
            loan=loan,
            payment_date=datetime.date(2026, 4, 1),
            total_amount=Decimal("3000.00"),
            payment_category="PRINCIPAL",
            record_in_cashbook=False,
        )
        s_m4_start = calculate_loan_financial_summary(loan, as_of_date=datetime.date(2026, 5, 1))
        self.assertEqual(s_m4_start.outstanding_principal, Decimal("2000.00"))
        self.assertEqual(s_m4_start.monthly_interest_amount, Decimal("100.00"))
        self.assertEqual(s_m4_start.accrued_interest, Decimal("2350.00"))  # 2000 + 250 + 100

        # Repay full remaining ₹2,000 principal BEFORE paying ₹350 accrued interest -> loan must remain open!
        record_payment(
            customer=self.customer,
            loan=loan,
            payment_date=datetime.date(2026, 5, 1),
            total_amount=Decimal("2000.00"),
            payment_category="PRINCIPAL",
            record_in_cashbook=False,
        )
        loan.refresh_from_db()
        s_zero_p = calculate_loan_financial_summary(loan, as_of_date=datetime.date(2026, 6, 1))
        self.assertEqual(s_zero_p.outstanding_principal, Decimal("0.00"))
        self.assertEqual(s_zero_p.monthly_interest_amount, Decimal("0.00"))
        self.assertEqual(s_zero_p.accrued_interest, Decimal("2350.00"))
        self.assertEqual(s_zero_p.outstanding_interest, Decimal("350.00"))
        self.assertNotEqual(loan.status, Loan.Status.CLOSED)

    def test_already_due_period_interest_preserved_when_principal_repaid_on_due_date(self):
        """If principal is repaid on Month 3 due date before Month 3 interest is paid, Month 3 stays ₹1,000 due and Month 4 becomes ₹250."""
        loan = create_loan(
            validated_data={
                "customer": self.customer,
                "loan_type": Loan.LoanType.INTEREST_BASED,
                "principal_amount": Decimal("20000.00"),
                "interest_rate": Decimal("5.00"),
                "loan_start_date": datetime.date(2026, 1, 1),
            },
            record_in_cashbook=False,
        )
        record_payment(
            customer=self.customer,
            loan=loan,
            payment_date=datetime.date(2026, 2, 1),
            total_amount=Decimal("1000.00"),
            payment_category="INTEREST",
            record_in_cashbook=False,
        )
        record_payment(
            customer=self.customer,
            loan=loan,
            payment_date=datetime.date(2026, 3, 1),
            total_amount=Decimal("1000.00"),
            payment_category="INTEREST",
            record_in_cashbook=False,
        )
        # Principal repaid on 2026-04-01 (after Month 3 ran at ₹20,000)
        record_payment(
            customer=self.customer,
            loan=loan,
            payment_date=datetime.date(2026, 4, 1),
            total_amount=Decimal("15000.00"),
            payment_category="PRINCIPAL",
            record_in_cashbook=False,
        )
        s_m3 = calculate_loan_financial_summary(loan, as_of_date=datetime.date(2026, 4, 1))
        self.assertEqual(s_m3.outstanding_principal, Decimal("5000.00"))
        self.assertEqual(s_m3.monthly_interest_amount, Decimal("250.00"))
        self.assertEqual(s_m3.accrued_interest, Decimal("3000.00"))
        self.assertEqual(s_m3.outstanding_interest, Decimal("1000.00"))

        s_m4 = calculate_loan_financial_summary(loan, as_of_date=datetime.date(2026, 5, 1))
        self.assertEqual(s_m4.accrued_interest, Decimal("3250.00"))
        self.assertEqual(s_m4.outstanding_interest, Decimal("1250.00"))

    def test_interest_loan_12m_renewal_6m_and_partial_principal_repayment(self):
        """
        Section 8 exact 12-step renewal verification:
        1. Create ₹20,000 Interest-Based Loan with ₹1,000 monthly interest (5%) and 12-month duration.
        2. Record 12 monthly interest payments of ₹1,000 each.
        3. Verify total interest collected is ₹12,000.
        4. Verify outstanding principal remains ₹20,000.
        5. Mark the original agreement as Matured after its maturity date.
        6. Renew the loan for another 6 months.
        7. Verify the same Loan ID & loan_code is retained.
        8. Verify the outstanding principal remains ₹20,000.
        9. Verify the new monthly interest is ₹1,000.
        10. Verify the new maturity date is correct.
        11. Record a ₹5,000 principal repayment.
        12. Verify outstanding principal becomes ₹15,000 and future monthly interest becomes ₹750.
        """
        from apps.interest.engine import add_months
        from apps.loans.services import build_loan_agreement_timeline, refresh_loan_status, renew_interest_based_loan

        # 1. Create 12-month ₹20,000 loan @ 5% (₹1,000/mo)
        start_dt = datetime.date(2025, 1, 1)
        maturity_dt = datetime.date(2026, 1, 1)
        loan = create_loan(
            validated_data={
                "customer": self.customer,
                "loan_type": Loan.LoanType.INTEREST_BASED,
                "principal_amount": Decimal("20000.00"),
                "interest_rate": Decimal("5.00"),
                "loan_start_date": start_dt,
                "due_date": maturity_dt,
            },
            record_in_cashbook=False,
        )
        orig_id = loan.id
        orig_code = loan.loan_code

        # 2. Record first 11 monthly interest payments of ₹1,000 each
        for m in range(1, 12):
            record_payment(
                customer=self.customer,
                loan=loan,
                payment_date=add_months(start_dt, m),
                total_amount=Decimal("1000.00"),
                payment_category="INTEREST",
                record_in_cashbook=False,
            )

        # Check Due Soon window (15 days before maturity, all due interest paid)
        refresh_loan_status(loan, as_of_date=datetime.date(2025, 12, 17))
        loan.refresh_from_db()
        self.assertEqual(loan.status, Loan.Status.DUE_SOON)

        # Pay 12th monthly interest payment of ₹1,000
        record_payment(
            customer=self.customer,
            loan=loan,
            payment_date=add_months(start_dt, 12),
            total_amount=Decimal("1000.00"),
            payment_category="INTEREST",
            record_in_cashbook=False,
        )

        # 3 & 4. Verify interest collected ₹12,000 and outstanding principal ₹20,000
        s_mat = calculate_loan_financial_summary(loan, as_of_date=maturity_dt)
        self.assertEqual(s_mat.interest_received, Decimal("12000.00"))
        self.assertEqual(s_mat.outstanding_principal, Decimal("20000.00"))
        self.assertEqual(s_mat.outstanding_interest, Decimal("0.00"))

        # 5. After maturity date without principal settlement -> becomes Matured, NOT Closed
        refresh_loan_status(loan, as_of_date=datetime.date(2026, 1, 2))
        loan.refresh_from_db()
        self.assertEqual(loan.status, Loan.Status.MATURED)

        # 6. Renew the loan for another 6 months (renewal date 2026-01-02 -> 2026-07-02)
        renewal_dt = datetime.date(2026, 1, 2)
        renewed_loan, renewal_obj, created = renew_interest_based_loan(
            loan=loan,
            renewal_date=renewal_dt,
            extension_months=6,
            notes="Agreed to extend 6 more months at 5%",
            idempotency_key="renew-step6-key",
        )
        self.assertTrue(created)
        # Idempotency check prevents duplicate renewal submission
        _, dup_obj, created_dup = renew_interest_based_loan(
            loan=loan,
            renewal_date=renewal_dt,
            extension_months=6,
            idempotency_key="renew-step6-key",
        )
        self.assertFalse(created_dup)
        self.assertEqual(dup_obj.id, renewal_obj.id)

        # 7, 8, 9, 10. Verify Loan ID preserved, principal ₹20,000, monthly interest ₹1,000, Active & due_date 2026-07-02
        renewed_loan.refresh_from_db()
        self.assertEqual(renewed_loan.id, orig_id)
        self.assertEqual(renewed_loan.loan_code, orig_code)
        self.assertEqual(renewed_loan.due_date, datetime.date(2026, 7, 2))
        self.assertEqual(renewed_loan.original_due_date, maturity_dt)
        self.assertEqual(renewed_loan.status, Loan.Status.ACTIVE)
        self.assertTrue(renewed_loan.is_renewed)
        self.assertEqual(renewed_loan.renewal_count, 1)

        s_ren = calculate_loan_financial_summary(renewed_loan, as_of_date=renewal_dt)
        self.assertEqual(s_ren.outstanding_principal, Decimal("20000.00"))
        self.assertEqual(s_ren.monthly_interest_amount, Decimal("1000.00"))
        self.assertEqual(s_ren.interest_received, Decimal("12000.00"))

        timeline = build_loan_agreement_timeline(renewed_loan, as_of_date=renewal_dt)
        self.assertEqual(len(timeline), 2)
        self.assertEqual(timeline[0]["agreement"], "Original Agreement")
        self.assertEqual(timeline[0]["status"], "Expired")
        self.assertEqual(timeline[1]["agreement"], "Renewal #1")
        self.assertEqual(timeline[1]["monthly_interest"], "1000.00")
        self.assertEqual(timeline[1]["status"], "Active")

        # 11. Record a ₹5,000 principal repayment effective 2026-02-02 (after paying 1st renewal month's ₹1,000)
        record_payment(
            customer=self.customer,
            loan=renewed_loan,
            payment_date=datetime.date(2026, 2, 2),
            total_amount=Decimal("1000.00"),
            payment_category="INTEREST",
            record_in_cashbook=False,
        )
        record_payment(
            customer=self.customer,
            loan=renewed_loan,
            payment_date=datetime.date(2026, 2, 2),
            total_amount=Decimal("5000.00"),
            payment_category="PRINCIPAL",
            record_in_cashbook=False,
        )

        # 12. Verify outstanding principal is ₹15,000 and future monthly interest recalculates to ₹750 (5%)
        s_post = calculate_loan_financial_summary(renewed_loan, as_of_date=datetime.date(2026, 3, 2))
        self.assertEqual(s_post.outstanding_principal, Decimal("15000.00"))
        self.assertEqual(s_post.monthly_interest_amount, Decimal("750.00"))
        self.assertEqual(s_post.interest_received, Decimal("13000.00"))

        # Verify a second renewal with explicit lower rate (4% on ₹15,000 -> ₹600/mo) locks historical interest
        renewed_loan, _, _ = renew_interest_based_loan(
            loan=renewed_loan,
            renewal_date=datetime.date(2026, 7, 2),
            extension_months=12,
            new_interest_rate=Decimal("4.00"),
            notes="Second renewal lowered rate to 4%",
        )
        s_r2 = calculate_loan_financial_summary(renewed_loan, as_of_date=datetime.date(2026, 8, 2))
        self.assertEqual(s_r2.outstanding_principal, Decimal("15000.00"))
        self.assertEqual(s_r2.monthly_interest_amount, Decimal("600.00"))
        self.assertEqual(renewed_loan.renewal_count, 2)
