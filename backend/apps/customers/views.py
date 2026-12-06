from io import BytesIO
from decimal import Decimal
import mimetypes

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django_filters import rest_framework as df_filters
import openpyxl
from openpyxl.styles import Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.response import Response

User = get_user_model()

from apps.audit_logs.models import AuditLog
from apps.audit_logs.services import log_audit_event
from apps.core.decimal_utils import ZERO, format_inr
from apps.core.permissions import IsAdminOrStaffReadOnly, IsAdminRole
from apps.core.phone_utils import normalize_indian_mobile
from apps.core.storage import read_stored_bytes, store_file_bytes
from apps.loans.models import Loan
from apps.loans.serializers import LoanSerializer
from apps.payments.models import Payment
from apps.payments.serializers import PaymentSerializer
from apps.transactions.models import FinancialTransaction
from apps.transactions.serializers import FinancialTransactionSerializer
from apps.trust_score.models import CustomerTrustScore, TrustScoreHistory
from apps.trust_score.services import recalculate_customer_trust_score
from .ledger_utils import build_customer_ledger_rows, render_customer_ledger_response
from .models import Customer, CustomerContact
from .serializers import CustomerContactSerializer, CustomerSerializer
from .services import compute_customer_portfolio_metrics


def _sync_customer_portal_user(customer: Customer, portal_password: str | None = None):
    """Create or update the linked CUSTOMER portal user using primary_mobile as login username."""
    if not customer.primary_mobile:
        return
    if customer.user:
        user = customer.user
        conflict = User.objects.filter(username=customer.primary_mobile).exclude(pk=user.pk).exists()
        if conflict:
            raise DRFValidationError(
                {"primary_mobile": f"Login username '{customer.primary_mobile}' already belongs to another user."}
            )
        user.username = customer.primary_mobile
        user.phone_number = customer.primary_mobile
        user.full_name = customer.full_name
        user.is_active = customer.status == Customer.Status.ACTIVE
        if portal_password:
            user.set_password(portal_password)
        user.save()
        return

    if not portal_password:
        return

    if User.objects.filter(username=customer.primary_mobile).exists():
        raise DRFValidationError(
            {"primary_mobile": f"Login account for '{customer.primary_mobile}' already exists."}
        )
    user = User.objects.create_user(
        username=customer.primary_mobile,
        password=portal_password,
        full_name=customer.full_name,
        phone_number=customer.primary_mobile,
        role=User.Role.CUSTOMER,
        is_active=(customer.status == Customer.Status.ACTIVE),
    )
    customer.user = user
    customer.save(update_fields=["user", "updated_at"])


def _sync_contacts(customer: Customer, primary_mobile: str, alternative_mobiles: list[str] | None = None):
    if primary_mobile:
        norm, is_valid, _ = normalize_indian_mobile(primary_mobile)
        CustomerContact.objects.filter(customer=customer, is_primary=True).exclude(mobile_number=norm).update(
            is_primary=False, label=CustomerContact.Label.ALTERNATE
        )
        CustomerContact.objects.update_or_create(
            customer=customer,
            mobile_number=norm,
            defaults={
                "raw_value": str(primary_mobile),
                "label": CustomerContact.Label.PRIMARY,
                "is_primary": True,
                "is_valid_format": is_valid,
            },
        )
    if alternative_mobiles is not None:
        for raw_alt in alternative_mobiles:
            if not str(raw_alt).strip():
                continue
            norm_alt, is_valid_alt, _ = normalize_indian_mobile(raw_alt)
            if norm_alt == customer.primary_mobile:
                continue
            CustomerContact.objects.get_or_create(
                customer=customer,
                mobile_number=norm_alt,
                defaults={
                    "raw_value": str(raw_alt),
                    "label": CustomerContact.Label.ALTERNATE,
                    "is_primary": False,
                    "is_valid_format": is_valid_alt,
                },
            )


def _build_customer_ledger_rows(customer: Customer, date_from=None, date_to=None, loan_id=None, txn_type=None):
    qs = FinancialTransaction.objects.select_related("loan").filter(customer=customer).order_by(
        "transaction_date", "created_at"
    )
    if date_from:
        qs = qs.filter(transaction_date__gte=date_from)
    if date_to:
        qs = qs.filter(transaction_date__lte=date_to)
    if loan_id:
        qs = qs.filter(loan_id=loan_id)
    if txn_type:
        qs = qs.filter(transaction_type=txn_type)

    running = ZERO
    rows = []
    for txn in qs:
        running = running + txn.debit_amount - txn.credit_amount
        rows.append(
            {
                "id": str(txn.id),
                "transaction_code": txn.transaction_code,
                "date": txn.transaction_date.isoformat(),
                "description": txn.description,
                "loan_id": str(txn.loan_id) if txn.loan_id else None,
                "loan_code": txn.loan.loan_code if txn.loan else "-",
                "transaction_type": txn.transaction_type,
                "transaction_type_display": txn.get_transaction_type_display(),
                "payment_mode": txn.payment_mode or "-",
                "debit": f"{txn.debit_amount:.2f}" if txn.debit_amount > ZERO else None,
                "credit": f"{txn.credit_amount:.2f}" if txn.credit_amount > ZERO else None,
                "running_balance": f"{running:.2f}",
                "is_reversal": txn.is_reversal,
            }
        )
    return rows


class CustomerFilter(df_filters.FilterSet):
    trust_category = df_filters.CharFilter(field_name="trust_score__category")
    min_trust_score = df_filters.NumberFilter(field_name="trust_score__score", lookup_expr="gte")
    max_trust_score = df_filters.NumberFilter(field_name="trust_score__score", lookup_expr="lte")

    class Meta:
        model = Customer
        fields = ["status", "trust_category", "min_trust_score", "max_trust_score"]


class CustomerViewSet(viewsets.ModelViewSet):
    queryset = Customer.objects.select_related("trust_score").prefetch_related("contacts", "loans").all()
    serializer_class = CustomerSerializer
    permission_classes = [IsAdminOrStaffReadOnly]
    filterset_class = CustomerFilter
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_queryset(self):
        qs = super().get_queryset()
        search = (self.request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(full_name__icontains=search)
                | Q(customer_code__icontains=search)
                | Q(primary_mobile__icontains=search)
                | Q(contacts__mobile_number__icontains=search)
            ).distinct()
        return qs

    def list(self, request, *args, **kwargs):
        qs = self.filter_queryset(self.get_queryset())
        ordering = (request.query_params.get("ordering") or "full_name").strip()
        computed_sort_keys = {
            "outstanding_principal",
            "-outstanding_principal",
            "nearest_deadline",
            "-nearest_deadline",
            "trust_score",
            "-trust_score",
        }
        if ordering in computed_sort_keys:
            customers = list(qs)
            for c in customers:
                c._cached_metrics = compute_customer_portfolio_metrics(c)
            reverse = ordering.startswith("-")
            key_name = ordering.lstrip("-")
            if key_name == "nearest_deadline":
                customers.sort(
                    key=lambda c: (
                        c._cached_metrics["nearest_deadline"] is None,
                        c._cached_metrics["nearest_deadline"] or "",
                    ),
                    reverse=reverse,
                )
            else:
                customers.sort(key=lambda c: c._cached_metrics[key_name], reverse=reverse)
            page = self.paginate_queryset(customers)
            if page is not None:
                serializer = self.get_serializer(page, many=True)
                return self.get_paginated_response(serializer.data)
            serializer = self.get_serializer(customers, many=True)
            return Response(serializer.data)

        if ordering in ("full_name", "-full_name", "joining_date", "-joining_date", "created_at", "-created_at"):
            qs = qs.order_by(ordering)
        page = self.paginate_queryset(qs)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        serializer = self.get_serializer(qs, many=True)
        return Response(serializer.data)

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        alt_mobiles = data.pop("alternative_mobiles", [])
        portal_password = (data.pop("portal_password", None) or "").strip() or None
        primary = data.get("primary_mobile", "")

        if primary and Customer.objects.filter(
            Q(primary_mobile=primary) | Q(contacts__mobile_number=primary)
        ).exists():
            existing = Customer.objects.filter(
                Q(primary_mobile=primary) | Q(contacts__mobile_number=primary)
            ).first()
            return Response(
                {
                    "detail": (
                        f"A customer with mobile number {primary} already exists "
                        f"({existing.customer_code} - {existing.full_name}). "
                        "Use their existing profile to give another loan instead of creating a duplicate customer."
                    ),
                    "existing_customer_id": str(existing.id),
                },
                status=status.HTTP_409_CONFLICT,
            )

        with transaction.atomic():
            customer = Customer.objects.create(created_by=request.user, **data)
            _sync_contacts(customer, primary, alt_mobiles)
            _sync_customer_portal_user(customer, portal_password)
            recalculate_customer_trust_score(
                customer,
                trigger_event=TrustScoreHistory.TriggerEvent.INITIAL,
                reason="Initial score created upon customer registration.",
                changed_by=request.user,
            )
            log_audit_event(
                actor=request.user,
                action=AuditLog.Action.CREATE,
                entity_type="Customer",
                entity_id=str(customer.id),
                description=f"Registered customer {customer.customer_code} ({customer.full_name}).",
                after_state={"customer_code": customer.customer_code, "full_name": customer.full_name, "primary_mobile": primary},
                request=request,
            )
        return Response(self.get_serializer(customer).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        customer = self.get_object()
        before = {"full_name": customer.full_name, "primary_mobile": customer.primary_mobile, "status": customer.status}
        serializer = self.get_serializer(customer, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        alt_mobiles = data.pop("alternative_mobiles", None)
        portal_password = (data.pop("portal_password", None) or "").strip() or None

        with transaction.atomic():
            for attr, val in data.items():
                setattr(customer, attr, val)
            customer.save()
            _sync_contacts(customer, customer.primary_mobile, alt_mobiles)
            _sync_customer_portal_user(customer, portal_password)
            log_audit_event(
                actor=request.user,
                action=AuditLog.Action.UPDATE,
                entity_type="Customer",
                entity_id=str(customer.id),
                description=f"Updated customer {customer.customer_code} ({customer.full_name}).",
                before_state=before,
                after_state={"full_name": customer.full_name, "primary_mobile": customer.primary_mobile, "status": customer.status},
                request=request,
            )
        return Response(self.get_serializer(customer).data)

    def destroy(self, request, *args, **kwargs):
        if not request.user.is_superuser:
            return Response(
                {"detail": "Customers cannot be permanently deleted. Change status to INACTIVE instead."},
                status=status.HTTP_405_METHOD_NOT_ALLOWED,
            )
        from apps.cashbook.models import CashbookEntry
        from apps.imports.models import ImportRow
        from apps.loans.services import delete_loan
        from apps.payments.models import Payment, PaymentAllocation, Receipt
        from apps.transactions.models import FinancialTransaction

        customer = self.get_object()
        with transaction.atomic():
            cust_id = str(customer.id)
            cust_code = customer.customer_code
            cust_name = customer.full_name
            portal_user = customer.user

            for loan in list(customer.loans.all()):
                delete_loan(loan=loan, user=request.user, request=request)

            stray_cb_ids = list(CashbookEntry.objects.filter(customer=customer).values_list("id", flat=True))
            if stray_cb_ids:
                CashbookEntry.objects.filter(reversed_by_entry_id__in=stray_cb_ids).update(reversed_by_entry=None)
                CashbookEntry.objects.filter(id__in=stray_cb_ids).update(reversed_by_entry=None)
                CashbookEntry.objects.filter(id__in=stray_cb_ids).delete()

            stray_txn_ids = list(FinancialTransaction.objects.filter(customer=customer).values_list("id", flat=True))
            if stray_txn_ids:
                FinancialTransaction.objects.filter(reverses_transaction_id__in=stray_txn_ids).update(reverses_transaction=None)
                FinancialTransaction.objects.filter(id__in=stray_txn_ids).update(reverses_transaction=None)
                FinancialTransaction.objects.filter(id__in=stray_txn_ids).delete()

            stray_pay_ids = list(Payment.objects.filter(customer=customer).values_list("id", flat=True))
            if stray_pay_ids:
                Receipt.objects.filter(payment_id__in=stray_pay_ids).delete()
                PaymentAllocation.objects.filter(payment_id__in=stray_pay_ids).delete()
                Payment.objects.filter(parent_payment_id__in=stray_pay_ids).update(parent_payment=None)
                Payment.objects.filter(id__in=stray_pay_ids).update(parent_payment=None)
                Payment.objects.filter(id__in=stray_pay_ids).delete()

            ImportRow.objects.filter(created_customer=customer).update(created_customer=None)
            customer.delete()
            if portal_user and portal_user.role == User.Role.CUSTOMER and not portal_user.is_superuser:
                portal_user.delete()

            log_audit_event(
                actor=request.user,
                action=AuditLog.Action.DELETE,
                entity_type="Customer",
                entity_id=cust_id,
                description=f"Superuser deleted customer {cust_code} ({cust_name}).",
                before_state={"customer_code": cust_code, "full_name": cust_name},
                request=request,
            )
        return Response({"detail": f"Customer {cust_code} ({cust_name}) deleted."}, status=status.HTTP_200_OK)

    @action(detail=True, methods=["get"])
    def profile(self, request, pk=None):
        """Customer 360-degree profile endpoint."""
        customer = self.get_object()
        metrics = compute_customer_portfolio_metrics(customer)
        all_loans = list(customer.loans.all().order_by("-loan_start_date"))
        active_loans = [ln for ln in all_loans if ln.status in Loan.OPEN_STATUSES]
        closed_loans = [ln for ln in all_loans if ln.status == Loan.Status.CLOSED]
        cancelled_loans = [ln for ln in all_loans if ln.status == Loan.Status.CANCELLED]

        payments = customer.payments.select_related("loan").prefetch_related("receipts", "allocations")[:50]
        trust_obj = recalculate_customer_trust_score(customer)
        trust_history = TrustScoreHistory.objects.filter(customer=customer)[:20]
        from apps.trust_score.views import CustomerTrustScoreSerializer, TrustScoreHistorySerializer
        from apps.reminders.models import ReminderHistory

        reminders = ReminderHistory.objects.filter(customer=customer).select_related("loan")[:30]
        reminder_data = [
            {
                "id": str(r.id),
                "loan_code": r.loan.loan_code if r.loan else None,
                "template_type": r.template_type,
                "status": r.status,
                "recipient_mobile": r.recipient_mobile,
                "message_text": r.message_text,
                "due_amount_snapshot": f"{r.due_amount_snapshot:.2f}",
                "due_date_snapshot": r.due_date_snapshot.isoformat() if r.due_date_snapshot else None,
                "created_at": r.created_at.isoformat(),
            }
            for r in reminders
        ]

        ledger_rows = build_customer_ledger_rows(customer)

        return Response(
            {
                "customer": CustomerSerializer(customer).data,
                "summary": {
                    "active_loans_count": metrics["active_loans_count"],
                    "closed_loans_count": len(closed_loans),
                    "total_original_principal": f"{metrics['total_original_principal']:.2f}",
                    "total_principal_repaid": f"{metrics['total_principal_repaid']:.2f}",
                    "total_interest_collected": f"{metrics['total_interest_collected']:.2f}",
                    "outstanding_principal": f"{metrics['outstanding_principal']:.2f}",
                    "outstanding_interest": f"{metrics['outstanding_interest']:.2f}",
                    "nearest_deadline": metrics["nearest_deadline"].isoformat() if metrics["nearest_deadline"] else None,
                },
                "active_loans": LoanSerializer(active_loans, many=True).data,
                "closed_loans": LoanSerializer(closed_loans, many=True).data,
                "cancelled_loans": LoanSerializer(cancelled_loans, many=True).data,
                "repayment_history": PaymentSerializer(payments, many=True).data,
                "trust_score": CustomerTrustScoreSerializer(trust_obj).data,
                "trust_score_history": TrustScoreHistorySerializer(trust_history, many=True).data,
                "ledger": ledger_rows,
                "reminder_history": reminder_data,
            }
        )

    @action(detail=True, methods=["get"])
    def ledger(self, request, pk=None):
        customer = self.get_object()
        rows = build_customer_ledger_rows(
            customer,
            date_from=request.query_params.get("date_from"),
            date_to=request.query_params.get("date_to"),
            loan_id=request.query_params.get("loan"),
            txn_type=request.query_params.get("transaction_type"),
        )
        return Response({"customer_id": str(customer.id), "customer_code": customer.customer_code, "entries": rows})

    @action(detail=True, methods=["get"], url_path="ledger-export")
    def ledger_export(self, request, pk=None):
        customer = self.get_object()
        export_format = (request.query_params.get("export_format") or "pdf").lower()
        rows = build_customer_ledger_rows(
            customer,
            date_from=request.query_params.get("date_from"),
            date_to=request.query_params.get("date_to"),
            loan_id=request.query_params.get("loan"),
            txn_type=request.query_params.get("transaction_type"),
        )
        return render_customer_ledger_response(customer, rows, export_format)

    @action(detail=True, methods=["get", "post"], parser_classes=[MultiPartParser, FormParser])
    def photo(self, request, pk=None):
        customer = self.get_object()
        if request.method == "GET":
            if not customer.profile_photo_path:
                return Response({"detail": "No photo uploaded."}, status=status.HTTP_404_NOT_FOUND)
            content = read_stored_bytes(customer.profile_photo_path)
            mime, _ = mimetypes.guess_type(customer.profile_photo_path)
            return HttpResponse(content, content_type=mime or "image/jpeg")

        if not (request.user.is_superuser or getattr(request.user, "role", None) == "ADMIN"):
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)
        file_obj = request.FILES.get("photo")
        if not file_obj:
            return Response({"detail": "Provide a 'photo' image file."}, status=status.HTTP_400_BAD_REQUEST)
        ext = file_obj.name.split(".")[-1].lower() if "." in file_obj.name else "jpg"
        path = store_file_bytes(
            f"customers/{customer.id}/avatar.{ext}",
            file_obj.read(),
            content_type=file_obj.content_type or "image/jpeg",
        )
        customer.profile_photo_path = path
        customer.save(update_fields=["profile_photo_path", "updated_at"])
        return Response(CustomerSerializer(customer).data)

    @action(detail=True, methods=["post"], permission_classes=[IsAdminRole], url_path="set-portal-password")
    def set_portal_password(self, request, pk=None):
        """Allow administrator to enable or reset customer mobile login password."""
        customer = self.get_object()
        password = (request.data.get("password") or "").strip()
        if not password:
            return Response({"detail": "Password cannot be empty."}, status=status.HTTP_400_BAD_REQUEST)
        if not customer.primary_mobile:
            return Response(
                {"detail": "Customer must have a valid primary mobile number before enabling login."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        with transaction.atomic():
            _sync_customer_portal_user(customer, password)
            log_audit_event(
                actor=request.user,
                action=AuditLog.Action.UPDATE,
                entity_type="Customer",
                entity_id=str(customer.id),
                description=f"Set/reset portal login password for {customer.customer_code} ({customer.primary_mobile}).",
                request=request,
            )
        return Response(CustomerSerializer(customer).data)

    @action(detail=True, methods=["post"], permission_classes=[IsAdminRole], url_path="add-contact")
    def add_contact(self, request, pk=None):
        customer = self.get_object()
        raw_mobile = request.data.get("mobile_number", "")
        label = request.data.get("label", CustomerContact.Label.ALTERNATE)
        norm, is_valid, _ = normalize_indian_mobile(raw_mobile)
        if not is_valid:
            return Response({"detail": "Enter a valid 10-digit Indian mobile number."}, status=status.HTTP_400_BAD_REQUEST)
        contact, created = CustomerContact.objects.get_or_create(
            customer=customer,
            mobile_number=norm,
            defaults={"raw_value": str(raw_mobile), "label": label, "is_valid_format": True},
        )
        return Response(CustomerContactSerializer(contact).data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)
