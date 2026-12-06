from django.urls import path

from .views import InterestAccrualListView, InterestAdjustmentView, InterestPreviewView

urlpatterns = [
    path("preview/", InterestPreviewView.as_view(), name="interest-preview"),
    path("adjustments/", InterestAdjustmentView.as_view(), name="interest-adjustment"),
    path("accruals/", InterestAccrualListView.as_view(), name="interest-accrual-list"),
]
