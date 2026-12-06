from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response


@api_view(["GET"])
@permission_classes([AllowAny])
def health_check(request):
    return Response({"status": "ok", "service": "Smart Money Manager API"})


urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/health/", health_check, name="health-check"),
    path("api/auth/", include("apps.accounts.urls")),
    path("api/portal/", include("apps.customers.portal_urls")),
    path("api/customers/", include("apps.customers.urls")),
    path("api/loans/", include("apps.loans.urls")),
    path("api/interest/", include("apps.interest.urls")),
    path("api/payments/", include("apps.payments.urls")),
    path("api/transactions/", include("apps.transactions.urls")),
    path("api/cashbook/", include("apps.cashbook.urls")),
    path("api/trust-scores/", include("apps.trust_score.urls")),
    path("api/reminders/", include("apps.reminders.urls")),
    path("api/analytics/", include("apps.analytics.urls")),
    path("api/reports/", include("apps.reports.urls")),
    path("api/imports/", include("apps.imports.urls")),
    path("api/audit-logs/", include("apps.audit_logs.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
