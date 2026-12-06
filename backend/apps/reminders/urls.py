from django.urls import path

from .views import ReminderListCreateView, ReminderPreviewView

urlpatterns = [
    path("preview/", ReminderPreviewView.as_view(), name="reminder-preview"),
    path("", ReminderListCreateView.as_view(), name="reminder-list-create"),
]
