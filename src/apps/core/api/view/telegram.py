from django.utils.translation import gettext, gettext_lazy
from django.conf import settings
from django.utils.translation import gettext as _
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from src.services.telegram import STATUS_NO_TOKEN, telegram_status
from src.services.telegram_bot.customer_notify import REASON_TEXT_NOT_COMPLETED, order_telegram_states
from src.apps.core.api.errors import UniformErrorsMixin

MAX_ORDERS = 50
OFFLINE_NOTE = gettext_lazy("Internet yo'q — bosilsa yuk xati navbatga qo'yiladi, internet kelganda yuboriladi")


def _ids(text):
    return [int(part) for part in (text or "").split(",") if part.strip().isdigit()][:MAX_ORDERS]


def button_state(status, order_state):
    """What one "Telegramga yuborish" button shows: the first reason it cannot send, else "". No internet does not
    disable it (pressing it queues the waybill, 202): "note" says so in the tooltip."""
    if getattr(settings, "ERP_DEMO", False):
        return {
            "can_send": order_state["reason"] != REASON_TEXT_NOT_COMPLETED,
            "reason": "",
            "note": _("Telegram orqali yuborish simulyatsiyasi"),
            "last_at": None,
        }
    reason = order_state["reason"] if status["configured"] else STATUS_NO_TOKEN
    last_at = order_state["last_at"]
    return {**{k: v for k, v in order_state.items() if k != "last_at"},
            "last_at": last_at.isoformat() if last_at else None, "reason": reason, "can_send": not reason,
            "note": OFFLINE_NOTE if not reason and not status["online"] else ""}


class TelegramStatusAPIView(UniformErrorsMixin, APIView):
    """What the "Telegramga yuborish" buttons poll.
    GET /api/telegram/status/                 online / configured / active staff recipients / reason
    GET /api/telegram/status/?order=<id>      the same plus the sale's customer: customer_linked, customer_blocked,
                                              customer_name, reason (why this button cannot send), can_send,
                                              note (no internet: pressing it queues the waybill)
    GET /api/telegram/status/?orders=1,2,3    {"online", "configured", "orders": {"<id>": {...}}} in one query"""
    permission_classes = [IsAuthenticated]

    def get(self, request, *args, **kwargs):
        status = (
            {"online": True, "configured": True, "recipients": 0, "reason": "", "simulated": True}
            if getattr(settings, "ERP_DEMO", False) else telegram_status()
        )
        if "order" in request.query_params:
            ids = _ids(request.query_params.get("order"))[:1]
            states = order_telegram_states(ids)
            if not states:
                return Response({"detail": gettext("Buyurtma topilmadi."), "fields": {}}, status=404)
            return Response({**status, **button_state(status, states[ids[0]])})
        if "orders" in request.query_params:
            states = order_telegram_states(_ids(request.query_params.get("orders")))
            return Response({"online": status["online"], "configured": status["configured"],
                             "orders": {str(pk): button_state(status, state) for pk, state in states.items()}})
        return Response(status)
