from django.urls import path

from .views import BusinessHealthView, FinancialDashboardView

urlpatterns = [
    path("dashboard/", FinancialDashboardView.as_view(), name="analytics-dashboard"),
    path("business-health/", BusinessHealthView.as_view(), name="analytics-business-health"),
]
