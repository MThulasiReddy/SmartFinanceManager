from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.permissions import IsAdminOrStaff
from .services import build_business_health_payload, build_dashboard_payload


class FinancialDashboardView(APIView):
    permission_classes = [IsAdminOrStaff]

    def get(self, request):
        range_key = request.query_params.get("range", "this_month")
        date_from = request.query_params.get("date_from")
        date_to = request.query_params.get("date_to")
        return Response(build_dashboard_payload(range_key, date_from, date_to))


class BusinessHealthView(APIView):
    permission_classes = [IsAdminOrStaff]

    def get(self, request):
        return Response(build_business_health_payload())
