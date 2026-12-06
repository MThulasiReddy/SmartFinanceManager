from rest_framework import serializers

from apps.core.phone_utils import normalize_indian_mobile
from .models import Customer, CustomerContact
from .services import compute_customer_portfolio_metrics


class CustomerContactSerializer(serializers.ModelSerializer):
    class Meta:
        model = CustomerContact
        fields = ["id", "mobile_number", "raw_value", "label", "is_primary", "is_valid_format", "created_at"]
        read_only_fields = ["id", "is_valid_format", "created_at"]


class CustomerSerializer(serializers.ModelSerializer):
    contacts = CustomerContactSerializer(many=True, read_only=True)
    alternative_mobiles = serializers.ListField(
        child=serializers.CharField(max_length=32),
        write_only=True,
        required=False,
    )
    portal_password = serializers.CharField(
        write_only=True,
        required=False,
        allow_blank=True,
        min_length=1,
    )
    has_portal_access = serializers.SerializerMethodField()
    portal_username = serializers.SerializerMethodField()
    active_loans_count = serializers.SerializerMethodField()
    outstanding_principal = serializers.SerializerMethodField()
    outstanding_interest = serializers.SerializerMethodField()
    nearest_deadline = serializers.SerializerMethodField()
    trust_score = serializers.SerializerMethodField()
    trust_category = serializers.SerializerMethodField()
    profile_photo_url = serializers.SerializerMethodField()

    class Meta:
        model = Customer
        fields = [
            "id",
            "customer_code",
            "full_name",
            "primary_mobile",
            "address",
            "profile_photo_path",
            "profile_photo_url",
            "joining_date",
            "notes",
            "status",
            "source_sheet_name",
            "contacts",
            "alternative_mobiles",
            "portal_password",
            "has_portal_access",
            "portal_username",
            "active_loans_count",
            "outstanding_principal",
            "outstanding_interest",
            "nearest_deadline",
            "trust_score",
            "trust_category",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "customer_code", "profile_photo_path", "created_at", "updated_at"]

    def _get_metrics(self, obj):
        if not hasattr(obj, "_cached_metrics"):
            obj._cached_metrics = compute_customer_portfolio_metrics(obj)
        return obj._cached_metrics

    def get_has_portal_access(self, obj):
        return bool(obj.user_id and obj.user and obj.user.is_active)

    def get_portal_username(self, obj):
        return obj.user.username if obj.user_id and obj.user else None

    def get_active_loans_count(self, obj):
        return self._get_metrics(obj)["active_loans_count"]

    def get_outstanding_principal(self, obj):
        return f"{self._get_metrics(obj)['outstanding_principal']:.2f}"

    def get_outstanding_interest(self, obj):
        return f"{self._get_metrics(obj)['outstanding_interest']:.2f}"

    def get_nearest_deadline(self, obj):
        dt = self._get_metrics(obj)["nearest_deadline"]
        return dt.isoformat() if dt else None

    def get_trust_score(self, obj):
        return self._get_metrics(obj)["trust_score"]

    def get_trust_category(self, obj):
        return self._get_metrics(obj)["trust_category"]

    def get_profile_photo_url(self, obj):
        if not obj.profile_photo_path:
            return None
        return f"/api/customers/{obj.id}/photo/"

    def validate_primary_mobile(self, value):
        if not value:
            return ""
        norm, is_valid, _ = normalize_indian_mobile(value)
        if not is_valid:
            raise serializers.ValidationError("Enter a valid 10-digit Indian mobile number (starting with 6-9).")
        return norm

    def validate(self, attrs):
        portal_password = attrs.get("portal_password")
        primary_mobile = attrs.get("primary_mobile")
        if self.instance:
            primary_mobile = primary_mobile if primary_mobile is not None else self.instance.primary_mobile
        if portal_password and not primary_mobile:
            raise serializers.ValidationError(
                {"primary_mobile": "A valid primary mobile number is required to set a customer login password."}
            )
        return attrs
