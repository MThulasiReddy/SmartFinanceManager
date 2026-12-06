from django.urls import path

from .views import CustomerTrustScoreDetailView, ManualTrustAdjustmentView, TrustScoreListView

urlpatterns = [
    path("", TrustScoreListView.as_view(), name="trust-score-list"),
    path("adjust/", ManualTrustAdjustmentView.as_view(), name="trust-score-adjust"),
    path("customer/<uuid:customer_id>/", CustomerTrustScoreDetailView.as_view(), name="customer-trust-score"),
]
