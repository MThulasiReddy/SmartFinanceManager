from django.http import HttpResponse
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit_logs.models import AuditLog
from apps.audit_logs.services import log_audit_event
from apps.core.permissions import IsAdminOrStaff
from .services import REPORT_TYPES, build_report_dataset, render_report_excel, render_report_pdf


class ReportView(APIView):
    permission_classes = [IsAdminOrStaff]

    def get(self, request, report_type=None):
        if not report_type:
            return Response(
                {
                    "available_reports": [
                        {"key": k, "title": v} for k, v in REPORT_TYPES.items()
                    ]
                }
            )
        if report_type not in REPORT_TYPES:
            return Response({"detail": f"Unknown report type '{report_type}'."}, status=status.HTTP_404_NOT_FOUND)

        dataset = build_report_dataset(
            report_type,
            date_from=request.query_params.get("date_from"),
            date_to=request.query_params.get("date_to"),
            customer_id=request.query_params.get("customer"),
            loan_id=request.query_params.get("loan"),
        )
        export_format = (request.query_params.get("export_format") or "json").lower()

        if export_format == "xlsx":
            log_audit_event(
                actor=request.user,
                action=AuditLog.Action.EXPORT,
                entity_type="Report",
                entity_id=report_type,
                description=f"Exported {dataset['title']} to Excel.",
                request=request,
            )
            content = render_report_excel(dataset)
            resp = HttpResponse(
                content,
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
            resp["Content-Disposition"] = f'attachment; filename="{report_type}_report.xlsx"'
            return resp

        if export_format == "pdf":
            log_audit_event(
                actor=request.user,
                action=AuditLog.Action.EXPORT,
                entity_type="Report",
                entity_id=report_type,
                description=f"Exported {dataset['title']} to PDF.",
                request=request,
            )
            content = render_report_pdf(dataset)
            resp = HttpResponse(content, content_type="application/pdf")
            resp["Content-Disposition"] = f'attachment; filename="{report_type}_report.pdf"'
            return resp

        return Response(dataset)
