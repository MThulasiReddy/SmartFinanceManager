import logging

from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend
from django.db.models import Q

from apps.core.phone_utils import normalize_indian_mobile

logger = logging.getLogger("smm.auth")


def _mask_identifier(raw: str) -> str:
    cleaned = (raw or "").strip()
    if len(cleaned) <= 3:
        return "***"
    if len(cleaned) >= 10 and cleaned[-4:].isdigit():
        return f"***{cleaned[-4:]}"
    return f"{cleaned[:2]}***{cleaned[-1:]}"


class MobileOrUsernameBackend(ModelBackend):
    """
    Authenticate active users using:
      1. Exact username (trimmed)
      2. Case-insensitive username
      3. Normalized 10-digit Indian mobile number across User.username,
         User.phone_number (including +91 / 0 / spaced formats),
         Customer.primary_mobile, and CustomerContact.mobile_number.
    """

    def _resolve_candidates(self, identifier: str) -> tuple[list, str]:
        User = get_user_model()
        candidates = []
        seen_ids = set()
        via = "none"

        def add_all(users, reason: str):
            nonlocal via
            for u in users:
                if u.pk not in seen_ids:
                    seen_ids.add(u.pk)
                    candidates.append(u)
                    if via == "none":
                        via = reason

        add_all(User.objects.filter(username=identifier), "exact_username")
        add_all(User.objects.filter(username__iexact=identifier), "iexact_username")

        norm_mob, is_valid, _ = normalize_indian_mobile(identifier)
        if is_valid:
            add_all(User.objects.filter(username=norm_mob), "mobile_username")
            add_all(User.objects.filter(phone_number=norm_mob), "exact_phone")

            for u in User.objects.exclude(phone_number="").filter(
                Q(phone_number__contains=norm_mob[-4:]) | Q(phone_number__endswith=norm_mob[-10:])
            ):
                if u.pk not in seen_ids:
                    u_norm, u_valid, _ = normalize_indian_mobile(u.phone_number)
                    if u_valid and u_norm == norm_mob:
                        seen_ids.add(u.pk)
                        candidates.append(u)
                        if via == "none":
                            via = "normalized_phone"

            from apps.customers.models import Customer

            linked_customers = (
                Customer.objects.select_related("user")
                .filter(user__isnull=False)
                .filter(Q(primary_mobile=norm_mob) | Q(contacts__mobile_number=norm_mob))
                .distinct()
            )
            add_all([c.user for c in linked_customers if c.user is not None], "customer_mobile")

        return candidates, via

    def authenticate(self, request, username=None, password=None, **kwargs):
        User = get_user_model()
        raw_identifier = username if username is not None else kwargs.get(User.USERNAME_FIELD)
        identifier = (raw_identifier or "").strip()
        if not identifier or password is None:
            return None

        candidates, via = self._resolve_candidates(identifier)
        if not candidates:
            # Preserve Django ModelBackend timing-attack mitigation
            User().set_password(password)
            logger.info("Auth failed: no user matched identifier=%s", _mask_identifier(identifier))
            return None

        inactive_match = None
        for user in candidates:
            if user.check_password(password):
                if self.user_can_authenticate(user):
                    logger.info(
                        "Auth succeeded via=%s user=%s role=%s is_active=%s is_staff=%s is_superuser=%s",
                        via,
                        user.username,
                        getattr(user, "role", None),
                        user.is_active,
                        user.is_staff,
                        user.is_superuser,
                    )
                    return user
                inactive_match = user

        if inactive_match is not None:
            logger.warning(
                "Auth rejected inactive user=%s role=%s is_active=%s",
                inactive_match.username,
                getattr(inactive_match, "role", None),
                inactive_match.is_active,
            )
        else:
            logger.warning(
                "Auth failed: password mismatch via=%s identifier=%s candidates=%d",
                via,
                _mask_identifier(identifier),
                len(candidates),
            )
        return None
