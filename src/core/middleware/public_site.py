from django.conf import settings
from django.http.request import split_domain_port

PUBLIC_URLCONF = "config.urls_public"


def is_public_host(host) -> bool:
    """host without the port, lower case: one of PUBLIC_SITE_HOSTS or www. of one."""
    hosts = settings.PUBLIC_SITE_HOSTS
    return host in hosts or (host.startswith("www.") and host[4:] in hosts)


class PublicSiteMiddleware:
    """The public site (ekopenchi.uz) and the CRM (crm.ekopenchi.uz) are one project: a public host gets
    config/urls_public.py (no CRM route, no /admin/) and request.is_public_site = True; any other host keeps
    ROOT_URLCONF. get_host() raises DisallowedHost for a host outside ALLOWED_HOSTS, like CommonMiddleware does."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        host, _port = split_domain_port(request.get_host())  # lower-cased, port removed
        request.is_public_site = is_public_host(host)
        if request.is_public_site:
            request.urlconf = PUBLIC_URLCONF
        return self.get_response(request)
