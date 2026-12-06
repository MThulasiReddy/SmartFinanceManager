from django.urls import path

from .views import CashbookDetailView, CashbookListCreateView, CashbookSummaryView

urlpatterns = [
    path("summary/", CashbookSummaryView.as_view(), name="cashbook-summary"),
    path("<uuid:pk>/", CashbookDetailView.as_view(), name="cashbook-detail"),
    path("", CashbookListCreateView.as_view(), name="cashbook-list-create"),
]
