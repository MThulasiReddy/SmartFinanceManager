from django.urls import path

from .portal_views import (
    CustomerPortalDashboardView,
    CustomerPortalLedgerExportView,
    CustomerPortalReceiptPdfView,
)

urlpatterns = [
    path("me/", CustomerPortalDashboardView.as_view(), name="customer-portal-me"),
    path("ledger-export/", CustomerPortalLedgerExportView.as_view(), name="customer-portal-ledger-export"),
    path("receipts/<uuid:payment_id>/pdf/", CustomerPortalReceiptPdfView.as_view(), name="customer-portal-receipt-pdf"),
]
