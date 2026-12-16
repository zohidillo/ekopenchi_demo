import ipaddress

from django.conf import settings


def client_ip(request):
    """Client IP for django-axes.

    With CLIENT_IP_PROXY_COUNT=N trusted proxies (Caddy: N=1) the client is the N-th X-Forwarded-For entry from
    the right: entries further left are whatever the client sent and can be forged. Without a proxy (N=0) the
    header is ignored and REMOTE_ADDR is used.
    """
    remote_addr = request.META.get("REMOTE_ADDR")
    count = getattr(settings, "CLIENT_IP_PROXY_COUNT", 0)
    forwarded = [part.strip() for part in request.META.get("HTTP_X_FORWARDED_FOR", "").split(",") if part.strip()]
    if count <= 0 or len(forwarded) < count:
        return remote_addr
    candidate = forwarded[-count]
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return remote_addr
