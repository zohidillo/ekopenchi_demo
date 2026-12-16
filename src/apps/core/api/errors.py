"""One error shape for every JSON endpoint the web pages call:

    {"detail": "<one Uzbek sentence>", "fields": {"<field name>": ["<message>", ...]}}

"fields" is empty when the error does not belong to a field. static/js/app.js (Ekopen.showErrors) puts each message
under its field and shows "detail" in a toast. HTTP status codes stay what each endpoint returned before.
"""
from django.http import Http404, JsonResponse
from django.utils.translation import gettext
from rest_framework import exceptions
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

FORM_ERROR_DETAIL = "Ma'lumotlarda xato bor. Belgilangan maydonlarni tekshiring."
NON_FIELD_KEY = "__all__"


def error_payload(detail, fields=None):
    return {
        "detail": gettext(str(detail)),
        "fields": {name: [gettext(str(message)) for message in messages] for name, messages in (fields or {}).items()},
    }


def form_error_payload(form, detail=None):
    """Field errors of a Django form; errors without a field are kept under "__all__" and become the detail."""
    fields = {name: [str(m) for m in messages] for name, messages in form.errors.items()}
    non_field = fields.pop(NON_FIELD_KEY, [])
    return error_payload(detail or (" ".join(non_field) if non_field else FORM_ERROR_DETAIL), fields)


def error_response(detail, fields=None, status=400):
    """For DRF views."""
    return Response(error_payload(detail, fields), status=status)


def form_error_response(form, detail=None, status=400):
    """For DRF views: the errors of an invalid Django form."""
    return Response(form_error_payload(form, detail), status=status)


def json_error(detail, fields=None, status=400, **extra):
    """For plain Django views (JsonResponse). `extra` keeps keys old callers still read (e.g. "success")."""
    return JsonResponse({**extra, **error_payload(detail, fields)}, status=status)


UZ_EXCEPTION_DETAILS = (
    (exceptions.NotAuthenticated, "Tizimga qayta kiring."),
    (exceptions.AuthenticationFailed, "Tizimga qayta kiring."),
    (exceptions.PermissionDenied, "Bu amal uchun ruxsat yo'q."),
    (exceptions.NotFound, "Ma'lumot topilmadi."),
    (Http404, "Ma'lumot topilmadi."),
    (exceptions.MethodNotAllowed, "Bu so'rov turi qo'llanmaydi."),
    (exceptions.ParseError, "So'rov ma'lumoti noto'g'ri."),
    (exceptions.UnsupportedMediaType, "So'rov ma'lumoti noto'g'ri."),
)


def _messages(value):
    if isinstance(value, (list, tuple)):
        return [str(item) for item in value]
    return [str(value)]


def uniform_exception_handler(exc, context):
    """DRF's handler, then the body rewritten to {"detail", "fields"} with an Uzbek detail. Status codes stay."""
    response = drf_exception_handler(exc, context)
    if response is None:
        return None
    data = response.data
    fields = {}
    if isinstance(exc, exceptions.ValidationError):
        if isinstance(data, dict):
            fields = {name: _messages(value) for name, value in data.items() if name != "non_field_errors"}
            non_field = _messages(data.get("non_field_errors", []))
            detail = " ".join(non_field) if non_field else FORM_ERROR_DETAIL
        else:
            detail = " ".join(_messages(data))
    else:
        detail = next((text for cls, text in UZ_EXCEPTION_DETAILS if isinstance(exc, cls)), None)
        if detail is None:
            detail = str(data.get("detail", "")) if isinstance(data, dict) else " ".join(_messages(data))
    response.data = error_payload(detail or "So'rov bajarilmadi.", fields)
    return response


class UniformErrorsMixin:
    """For the DRF views the web pages call: every error they return has the {"detail", "fields"} shape.
    Per view, not in settings: the mobile API keeps DRF's default error format for its clients."""

    def get_exception_handler(self):
        return uniform_exception_handler
