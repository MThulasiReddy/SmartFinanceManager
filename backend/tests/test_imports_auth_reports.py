import os
import datetime
from io import StringIO
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.superuser import ensure_initial_superuser

from apps.imports.analyzer import analyze_excel_batch
from apps.imports.importer import execute_confirmed_import
from apps.imports.models import ImportBatch, ImportRow
from apps.loans.models import Loan
from apps.loans.services import create_loan
from apps.payments.services import record_payment

User = get_user_model()


class AuthImportsReportsTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_multi_admin_simple_passwords_and_no_one_time_setup(self):
        # One-time setup endpoints removed
        self.assertEqual(self.client.get("/api/auth/setup-status/").status_code, 404)
        self.assertEqual(self.client.post("/api/auth/initial-setup/", {}, format="json").status_code, 404)

        # Create multiple admins with simple passwords via CLI & API
        call_command("setup_admin", username="admin1", password="123", full_name="Owner One")
        call_command("setup_admin", username="admin2", password="abc", full_name="Owner Two")

        login1 = self.client.post("/api/auth/login/", {"username": "admin1", "password": "123"}, format="json")
        self.assertEqual(login1.status_code, 200)
        token1 = login1.json()["access"]

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token1}")
        create_admin3 = self.client.post(
            "/api/auth/staff/",
            {"username": "admin3", "full_name": "Owner Three", "role": "ADMIN", "password": "pass"},
            format="json",
        )
        self.assertEqual(create_admin3.status_code, 201)

        login3 = self.client.post("/api/auth/login/", {"username": "admin3", "password": "pass"}, format="json")
        self.assertEqual(login3.status_code, 200)
        self.assertEqual(login3.json()["user"]["role"], "ADMIN")

    def test_customer_creation_with_mobile_password_and_strict_portal_isolation(self):
        admin = User.objects.create_superuser(username="boss", password="111", role="ADMIN")
        self.client.force_authenticate(user=admin)

        # Admin creates Customer A and Customer B with simple passwords
        res_a = self.client.post(
            "/api/customers/",
            {"full_name": "Customer A", "primary_mobile": "9876543210", "portal_password": "11"},
            format="json",
        )
        self.assertEqual(res_a.status_code, 201)
        cust_a_id = res_a.json()["id"]

        res_b = self.client.post(
            "/api/customers/",
            {"full_name": "Customer B", "primary_mobile": "9876543211", "portal_password": "22"},
            format="json",
        )
        self.assertEqual(res_b.status_code, 201)
        cust_b_id = res_b.json()["id"]

        from apps.customers.models import Customer

        cust_a = Customer.objects.get(pk=cust_a_id)
        cust_b = Customer.objects.get(pk=cust_b_id)

        loan_a = create_loan(
            validated_data={
                "customer": cust_a,
                "loan_type": Loan.LoanType.INTEREST_BASED,
                "principal_amount": Decimal("25000.00"),
                "monthly_interest_amount": Decimal("500.00"),
                "loan_start_date": datetime.date(2026, 11, 1),
                "due_date": datetime.date(2026, 12, 1),
            },
            record_in_cashbook=False,
        )
        loan_b = create_loan(
            validated_data={
                "customer": cust_b,
                "loan_type": Loan.LoanType.FINANCE,
                "principal_amount": Decimal("99000.00"),
                "total_repayment_amount": Decimal("110000.00"),
                "loan_start_date": datetime.date(2026, 11, 1),
            },
            record_in_cashbook=False,
        )
        pay_a, _ = record_payment(
            customer=cust_a,
            loan=loan_a,
            payment_date=datetime.date(2026, 12, 1),
            total_amount=Decimal("500.00"),
            payment_category="INTEREST",
            record_in_cashbook=False,
        )
        pay_b, _ = record_payment(
            customer=cust_b,
            loan=loan_b,
            payment_date=datetime.date(2026, 12, 1),
            total_amount=Decimal("1000.00"),
            payment_category="INSTALLMENT",
            record_in_cashbook=False,
        )

        # Customer A logs in with mobile & simple password
        cust_client = APIClient()
        login_a = cust_client.post("/api/auth/login/", {"username": "9876543210", "password": "11"}, format="json")
        self.assertEqual(login_a.status_code, 200)
        self.assertEqual(login_a.json()["user"]["role"], "CUSTOMER")
        cust_client.credentials(HTTP_AUTHORIZATION=f"Bearer {login_a.json()['access']}")

        # Customer A sees ONLY own dues & profile
        portal_resp = cust_client.get("/api/portal/me/")
        self.assertEqual(portal_resp.status_code, 200)
        portal_data = portal_resp.json()
        self.assertEqual(portal_data["customer"]["id"], str(cust_a.id))
        self.assertEqual(len(portal_data["active_loans"]), 1)
        self.assertEqual(portal_data["active_loans"][0]["loan_code"], loan_a.loan_code)
        self.assertEqual(portal_data["summary"]["outstanding_principal"], "25000.00")

        # Customer A can download own receipt PDF and use rough interest calculator
        own_pdf = cust_client.get(f"/api/portal/receipts/{pay_a.id}/pdf/")
        self.assertEqual(own_pdf.status_code, 200)
        self.assertTrue(own_pdf.content.startswith(b"%PDF"))

        calc_resp = cust_client.post(
            "/api/interest/preview/",
            {
                "loan_type": "INTEREST_BASED",
                "principal": "50000.00",
                "monthly_interest_amount": "1000.00",
                "duration_months": "1",
            },
            format="json",
        )
        self.assertEqual(calc_resp.status_code, 200)
        self.assertEqual(calc_resp.json()["calculated_interest"], "1000.00")

        # Customer A CANNOT view Customer B's receipt or any admin/business endpoint
        self.assertEqual(cust_client.get(f"/api/portal/receipts/{pay_b.id}/pdf/").status_code, 404)
        for admin_ep in (
            "/api/customers/",
            "/api/loans/",
            "/api/payments/",
            "/api/transactions/",
            "/api/cashbook/summary/",
            "/api/analytics/dashboard/",
            "/api/reports/customer/",
            "/api/audit-logs/",
        ):
            self.assertEqual(cust_client.get(admin_ep).status_code, 403, f"Expected 403 on {admin_ep}")

        # Customer A can change password to another simple password
        ch_pwd = cust_client.post(
            "/api/auth/change-password/",
            {"current_password": "11", "new_password": "99", "confirm_password": "99"},
            format="json",
        )
        self.assertEqual(ch_pwd.status_code, 200)
        self.assertEqual(
            APIClient().post("/api/auth/login/", {"username": "9876543210", "password": "99"}, format="json").status_code,
            200,
        )

    def test_book1_excel_analysis_detects_real_anomalies_and_imports_confirmed_subset(self):
        ref_path = Path(settings.BASE_DIR).parent / "reference-data" / "Book1.xlsx"
        if not ref_path.exists():
            self.skipTest("Book1.xlsx not present")

        admin = User.objects.create_superuser(username="admin_imp", password="123", role="ADMIN")
        batch = ImportBatch.objects.create(
            file_name="Book1.xlsx",
            stored_file_path="reference/Book1.xlsx",
            uploaded_by=admin,
        )
        analyze_excel_batch(batch, ref_path.read_bytes())

        self.assertEqual(batch.sheet_count, 46)
        self.assertGreater(batch.needs_review_count, 0)

        jakir_row = ImportRow.objects.filter(batch=batch, sheet_name="Jakir", row_number=18).first()
        self.assertIsNotNone(jakir_row)
        self.assertEqual(jakir_row.raw_date_text, "18/20-1-2026")
        self.assertIn("INVALID_DATE", jakir_row.flags)
        self.assertEqual(jakir_row.review_status, ImportRow.ReviewStatus.NEEDS_REVIEW)

        ammulu_total = ImportRow.objects.filter(batch=batch, sheet_name="Ammulu", row_number=36).first()
        self.assertIsNotNone(ammulu_total)
        self.assertEqual(ammulu_total.final_classification, ImportRow.Classification.SUMMARY_ROW)
        self.assertIn("SUMMARY_ROW_DETECTED", ammulu_total.flags)

        salma_sheet = batch.sheets.get(sheet_name="s  salma")
        self.assertIn("INVALID_MOBILE_FORMAT", salma_sheet.warnings)

        from rest_framework.exceptions import ValidationError

        with self.assertRaises(ValidationError):
            execute_confirmed_import(batch=batch, skip_unresolved=False, user=admin)

        summary = execute_confirmed_import(batch=batch, skip_unresolved=True, user=admin)
        self.assertGreater(summary["customers_created"], 0)
        self.assertGreater(summary["loans_created"], 0)

    def test_reports_pdf_and_excel_generation(self):
        admin = User.objects.create_superuser(username="admin_rep", password="123", role="ADMIN")
        self.client.force_authenticate(user=admin)

        for rtype in ("customer", "loan", "interest_collection", "finance_repayment", "daily_cashbook", "trust_score"):
            resp_json = self.client.get(f"/api/reports/{rtype}/")
            self.assertEqual(resp_json.status_code, 200)
            resp_xlsx = self.client.get(f"/api/reports/{rtype}/?export_format=xlsx")
            self.assertEqual(resp_xlsx.status_code, 200)
            self.assertGreater(len(resp_xlsx.content), 100)
            resp_pdf = self.client.get(f"/api/reports/{rtype}/?export_format=pdf")
            self.assertEqual(resp_pdf.status_code, 200)
            self.assertTrue(resp_pdf.content.startswith(b"%PDF"))

    def test_ensure_superuser_idempotent_bootstrap(self):
        # 1. Skips gracefully when no superuser exists and env vars are missing
        with patch.dict(os.environ, {}, clear=True):
            res_missing = ensure_initial_superuser()
        self.assertEqual(res_missing.status, "skipped_missing_env")
        self.assertFalse(User.objects.filter(is_superuser=True).exists())

        # 2. Creates superuser from DJANGO_SUPERUSER_* env vars when none exists
        out = StringIO()
        with patch.dict(
            os.environ,
            {
                "DJANGO_SUPERUSER_USERNAME": "renderowner",
                "DJANGO_SUPERUSER_PASSWORD": "123",
                "DJANGO_SUPERUSER_EMAIL": "owner@example.com",
            },
            clear=True,
        ):
            call_command("ensure_superuser", stdout=out)
        self.assertIn("renderowner", out.getvalue())
        created = User.objects.get(username="renderowner")
        self.assertTrue(created.is_superuser)
        self.assertTrue(created.is_staff)
        self.assertEqual(created.role, User.Role.ADMIN)

        # Created superuser can log in via API
        login_res = self.client.post(
            "/api/auth/login/",
            {"username": "renderowner", "password": "123"},
            format="json",
        )
        self.assertEqual(login_res.status_code, 200)

        # 3. Skips if any superuser already exists (even if different env username is provided)
        with patch.dict(
            os.environ,
            {
                "DJANGO_SUPERUSER_USERNAME": "another_admin",
                "DJANGO_SUPERUSER_PASSWORD": "456",
            },
            clear=True,
        ):
            res_exists = ensure_initial_superuser()
        self.assertEqual(res_exists.status, "skipped_exists")
        self.assertFalse(User.objects.filter(username="another_admin").exists())

        # 4. Supports INITIAL_ADMIN_* fallback when no superuser exists
        User.objects.filter(is_superuser=True).delete()
        with patch.dict(
            os.environ,
            {
                "INITIAL_ADMIN_USERNAME": "fallback_admin",
                "INITIAL_ADMIN_PASSWORD": "789",
            },
            clear=True,
        ):
            res_fallback = ensure_initial_superuser()
        self.assertEqual(res_fallback.status, "created")
        self.assertTrue(User.objects.filter(username="fallback_admin", is_superuser=True).exists())

    def test_superuser_complete_access_users_loans_payments_cashbook_and_customers(self):
        from apps.cashbook.models import CashbookEntry
        from apps.customers.models import Customer
        from apps.payments.models import Payment
        from apps.transactions.models import FinancialTransaction

        super_user = User.objects.create_superuser(username="rootowner", password="123", role="ADMIN")
        staff_user = User.objects.create_user(username="staff1", password="123", role="STAFF")

        self.client.force_authenticate(user=super_user)
        me_res = self.client.get("/api/auth/me/")
        self.assertEqual(me_res.status_code, 200)
        self.assertTrue(me_res.json()["is_superuser"])

        # 1. Superuser can create Admins/Staff/Users, modify & delete them
        new_admin = self.client.post(
            "/api/auth/staff/",
            {"username": "admin_sub", "full_name": "Sub Admin", "role": "ADMIN", "password": "456", "is_superuser": False},
            format="json",
        )
        self.assertEqual(new_admin.status_code, 201)
        sub_admin_id = new_admin.json()["id"]
        self.assertFalse(new_admin.json()["is_superuser"])

        patch_admin = self.client.patch(
            f"/api/auth/staff/{sub_admin_id}/",
            {"full_name": "Updated Admin", "is_active": False},
            format="json",
        )
        self.assertEqual(patch_admin.status_code, 200)
        self.assertFalse(patch_admin.json()["is_active"])

        all_users_res = self.client.get("/api/auth/staff/?all_users=true")
        self.assertEqual(all_users_res.status_code, 200)

        # Create customer with portal login and a loan + payment + reversal
        cust = Customer.objects.create(full_name="Super Test Cust", primary_mobile="9876500001")
        loan_res = self.client.post(
            "/api/loans/",
            {
                "customer": str(cust.id),
                "loan_type": "INTEREST_BASED",
                "principal_amount": "10000.00",
                "interest_rate": "5.00",
                "monthly_interest_amount": "500.00",
                "loan_start_date": "2026-01-01",
                "duration_months": 6,
            },
            format="json",
        )
        self.assertEqual(loan_res.status_code, 201)
        loan_id = loan_res.json()["id"]

        pay_res = self.client.post(
            "/api/payments/",
            {
                "customer": str(cust.id),
                "loan": loan_id,
                "payment_date": "2026-02-01",
                "total_amount": "500.00",
                "payment_category": "INTEREST",
                "payment_mode": "CASH",
            },
            format="json",
        )
        self.assertEqual(pay_res.status_code, 201)
        payment_id = pay_res.json()["id"]

        # 2. Non-superuser cannot delete loan or modify core principal/closed loan
        non_super_admin = User.objects.get(id=sub_admin_id)
        non_super_admin.is_active = True
        non_super_admin.save()
        self.client.force_authenticate(user=non_super_admin)
        self.assertEqual(self.client.delete(f"/api/loans/{loan_id}/").status_code, 403)
        self.assertEqual(
            self.client.patch(f"/api/loans/{loan_id}/", {"principal_amount": "20000.00", "change_reason": "test"}, format="json").status_code,
            403,
        )
        self.assertEqual(self.client.delete(f"/api/payments/{payment_id}/").status_code, 403)
        self.assertEqual(self.client.delete(f"/api/customers/{cust.id}/").status_code, 405)

        # Staff also stays read-only
        self.client.force_authenticate(user=staff_user)
        self.assertEqual(self.client.delete(f"/api/loans/{loan_id}/").status_code, 403)

        # 3. Superuser can modify closed loans, edit principal, edit/delete payments, cashbook, delete loans & customers
        self.client.force_authenticate(user=super_user)
        close_res = self.client.post(f"/api/loans/{loan_id}/close/", {"force_waive_remaining": True}, format="json")
        self.assertEqual(close_res.status_code, 200)

        edit_closed_loan = self.client.patch(
            f"/api/loans/{loan_id}/",
            {"principal_amount": "12000.00", "status": "ACTIVE"},
            format="json",
        )
        self.assertEqual(edit_closed_loan.status_code, 200)
        self.assertEqual(edit_closed_loan.json()["principal_amount"], "12000.00")
        self.assertEqual(
            CashbookEntry.objects.filter(loan_id=loan_id, entry_type="LOAN_DISBURSEMENT").first().amount,
            Decimal("12000.00"),
        )

        # Edit & delete payment directly
        edit_pay = self.client.patch(
            f"/api/payments/{payment_id}/",
            {"total_amount": "600.00"},
            format="json",
        )
        self.assertEqual(edit_pay.status_code, 200)
        self.assertEqual(edit_pay.json()["total_amount"], "600.00")

        # Reverse payment then delete loan to verify protected self-FK cleanup works
        rev_res = self.client.post(
            f"/api/payments/{payment_id}/correct/",
            {"reason": "Reverse test", "create_corrected_payment": True, "total_amount": "550.00", "payment_category": "INTEREST"},
            format="json",
        )
        self.assertEqual(rev_res.status_code, 200)

        del_loan = self.client.delete(f"/api/loans/{loan_id}/")
        self.assertEqual(del_loan.status_code, 200)
        self.assertFalse(Loan.objects.filter(id=loan_id).exists())
        self.assertFalse(Payment.objects.filter(loan_id=loan_id).exists())
        self.assertFalse(FinancialTransaction.objects.filter(loan_id=loan_id).exists())

        # Manual cashbook edit & delete
        cb = self.client.post(
            "/api/cashbook/",
            {"entry_date": "2026-02-05", "entry_type": "OPENING_BALANCE", "amount": "5000.00", "payment_mode": "CASH", "description": "Drawer"},
            format="json",
        )
        self.assertEqual(cb.status_code, 201)
        cb_id = cb.json()["id"]
        self.assertEqual(self.client.patch(f"/api/cashbook/{cb_id}/", {"amount": "7500.00"}, format="json").status_code, 200)
        self.assertEqual(self.client.delete(f"/api/cashbook/{cb_id}/").status_code, 200)
        self.assertFalse(CashbookEntry.objects.filter(id=cb_id).exists())

        # Delete user and customer cleanly
        self.assertEqual(self.client.delete(f"/api/auth/staff/{sub_admin_id}/").status_code, 200)
        self.assertEqual(self.client.delete(f"/api/auth/staff/{super_user.id}/").status_code, 400)
        self.assertEqual(self.client.delete(f"/api/customers/{cust.id}/").status_code, 200)
        self.assertFalse(Customer.objects.filter(id=cust.id).exists())

    def test_django_admin_created_customer_and_admin_authentication_and_portal(self):
        from django.contrib.auth import authenticate
        from django.test import Client
        from apps.customers.models import Customer
        from apps.loans.models import Loan

        admin_user = User.objects.create_superuser(username="root", password="admin_secret_pw", role="ADMIN")
        django_client = Client()
        django_client.force_login(admin_user)

        # Create customer user exactly via Django Admin (username='testuser', phone='9392122345', role='CUSTOMER')
        add_resp = django_client.post(
            "/admin/accounts/user/add/",
            {
                "username": "testuser",
                "usable_password": "true",
                "password1": "cust_secret_99",
                "password2": "cust_secret_99",
                "role": "CUSTOMER",
                "full_name": "test useru",
                "phone_number": "9392122345",
                "email": "",
                "is_superuser": "",
                "is_staff": "",
            },
        )
        self.assertEqual(add_resp.status_code, 302)
        testuser = User.objects.get(username="testuser")
        self.assertTrue(testuser.password.startswith("pbkdf2_"))
        self.assertNotIn("cust_secret_99", testuser.password)
        self.assertTrue(testuser.check_password("cust_secret_99"))
        self.assertTrue(testuser.is_active)
        self.assertFalse(testuser.is_staff)
        self.assertFalse(testuser.is_superuser)

        # Verify Django authenticate() directly handles both username and mobile number
        self.assertEqual(authenticate(username="testuser", password="cust_secret_99"), testuser)
        self.assertEqual(authenticate(username="9392122345", password="cust_secret_99"), testuser)
        self.assertEqual(authenticate(username="+91 9392122345", password="cust_secret_99"), testuser)
        self.assertEqual(authenticate(username="TestUser", password="cust_secret_99"), testuser)
        self.assertEqual(authenticate(username="root", password="admin_secret_pw"), admin_user)
        self.assertIsNone(authenticate(username="9392122345", password="wrong_password"))

        # Verify API login logs safely without exposing password/tokens, and accepts mobile + Django username
        with self.assertLogs("smm.auth", level="INFO") as logs:
            login_mobile = self.client.post(
                "/api/auth/login/",
                {"username": "9392122345 ", "password": "cust_secret_99"},
                format="json",
            )
            login_django_username = self.client.post(
                "/api/auth/login/",
                {"username": "testuser", "password": "cust_secret_99"},
                format="json",
            )
            login_formatted = self.client.post(
                "/api/auth/login/",
                {"username": "+919392122345", "password": "cust_secret_99"},
                format="json",
            )
            login_admin = self.client.post(
                "/api/auth/login/",
                {"username": "root", "password": "admin_secret_pw"},
                format="json",
            )
            login_bad = self.client.post(
                "/api/auth/login/",
                {"username": "9392122345", "password": "bad_password"},
                format="json",
            )
        joined_logs = "\n".join(logs.output)
        self.assertNotIn("cust_secret_99", joined_logs)
        self.assertNotIn("admin_secret_pw", joined_logs)
        self.assertNotIn("bad_password", joined_logs)
        self.assertNotIn("eyJ", joined_logs)

        self.assertEqual(login_mobile.status_code, 200)
        self.assertEqual(login_mobile.json()["user"]["username"], "testuser")
        self.assertEqual(login_mobile.json()["user"]["role"], "CUSTOMER")
        self.assertEqual(login_django_username.status_code, 200)
        self.assertEqual(login_formatted.status_code, 200)
        self.assertEqual(login_admin.status_code, 200)
        self.assertTrue(login_admin.json()["user"]["is_superuser"])
        self.assertEqual(login_bad.status_code, 401)
        self.assertEqual(login_bad.json()["detail"], "Invalid credentials.")

        # Portal works cleanly even before linking a Customer row
        cust_api = APIClient()
        cust_api.credentials(HTTP_AUTHORIZATION=f"Bearer {login_mobile.json()['access']}")
        portal_unlinked = cust_api.get("/api/portal/me/")
        self.assertEqual(portal_unlinked.status_code, 200)
        self.assertFalse(portal_unlinked.json()["has_linked_customer"])

        # When an unlinked Customer record exists with matching mobile 9392122345, portal resolves it read-only
        cust_row = Customer.objects.create(full_name="Test Borrower", primary_mobile="9392122345")
        create_loan(
            validated_data={
                "customer": cust_row,
                "loan_type": Loan.LoanType.INTEREST_BASED,
                "principal_amount": Decimal("5000.00"),
                "interest_rate": Decimal("3.00"),
                "monthly_interest_amount": Decimal("150.00"),
                "loan_start_date": datetime.date(2026, 2, 1),
            },
            user=admin_user,
        )
        portal_matched = cust_api.get("/api/portal/me/")
        self.assertEqual(portal_matched.status_code, 200)
        self.assertTrue(portal_matched.json()["has_linked_customer"])
        self.assertEqual(portal_matched.json()["customer"]["id"], str(cust_row.id))
        self.assertEqual(portal_matched.json()["summary"]["outstanding_principal"], "5000.00")

        # Existing Customer DB row remains unmodified (user stays None)
        cust_row.refresh_from_db()
        self.assertIsNone(cust_row.user)

        # Root-level compatibility path (if VITE_API_BASE_URL omits /api) works identically
        from django.urls import reverse

        self.assertEqual(reverse("auth-login"), "/api/auth/login/")
        compat_login = self.client.post(
            "/auth/login/",
            {"username": "9392122345", "password": "cust_secret_99"},
            format="json",
        )
        self.assertEqual(compat_login.status_code, 200)
        compat_client = APIClient()
        compat_client.credentials(HTTP_AUTHORIZATION=f"Bearer {compat_login.json()['access']}")
        self.assertEqual(compat_client.get("/portal/me/").status_code, 200)

        # Inactive customer user is blocked cleanly
        testuser.is_active = False
        testuser.save(update_fields=["is_active"])
        inactive_resp = self.client.post(
            "/api/auth/login/",
            {"username": "9392122345", "password": "cust_secret_99"},
            format="json",
        )
        self.assertEqual(inactive_resp.status_code, 401)
