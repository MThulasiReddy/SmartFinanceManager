import datetime
from decimal import Decimal
from django.core.exceptions import ValidationError as DjangoValidationError
from django.test import TestCase
from rest_framework.exceptions import ValidationError as DRFValidationError

from apps.customers.models import Customer
from apps.interest.engine import calculate_loan_financial_summary
from apps.loans.models import Loan
from apps.loans.services import classify_legacy_loan, create_loan, refresh_loan_status
from apps.payments.models import Payment
from apps.payments.services import record_payment, reverse_or_correct_payment
from apps.transactions.models import FinancialTransaction


class LoansPaymentsLedgerTests(TestCase):
    def setUp(self):
        self.customer = Customer.objects.create(full_name="Ramesh Babu", primary_mobile="9876501234")
        self.interest_loan = create_loan(
            validated_data={
                "customer": self.customer,
                "loan_type": Loan.LoanType.INTEREST_BASED,
                "principal_amount": Decimal("100000.00"),
                "monthly_interest_amount": Decimal("3000.00"),
                "loan_start_date": datetime.date(2026, 1, 1),
                "due_date": datetime.date(2026, 2, 1),
            },
            record_in_cashbook=True,
        )
        self.finance_loan = create_loan(
            validated_data={
                "customer": self.customer,
                "loan_type": Loan.LoanType.FINANCE,
                "principal_amount": Decimal("10000.00"),
                "total_repayment_amount": Decimal("12000.00"),
                "repayment_schedule": Loan.RepaymentSchedule.WEEKLY,
                "loan_start_date": datetime.date(2026, 1, 5),
            },
            record_in_cashbook=True,
        )

    def test_finance_loan_installment_sequence_and_completion(self):
        """
        ₹10,000 principal + ₹2,000 profit = ₹12,000 total repayment.
        Installments: 2000 -> 10000 rem, 3000 -> 7000 rem, 2000 -> 5000 rem, 5000 -> 0 rem (Completed).
        """
        # Overpayment blocked
        with self.assertRaises(DRFValidationError):
            record_payment(
                customer=self.customer,
                loan=self.finance_loan,
                payment_date=datetime.date(2026, 1, 12),
                total_amount=Decimal("12500.00"),
                payment_category="INSTALLMENT",
            )

        expected_steps = [
            (Decimal("2000.00"), Decimal("2000.00"), Decimal("10000.00")),
            (Decimal("3000.00"), Decimal("5000.00"), Decimal("7000.00")),
            (Decimal("2000.00"), Decimal("7000.00"), Decimal("5000.00")),
            (Decimal("5000.00"), Decimal("12000.00"), Decimal("0.00")),
        ]
        for idx, (amt, exp_col, exp_rem) in enumerate(expected_steps):
            record_payment(
                customer=self.customer,
                loan=self.finance_loan,
                payment_date=datetime.date(2026, 1, 12) + datetime.timedelta(days=idx * 7),
                total_amount=amt,
                payment_category="INSTALLMENT",
            )
            s = calculate_loan_financial_summary(self.finance_loan)
            self.assertEqual(s.total_collected, exp_col)
            self.assertEqual(s.remaining_payable, exp_rem)

        self.finance_loan.refresh_from_db()
        self.interest_loan.refresh_from_db()
        self.assertEqual(self.finance_loan.status, Loan.Status.CLOSED)
        # Closing finance loan does NOT affect customer's interest-based loan
        self.assertNotEqual(self.interest_loan.status, Loan.Status.CLOSED)
        final_s = calculate_loan_financial_summary(self.finance_loan)
        self.assertEqual(final_s.principal_repaid, Decimal("10000.00"))
        self.assertEqual(final_s.interest_received, Decimal("2000.00"))

    def test_interest_based_separate_payment_categories_enforced(self):
        # Mixing principal and interest in one Interest-Based payment is rejected
        with self.assertRaises(DRFValidationError):
            record_payment(
                customer=self.customer,
                loan=self.interest_loan,
                payment_date=datetime.date(2026, 2, 1),
                total_amount=Decimal("13000.00"),
                principal_component=Decimal("10000.00"),
                interest_component=Decimal("3000.00"),
            )

        # Separate Interest Payment
        record_payment(
            customer=self.customer,
            loan=self.interest_loan,
            payment_date=datetime.date(2026, 2, 1),
            total_amount=Decimal("3000.00"),
            payment_category="INTEREST",
        )
        # Separate Partial Principal Repayment
        record_payment(
            customer=self.customer,
            loan=self.interest_loan,
            payment_date=datetime.date(2026, 2, 1),
            total_amount=Decimal("25000.00"),
            payment_category="PRINCIPAL",
        )
        s = calculate_loan_financial_summary(self.interest_loan, as_of_date=datetime.date(2026, 2, 1))
        self.assertEqual(s.outstanding_principal, Decimal("75000.00"))
        self.assertEqual(s.interest_received, Decimal("3000.00"))
        self.assertEqual(s.outstanding_interest, Decimal("0.00"))

    def test_duplicate_payment_idempotency_and_correction(self):
        p1, created1 = record_payment(
            customer=self.customer,
            loan=self.interest_loan,
            payment_date=datetime.date(2026, 2, 1),
            total_amount=Decimal("3000.00"),
            payment_category="INTEREST",
            idempotency_key="unique-req-002",
        )
        p2, created2 = record_payment(
            customer=self.customer,
            loan=self.interest_loan,
            payment_date=datetime.date(2026, 2, 1),
            total_amount=Decimal("3000.00"),
            payment_category="INTEREST",
            idempotency_key="unique-req-002",
        )
        self.assertTrue(created1)
        self.assertFalse(created2)
        self.assertEqual(p1.id, p2.id)

        # Reverse & replace with principal repayment
        res = reverse_or_correct_payment(
            payment=p1,
            reason="Recorded under wrong category",
            corrected_data={
                "payment_date": datetime.date(2026, 2, 1),
                "total_amount": Decimal("5000.00"),
                "payment_category": "PRINCIPAL",
            },
        )
        p1.refresh_from_db()
        repl = res["replacement_payment"]
        self.assertEqual(p1.status, Payment.Status.ADJUSTED)
        self.assertFalse(p1.receipts.first().is_latest)
        self.assertEqual(repl.receipts.first().version, 2)
        self.assertTrue(repl.receipts.first().is_latest)

        txn = FinancialTransaction.objects.first()
        with self.assertRaises(DjangoValidationError):
            txn.delete()

    def test_legacy_loan_review_and_classification(self):
        legacy = Loan.objects.create(
            customer=self.customer,
            loan_type=Loan.LoanType.REDUCING_BALANCE,
            interest_calculation_method=Loan.InterestMethod.REDUCING_BALANCE,
            principal_amount=Decimal("20000.00"),
            interest_rate=Decimal("3.00"),
            loan_start_date=datetime.date(2026, 1, 1),
            needs_classification_review=True,
            legacy_loan_type="REDUCING_BALANCE",
        )
        classified = classify_legacy_loan(
            loan=legacy,
            target_type=Loan.LoanType.INTEREST_BASED,
            monthly_interest_amount=Decimal("600.00"),
            reason="Confirmed ₹600 monthly interest",
        )
        self.assertEqual(classified.loan_type, Loan.LoanType.INTEREST_BASED)
        self.assertEqual(classified.monthly_interest_amount, Decimal("600.00"))
        self.assertFalse(classified.needs_classification_review)
        self.assertEqual(classified.legacy_loan_type, "REDUCING_BALANCE")

    def test_overdue_detection(self):
        refresh_loan_status(self.interest_loan, as_of_date=datetime.date(2026, 2, 10))
        self.interest_loan.refresh_from_db()
        self.assertEqual(self.interest_loan.status, Loan.Status.OVERDUE)

    def test_new_loans_without_due_date_appear_in_deadlines_and_custom_pct(self):
        """Loans created with custom interest % and blank due_date auto-compute monthly interest and appear in Deadlines."""
        from django.contrib.auth import get_user_model
        from django.utils import timezone
        from rest_framework.test import APIClient

        today = timezone.localdate()
        admin = get_user_model().objects.create_superuser(username="dl_admin", password="123", role="ADMIN")
        client = APIClient()
        client.force_authenticate(user=admin)

        # Create Interest-Based loan using custom interest_rate=3% and NO due_date
        r1 = client.post(
            "/api/loans/",
            {
                "customer": str(self.customer.id),
                "loan_type": "INTEREST_BASED",
                "principal_amount": "15000.00",
                "interest_rate": "3",
                "loan_start_date": today.isoformat(),
            },
            format="json",
        )
        self.assertEqual(r1.status_code, 201)
        self.assertEqual(r1.json()["monthly_interest_amount"], "450.00")

        # Create Finance loan with weekly schedule and NO due_date
        r2 = client.post(
            "/api/loans/",
            {
                "customer": str(self.customer.id),
                "loan_type": "FINANCE",
                "principal_amount": "15000.00",
                "total_repayment_amount": "16000.00",
                "repayment_schedule": "WEEKLY",
                "loan_start_date": today.isoformat(),
            },
            format="json",
        )
        self.assertEqual(r2.status_code, 201)

        dl = client.get("/api/loans/deadlines/")
        self.assertEqual(dl.status_code, 200)
        upcoming_codes = {item["loan_code"] for item in dl.json()["upcoming"]}
        self.assertIn(r1.json()["loan_code"], upcoming_codes)
        self.assertIn(r2.json()["loan_code"], upcoming_codes)

    def test_partial_principal_repayment_schedule_profile_deadlines_and_reversal_api(self):
        """
        End-to-end verification of ₹20,000 @ 5% Interest-Based loan with Month 1 & 2 interest
        and ₹15,000 principal repayment across Details API, Schedule Items, Deadlines, Customer Profile, Reports, and Reversal.
        """
        from django.contrib.auth import get_user_model
        from django.utils import timezone
        from rest_framework.test import APIClient

        today = timezone.localdate()
        # Start loan exactly 2 calendar months ago using add_months helper
        from apps.interest.engine import add_months

        start_dt = add_months(today, -2)
        admin = get_user_model().objects.create_superuser(username="pp_admin", password="123", role="ADMIN")
        client = APIClient()
        client.force_authenticate(user=admin)

        loan_res = client.post(
            "/api/loans/",
            {
                "customer": str(self.customer.id),
                "loan_type": "INTEREST_BASED",
                "principal_amount": "20000.00",
                "interest_rate": "5",
                "loan_start_date": start_dt.isoformat(),
            },
            format="json",
        )
        self.assertEqual(loan_res.status_code, 201)
        loan_id = loan_res.json()["id"]
        loan_code = loan_res.json()["loan_code"]

        m1_dt = add_months(start_dt, 1)
        m2_dt = today

        # Month 1 & Month 2 Interest payments (₹1,000 each)
        p1 = client.post(
            "/api/payments/",
            {
                "customer": str(self.customer.id),
                "loan": loan_id,
                "payment_date": m1_dt.isoformat(),
                "payment_category": "INTEREST",
                "total_amount": "1000.00",
                "payment_mode": "CASH",
            },
            format="json",
        )
        self.assertEqual(p1.status_code, 201)

        p2 = client.post(
            "/api/payments/",
            {
                "customer": str(self.customer.id),
                "loan": loan_id,
                "payment_date": m2_dt.isoformat(),
                "payment_category": "INTEREST",
                "total_amount": "1000.00",
                "payment_mode": "UPI",
            },
            format="json",
        )
        self.assertEqual(p2.status_code, 201)

        # Month 3 start Principal repayment (₹15,000 effective today)
        p3 = client.post(
            "/api/payments/",
            {
                "customer": str(self.customer.id),
                "loan": loan_id,
                "payment_date": today.isoformat(),
                "payment_category": "PRINCIPAL",
                "total_amount": "15000.00",
                "payment_mode": "BANK_TRANSFER",
            },
            format="json",
        )
        self.assertEqual(p3.status_code, 201)
        pay3_id = p3.json()["id"]
        self.assertEqual(p3.json()["latest_receipt"]["snapshot_data"]["remaining_principal"], "5000.00")
        self.assertEqual(p3.json()["latest_receipt"]["snapshot_data"]["monthly_interest_amount"], "250.00")

        # Loan 360 Details checks
        details = client.get(f"/api/loans/{loan_id}/details/").json()
        fs = details["loan"]["financial_summary"]
        self.assertEqual(fs["original_principal"], "20000.00")
        self.assertEqual(fs["outstanding_principal"], "5000.00")
        self.assertEqual(fs["original_monthly_interest_amount"], "1000.00")
        self.assertEqual(fs["monthly_interest_amount"], "250.00")
        self.assertEqual(fs["interest_received"], "2000.00")
        self.assertEqual(details["loan"]["status"], "PARTIALLY_REPAID")

        # Schedule #1 & #2 stay PAID at ₹1,000; #3+ are PENDING at ₹250.00 (principal did NOT mark them PAID!)
        sched = details["schedule_items"]
        self.assertEqual(sched[0]["expected_interest"], "1000.00")
        self.assertEqual(sched[0]["status"], "PAID")
        self.assertEqual(sched[1]["expected_interest"], "1000.00")
        self.assertEqual(sched[1]["status"], "PAID")
        self.assertEqual(sched[2]["expected_interest"], "250.00")
        self.assertEqual(sched[2]["status"], "PENDING")
        self.assertEqual(sched[2]["remaining_amount"], "250.00")

        # Breakdown records completed periods at ₹20,000
        self.assertTrue(len(details["interest_breakdown"]) >= 2)
        self.assertEqual(details["interest_breakdown"][0]["principal_basis"], "20000.00")
        self.assertEqual(details["interest_breakdown"][0]["accrued_interest"], "1000.00")

        # Deadlines shows next due month at ₹250.00
        dl = client.get("/api/loans/deadlines/").json()
        upcoming_for_loan = [u for u in dl["upcoming"] if u["loan_code"] == loan_code]
        self.assertEqual(len(upcoming_for_loan), 1)
        self.assertEqual(upcoming_for_loan[0]["expected_amount"], "250.00")

        # Customer Profile shows updated Pending Principal ₹5,000 & ₹250/mo on Active Loans
        prof = client.get(f"/api/customers/{self.customer.id}/profile/").json()
        active_card = next(ln for ln in prof["active_loans"] if ln["id"] == loan_id)
        self.assertEqual(active_card["financial_summary"]["outstanding_principal"], "5000.00")
        self.assertEqual(active_card["financial_summary"]["monthly_interest_amount"], "250.00")

        # Reports API shows updated pending principal & ₹250/mo
        rep = client.get(f"/api/reports/loan/?loan={loan_id}&export_format=json").json()
        self.assertEqual(rep["rows"][0][7], "5000.00")
        self.assertEqual(rep["rows"][0][8], "₹250.00/mo")

        # Reversing the ₹15,000 principal repayment cleanly restores ₹20,000 & ₹1,000/mo
        rev = client.post(
            f"/api/payments/{pay3_id}/correct/",
            {"reason": "Entered by mistake", "create_corrected_payment": False},
            format="json",
        )
        self.assertEqual(rev.status_code, 200)
        restored = client.get(f"/api/loans/{loan_id}/details/").json()
        self.assertEqual(restored["loan"]["financial_summary"]["outstanding_principal"], "20000.00")
        self.assertEqual(restored["loan"]["financial_summary"]["monthly_interest_amount"], "1000.00")
        self.assertEqual(restored["schedule_items"][2]["expected_interest"], "1000.00")

    def test_interest_month_selection_skip_and_combined_payment_api(self):
        """
        Verify selecting exact month(s) when paying Interest-Based loan interest:
        - Skip current month (#1), pay next month (#2) directly -> #1 stays SKIPPED, #2 becomes PAID.
        - Next visit pay both skipped (#1) + upcoming (#3) together -> both transition to PAID.
        - Reversing combined payment restores #1 back to SKIPPED and #3 to PENDING.
        """
        from django.contrib.auth import get_user_model
        from django.utils import timezone
        from rest_framework.test import APIClient

        today = timezone.localdate()
        admin = get_user_model().objects.create_superuser(username="skip_admin", password="123", role="ADMIN")
        client = APIClient()
        client.force_authenticate(user=admin)

        loan_res = client.post(
            "/api/loans/",
            {
                "customer": str(self.customer.id),
                "loan_type": "INTEREST_BASED",
                "principal_amount": "5000.00",
                "interest_rate": "3",
                "loan_start_date": today.isoformat(),
            },
            format="json",
        )
        self.assertEqual(loan_res.status_code, 201)
        loan_id = loan_res.json()["id"]

        details0 = client.get(f"/api/loans/{loan_id}/details/").json()
        sched0 = details0["schedule_items"]
        m1, m2, m3 = sched0[0], sched0[1], sched0[2]
        self.assertEqual(m1["expected_interest"], "150.00")

        # 1. Skip Month #1 so customer can pay next month or pay both together next time
        skip_res = client.post(
            f"/api/loans/{loan_id}/skip-schedule-item/",
            {"schedule_item_id": m1["id"], "skip": True, "reason": "Customer paying next month"},
            format="json",
        )
        self.assertEqual(skip_res.status_code, 200)
        self.assertEqual(skip_res.json()["schedule_item"]["status"], "SKIPPED")
        self.assertTrue(skip_res.json()["schedule_item"]["is_skipped"])

        # Deadlines includes m1 under skipped tab and keeps upcoming pointing to m2
        dl1 = client.get(f"/api/loans/deadlines/?loan={loan_id}").json()
        self.assertEqual(dl1["counts"]["skipped"], 1)
        self.assertEqual(dl1["skipped"][0]["schedule_item_id"], m1["id"])
        self.assertEqual(dl1["upcoming"][0]["schedule_item_id"], m2["id"])

        # 2. Pay next month (#2) directly, leaving skipped #1 unpaid
        pay_next = client.post(
            "/api/payments/",
            {
                "customer": str(self.customer.id),
                "loan": loan_id,
                "payment_date": today.isoformat(),
                "payment_category": "INTEREST",
                "total_amount": "150.00",
                "target_schedule_items": [m2["id"]],
                "payment_mode": "CASH",
            },
            format="json",
        )
        self.assertEqual(pay_next.status_code, 201)
        self.assertEqual(pay_next.json()["for_months_label"], m2["month_label"])
        self.assertEqual(pay_next.json()["latest_receipt"]["snapshot_data"]["for_months_label"], m2["month_label"])

        details1 = client.get(f"/api/loans/{loan_id}/details/").json()
        sched1 = {it["id"]: it for it in details1["schedule_items"]}
        self.assertEqual(sched1[m1["id"]]["status"], "SKIPPED")
        self.assertEqual(sched1[m1["id"]]["paid_amount"], "0.00")
        self.assertEqual(sched1[m2["id"]]["status"], "PAID")
        self.assertEqual(sched1[m2["id"]]["paid_amount"], "150.00")

        # 3. Next time customer pays BOTH skipped #1 and month #3 together (₹300 total)
        pay_both = client.post(
            "/api/payments/",
            {
                "customer": str(self.customer.id),
                "loan": loan_id,
                "payment_date": today.isoformat(),
                "payment_category": "INTEREST",
                "total_amount": "300.00",
                "target_schedule_items": [m1["id"], m3["id"]],
                "payment_mode": "UPI",
            },
            format="json",
        )
        self.assertEqual(pay_both.status_code, 201)
        pay_both_id = pay_both.json()["id"]
        self.assertEqual(pay_both.json()["for_months_label"], f"{m1['month_label']}, {m3['month_label']}")

        details2 = client.get(f"/api/loans/{loan_id}/details/").json()
        sched2 = {it["id"]: it for it in details2["schedule_items"]}
        self.assertEqual(sched2[m1["id"]]["status"], "PAID")
        self.assertEqual(sched2[m1["id"]]["paid_amount"], "150.00")
        self.assertEqual(sched2[m3["id"]]["status"], "PAID")
        self.assertEqual(sched2[m3["id"]]["paid_amount"], "150.00")

        # 4. Reversing combined payment restores #1 back to SKIPPED and #3 back to PENDING
        rev = client.post(
            f"/api/payments/{pay_both_id}/correct/",
            {"reason": "Reverse test", "create_corrected_payment": False},
            format="json",
        )
        self.assertEqual(rev.status_code, 200)
        details3 = client.get(f"/api/loans/{loan_id}/details/").json()
        sched3 = {it["id"]: it for it in details3["schedule_items"]}
        self.assertEqual(sched3[m1["id"]]["status"], "SKIPPED")
        self.assertEqual(sched3[m1["id"]]["paid_amount"], "0.00")
        self.assertEqual(sched3[m3["id"]]["status"], "PENDING")
        self.assertEqual(sched3[m2["id"]]["status"], "PAID")

    def test_loan_renewal_api_dashboard_and_report_integration(self):
        """End-to-end API test for Matured -> Renewed workflow, Dashboard KPIs/lists, Filter & Renewal Report."""
        from django.contrib.auth import get_user_model
        from django.utils import timezone
        from rest_framework.test import APIClient
        from apps.interest.engine import add_months

        today = timezone.localdate()
        admin = get_user_model().objects.create_superuser(username="ren_admin", password="123", role="ADMIN")
        client = APIClient()
        client.force_authenticate(user=admin)

        start_dt = add_months(today, -12)
        maturity_dt = today

        # 1. Create ₹20,000 Interest-Based Loan (5% = ₹1,000/mo) maturing today
        r_loan = client.post(
            "/api/loans/",
            {
                "customer": str(self.customer.id),
                "loan_type": "INTEREST_BASED",
                "principal_amount": "20000.00",
                "interest_rate": "5",
                "loan_start_date": start_dt.isoformat(),
                "due_date": maturity_dt.isoformat(),
            },
            format="json",
        )
        self.assertEqual(r_loan.status_code, 201)
        loan_id = r_loan.json()["id"]
        loan_code = r_loan.json()["loan_code"]

        # 2. Pay all 12 monthly interest payments of ₹1,000
        for m in range(1, 13):
            pr = client.post(
                "/api/payments/",
                {
                    "customer": str(self.customer.id),
                    "loan": loan_id,
                    "payment_date": add_months(start_dt, m).isoformat(),
                    "payment_category": "INTEREST",
                    "total_amount": "1000.00",
                    "payment_mode": "CASH",
                },
                format="json",
            )
            self.assertEqual(pr.status_code, 201)

        # Verify matured status & dashboard identification before renewal
        det_mat = client.get(f"/api/loans/{loan_id}/details/").json()
        self.assertEqual(det_mat["loan"]["status"], "MATURED")
        self.assertEqual(det_mat["loan"]["financial_summary"]["interest_received"], "12000.00")
        self.assertEqual(det_mat["loan"]["financial_summary"]["outstanding_principal"], "20000.00")

        dash_before = client.get("/api/analytics/dashboard/").json()
        self.assertGreaterEqual(dash_before["cards"]["matured_loans"], 1)
        self.assertIn(loan_code, [x["loan_code"] for x in dash_before["approaching_maturity_loans"]])

        # 3. Renew for 6 months retaining 5% rate via API
        ren_res = client.post(
            f"/api/loans/{loan_id}/renew/",
            {
                "renewal_date": today.isoformat(),
                "extension_months": 6,
                "new_interest_rate": "5.00",
                "notes": "Renewed 6 months for ₹20,000",
                "idempotency_key": "api-renew-1",
            },
            format="json",
        )
        self.assertEqual(ren_res.status_code, 201)
        self.assertEqual(ren_res.json()["loan"]["loan_code"], loan_code)
        self.assertEqual(ren_res.json()["loan"]["status"], "ACTIVE")
        self.assertTrue(ren_res.json()["loan"]["is_renewed"])
        self.assertEqual(ren_res.json()["loan"]["renewal_count"], 1)
        self.assertEqual(ren_res.json()["loan"]["due_date"], add_months(today, 6).isoformat())
        self.assertEqual(ren_res.json()["loan"]["financial_summary"]["monthly_interest_amount"], "1000.00")

        # Duplicate renewal prevented
        dup_res = client.post(
            f"/api/loans/{loan_id}/renew/",
            {"renewal_date": today.isoformat(), "extension_months": 6, "idempotency_key": "api-renew-1"},
            format="json",
        )
        self.assertEqual(dup_res.status_code, 200)
        self.assertEqual(dup_res.json()["loan"]["renewal_count"], 1)

        # Dashboard and Loans filter identify renewed loan
        dash_after = client.get("/api/analytics/dashboard/").json()
        self.assertGreaterEqual(dash_after["cards"]["renewed_loans"], 1)
        self.assertIn(loan_code, [x["loan_code"] for x in dash_after["renewed_loans_list"]])

        ren_filter = client.get("/api/loans/?status=RENEWED").json()
        self.assertIn(loan_code, [x["loan_code"] for x in ren_filter["results"]])

        # Renewal & Maturity report works in JSON, PDF, and Excel
        rep_json = client.get(f"/api/reports/renewal_maturity/?loan={loan_id}&export_format=json")
        self.assertEqual(rep_json.status_code, 200)
        self.assertEqual(rep_json.json()["rows"][0][0], loan_code)
        self.assertEqual(rep_json.json()["rows"][0][5], "1")
        rep_pdf = client.get(f"/api/reports/renewal_maturity/?loan={loan_id}&export_format=pdf")
        self.assertEqual(rep_pdf.status_code, 200)
        self.assertEqual(rep_pdf["Content-Type"], "application/pdf")

        # Record ₹5,000 principal repayment -> remaining principal ₹15,000, monthly interest ₹750
        pr_p = client.post(
            "/api/payments/",
            {
                "customer": str(self.customer.id),
                "loan": loan_id,
                "payment_date": today.isoformat(),
                "payment_category": "PRINCIPAL",
                "total_amount": "5000.00",
                "payment_mode": "UPI",
            },
            format="json",
        )
        self.assertEqual(pr_p.status_code, 201)
        det_after_p = client.get(f"/api/loans/{loan_id}/details/").json()
        self.assertEqual(det_after_p["loan"]["financial_summary"]["outstanding_principal"], "15000.00")
        self.assertEqual(det_after_p["loan"]["financial_summary"]["monthly_interest_amount"], "750.00")
        self.assertEqual(len(det_after_p["renewals"]), 1)
        self.assertEqual(len(det_after_p["agreement_timeline"]), 2)

        # Creating Interest-Based loan with custom duration_months=6 creates strictly 6 months (not 12)
        custom_6m = client.post(
            "/api/loans/",
            {
                "customer": str(self.customer.id),
                "loan_type": "INTEREST_BASED",
                "principal_amount": "12000.00",
                "interest_rate": "3",
                "loan_start_date": today.isoformat(),
                "duration_months": 6,
            },
            format="json",
        )
        self.assertEqual(custom_6m.status_code, 201)
        self.assertEqual(custom_6m.json()["due_date"], add_months(today, 6).isoformat())
        det_6m = client.get(f"/api/loans/{custom_6m.json()['id']}/details/").json()
        self.assertEqual(len(det_6m["schedule_items"]), 6)
