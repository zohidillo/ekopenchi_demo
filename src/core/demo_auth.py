from django.contrib.auth.backends import ModelBackend
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.throttling import SimpleRateThrottle
from rest_framework_simplejwt.authentication import JWTAuthentication

from src.core.client_ip import client_ip

from src.core.models import CONSTANTS


DEMO_ROLES = {"demo-admin": CONSTANTS.ROLE.admin, "demo-operator": CONSTANTS.ROLE.seller}


def allowed_demo_user(user):
    return (
        user is not None
        and user.is_active
        and not user.is_staff
        and not user.is_superuser
        and DEMO_ROLES.get(user.username) == user.role
        and user.username in DEMO_ROLES
    )


class DemoModelBackend(ModelBackend):
    def user_can_authenticate(self, user):
        return allowed_demo_user(user)


class DemoJWTAuthentication(JWTAuthentication):
    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        if not allowed_demo_user(user):
            raise AuthenticationFailed(code="user_inactive")
        return user


class DemoRateThrottle(SimpleRateThrottle):
    # Visitors may share the same account, so their throttling buckets should be independent.
    scope = "demo"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": client_ip(request)}
