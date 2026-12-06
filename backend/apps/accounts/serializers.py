from django.contrib.auth import get_user_model
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from apps.core.phone_utils import normalize_indian_mobile

User = get_user_model()


class UserProfileSerializer(serializers.ModelSerializer):
    customer_id = serializers.SerializerMethodField()
    customer_code = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "email",
            "full_name",
            "phone_number",
            "business_name",
            "high_exposure_threshold",
            "max_active_loans_warning",
            "role",
            "is_active",
            "must_change_password",
            "customer_id",
            "customer_code",
            "last_login",
            "created_at",
        ]
        read_only_fields = ["id", "username", "role", "is_active", "last_login", "created_at"]

    def get_customer_id(self, obj):
        profile = getattr(obj, "customer_profile", None)
        return str(profile.id) if profile else None

    def get_customer_code(self, obj):
        profile = getattr(obj, "customer_profile", None)
        return profile.customer_code if profile else None


class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        token["username"] = user.username
        token["role"] = user.role
        return token

    def validate(self, attrs):
        raw_identifier = (attrs.get(self.username_field) or "").strip()
        # Allow customers (or admins) to sign in with either username or 10-digit Indian mobile number
        if raw_identifier and not User.objects.filter(username=raw_identifier).exists():
            norm_mob, is_valid, _ = normalize_indian_mobile(raw_identifier)
            if is_valid:
                matched = (
                    User.objects.filter(username=norm_mob).first()
                    or User.objects.filter(phone_number=norm_mob).first()
                )
                if matched:
                    attrs[self.username_field] = matched.username

        data = super().validate(attrs)
        data["user"] = UserProfileSerializer(self.user).data
        return data


class ChangePasswordSerializer(serializers.Serializer):
    current_password = serializers.CharField(write_only=True)
    new_password = serializers.CharField(write_only=True, min_length=1, allow_blank=False)
    confirm_password = serializers.CharField(write_only=True, min_length=1, allow_blank=False)

    def validate(self, attrs):
        user = self.context["request"].user
        if not user.check_password(attrs["current_password"]):
            raise serializers.ValidationError({"current_password": "Current password is incorrect."})
        if attrs["new_password"] != attrs["confirm_password"]:
            raise serializers.ValidationError({"confirm_password": "New passwords do not match."})
        return attrs


class StaffUserSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, required=False, min_length=1, allow_blank=False)

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "email",
            "full_name",
            "phone_number",
            "role",
            "is_active",
            "password",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]

    def validate_role(self, value):
        if value not in (User.Role.ADMIN, User.Role.STAFF):
            raise serializers.ValidationError("User management supports ADMIN or STAFF roles; create CUSTOMER logins via Customers.")
        return value

    def create(self, validated_data):
        password = validated_data.pop("password", None)
        if not password:
            raise serializers.ValidationError({"password": "Password is required when creating a user."})
        user = User(**validated_data)
        user.set_password(password)
        if user.role == User.Role.ADMIN:
            user.is_staff = True
            user.is_superuser = True
        user.save()
        return user

    def update(self, instance, validated_data):
        password = validated_data.pop("password", None)
        for attr, val in validated_data.items():
            setattr(instance, attr, val)
        if instance.role == User.Role.ADMIN:
            instance.is_staff = True
            instance.is_superuser = True
        elif instance.role == User.Role.STAFF:
            instance.is_staff = False
            instance.is_superuser = False
        if password:
            instance.set_password(password)
        instance.save()
        return instance
