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


api_urlpatterns = [
    path("health/", health_check, name="health-check"),
    path("auth/", include("apps.accounts.urls")),
    path("portal/", include("apps.customers.portal_urls")),
    path("customers/", include("apps.customers.urls")),
    path("loans/", include("apps.loans.urls")),
    path("interest/", include("apps.interest.urls")),
    path("payments/", include("apps.payments.urls")),
    path("transactions/", include("apps.transactions.urls")),
    path("cashbook/", include("apps.cashbook.urls")),
    path("trust-scores/", include("apps.trust_score.urls")),
    path("reminders/", include("apps.reminders.urls")),
    path("analytics/", include("apps.analytics.urls")),
    path("reports/", include("apps.reports.urls")),
    path("imports/", include("apps.imports.urls")),
    path("audit-logs/", include("apps.audit_logs.urls")),
]


urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include(api_urlpatterns)),
    # Compatibility routes when a deployment omits the trailing /api in VITE_API_BASE_URL
    path("", include((api_urlpatterns, "api_compat"), namespace="api_compat")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
