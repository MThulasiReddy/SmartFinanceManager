from django.shortcuts import get_object_or_404
from rest_framework import generics, serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit_logs.models import AuditLog
from apps.audit_logs.services import log_audit_event
from apps.core.permissions import IsAdminOrStaff, IsAdminRole
from apps.customers.models import Customer
from .models import CustomerTrustScore, TrustScoreHistory
from .services import recalculate_customer_trust_score


class TrustScoreHistorySerializer(serializers.ModelSerializer):
    changed_by_username = serializers.CharField(source="changed_by.username", read_only=True, default="System")

    class Meta:
        model = TrustScoreHistory
        fields = [
            "id",
            "previous_score",
            "new_score",
            "category",
            "trigger_event",
            "reason",
            "explanation_snapshot",
            "changed_by_username",
            "created_at",
        ]


class CustomerTrustScoreSerializer(serializers.ModelSerializer):
    customer_code = serializers.CharField(source="customer.customer_code", read_only=True)
    customer_name = serializers.CharField(source="customer.full_name", read_only=True)
    category_label = serializers.CharField(source="get_category_display", read_only=True)

    class Meta:
        model = CustomerTrustScore
        fields = [
            "id",
            "customer",
            "customer_code",
            "customer_name",
            "score",
            "category",
            "category_label",
            "on_time_ratio",
            "average_delay_days",
            "completed_loans_count",
            "partial_payments_count",
            "late_payments_count",
            "missed_payments_count",
            "manual_adjustment",
            "manual_adjustment_reason",
            "explanation",
            "last_calculated_at",
        ]


class ManualTrustAdjustmentSerializer(serializers.Serializer):
    customer = serializers.PrimaryKeyRelatedField(queryset=Customer.objects.all())
    adjustment = serializers.IntegerField(min_value=-100, max_value=100)
    reason = serializers.CharField(min_length=3)


class TrustScoreListView(generics.ListAPIView):
    serializer_class = CustomerTrustScoreSerializer
    permission_classes = [IsAdminOrStaff]
    filterset_fields = ["category"]
    search_fields = ["customer__full_name", "customer__customer_code", "customer__primary_mobile"]
    ordering_fields = ["score", "on_time_ratio", "last_calculated_at"]

    def get_queryset(self):
        return CustomerTrustScore.objects.select_related("customer").all()


class CustomerTrustScoreDetailView(APIView):
    permission_classes = [IsAdminOrStaff]

    def get(self, request, customer_id):
        customer = get_object_or_404(Customer, pk=customer_id)
        score_obj = recalculate_customer_trust_score(customer)
        history = TrustScoreHistory.objects.filter(customer=customer).select_related("changed_by")[:30]
        return Response(
            {
                "trust_score": CustomerTrustScoreSerializer(score_obj).data,
                "history": TrustScoreHistorySerializer(history, many=True).data,
            }
        )


class ManualTrustAdjustmentView(APIView):
    permission_classes = [IsAdminRole]

    def post(self, request):
        serializer = ManualTrustAdjustmentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = serializer.validated_data
        customer = d["customer"]

        trust_obj = recalculate_customer_trust_score(customer)
        before_score = trust_obj.score
        trust_obj.manual_adjustment = d["adjustment"]
        trust_obj.manual_adjustment_reason = d["reason"]
        trust_obj.save(update_fields=["manual_adjustment", "manual_adjustment_reason"])

        updated = recalculate_customer_trust_score(
            customer,
            trigger_event=TrustScoreHistory.TriggerEvent.MANUAL_ADJUSTMENT,
            reason=d["reason"],
            changed_by=request.user,
        )
        log_audit_event(
            actor=request.user,
            action=AuditLog.Action.ADJUST,
            entity_type="CustomerTrustScore",
            entity_id=str(customer.id),
            description=f"Manual trust score adjustment ({d['adjustment']:+d}) for {customer.customer_code}: {d['reason']}",
            before_state={"score": before_score},
            after_state={"score": updated.score, "manual_adjustment": d["adjustment"]},
            request=request,
        )
        return Response(CustomerTrustScoreSerializer(updated).data, status=status.HTTP_200_OK)
