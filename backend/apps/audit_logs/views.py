from rest_framework import serializers, viewsets, filters
from django_filters import rest_framework as df_filters

from apps.core.permissions import IsAdminRole
from .models import AuditLog


class AuditLogSerializer(serializers.ModelSerializer):
    actor_username = serializers.CharField(source="actor.username", read_only=True, default="System")
    actor_name = serializers.CharField(source="actor.full_name", read_only=True, default="System")

    class Meta:
        model = AuditLog
        fields = [
            "id",
            "actor",
            "actor_username",
            "actor_name",
            "action",
            "entity_type",
            "entity_id",
            "description",
            "before_state",
            "after_state",
            "ip_address",
            "created_at",
        ]


class AuditLogFilter(df_filters.FilterSet):
    date_from = df_filters.DateFilter(field_name="created_at__date", lookup_expr="gte")
    date_to = df_filters.DateFilter(field_name="created_at__date", lookup_expr="lte")

    class Meta:
        model = AuditLog
        fields = ["action", "entity_type", "entity_id", "date_from", "date_to"]


class AuditLogViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = AuditLog.objects.select_related("actor").all()
    serializer_class = AuditLogSerializer
    permission_classes = [IsAdminRole]
    filterset_class = AuditLogFilter
    search_fields = ["description", "entity_type", "entity_id", "actor__username"]
    ordering_fields = ["created_at", "action", "entity_type"]
