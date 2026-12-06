from django.urls import path

from .views import CashbookListCreateView, CashbookSummaryView

urlpatterns = [
    path("summary/", CashbookSummaryView.as_view(), name="cashbook-summary"),
    path("", CashbookListCreateView.as_view(), name="cashbook-list-create"),
]
