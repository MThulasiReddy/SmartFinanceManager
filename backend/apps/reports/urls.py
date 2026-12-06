from django.urls import path

from .views import ReportView

urlpatterns = [
    path("", ReportView.as_view(), name="report-catalog"),
    path("<str:report_type>/", ReportView.as_view(), name="report-generate"),
]
