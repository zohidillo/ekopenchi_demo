from django.utils.translation import gettext, gettext_lazy
import logging

from django.conf import settings
from django.utils.translation import gettext as _
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.generics import ListAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.viewsets import GenericViewSet
from rest_framework.status import (
    HTTP_200_OK, HTTP_202_ACCEPTED, HTTP_400_BAD_REQUEST, HTTP_404_NOT_FOUND, HTTP_409_CONFLICT, HTTP_502_BAD_GATEWAY,
)

from django.shortcuts import get_object_or_404

import src.core.models as core_models
import src.documents.models as models
import src.apps.documents.api.serializers as serializers
from django.core.cache import cache
from django.utils import timezone

from src.services.telegram import (
    KIND_BLOCKED, KIND_CHAT_NOT_FOUND, KIND_NETWORK, KIND_SERVER, KIND_TOO_MANY, REACHABLE_CACHE_KEY, STATUS_NO_TOKEN,
    TELEGRAM_ERROR_MESSAGE, build_waybill_caption, get_telegram_bot_token,
)
from src.services.telegram_bot import customer_notify
from src.services.telegram_bot.api import TelegramAPI
from src.services.waybill import ensure_waybill_pdf, waybill_file_path

demo_log = logging.getLogger("ekopen.demo.telegram")

SENT_MESSAGE = gettext_lazy("Yuk xati haridorga yuborildi.")
QUEUED_OFFLINE_MESSAGE = gettext_lazy("Internet yo'q — yuk xati navbatga qo'yildi, internet kelganda yuboriladi.")
QUEUED_TELEGRAM_MESSAGE = gettext_lazy("Telegram hozir javob bermayapti — yuk xati navbatga qo'yildi, keyinroq yuboriladi.")
QUEUE_KINDS = {KIND_NETWORK, KIND_SERVER, KIND_TOO_MANY}
from django.db.models import F, ExpressionWrapper, DecimalField
from src.apps.core.api.errors import UniformErrorsMixin, error_response


class DocOrderView(UniformErrorsMixin, ListAPIView, GenericViewSet):
    queryset = models.DocOrder.objects.select_related("customer")
    serializer_class = serializers.SaleSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        waybill = (self.request.query_params.get("waybill") or "").strip()
        if waybill:
            # the new return page: the completed order of this waybill with what is still unpaid
            return qs.filter(waybill_number=waybill, is_completed=True).annotate(
                remaining_balances=ExpressionWrapper(F('total_sum') - F('paid_amount'), output_field=DecimalField())
            )
        customer = self.request.query_params.get("customer")
        if customer:
            # Annotate the queryset with the remaining balance calculation
            qs = qs.filter(customer=customer, is_completed=True).annotate(
                remaining_balances=ExpressionWrapper(
                    F('total_sum') - F('paid_amount'),
                    output_field=DecimalField()
                )
            ).filter(remaining_balances__gt=0)
        return qs


class GetWaybillDocument(UniformErrorsMixin, APIView):
    def get(self, request, *args, **kwargs):
        order_id = kwargs.get('id')
        order = get_object_or_404(models.DocOrder, id=order_id)
        if getattr(settings, "ERP_DEMO", False) and not order.is_completed:
            return error_response(_("Yuk xati faqat yakunlangan sotuv uchun mavjud."), status=HTTP_409_CONFLICT)
        waybill_path = ensure_waybill_pdf(order, request)

        if not waybill_path:
            return error_response(gettext("Yuk xati fayli topilmadi."), status=HTTP_404_NOT_FOUND)

        return Response({"waybill_path": waybill_path}, status=HTTP_200_OK)


class SendWaybillTelegramAPIView(UniformErrorsMixin, APIView):
    """POST /api/sales/send-waybill-telegram/<id>: sends the waybill PDF of a completed order to the Telegram of the
    sale's customer (never to staff). One synchronous try; offline or Telegram down -> the customer queue (202), the
    bot sends it when the internet is back (known offline -> queued at once, no try). Not linked / blocked -> 409
    with the reason."""
    permission_classes = [IsAuthenticated]

    def post(self, request, *args, **kwargs):
        order = get_object_or_404(models.DocOrder.objects.select_related("customer"), id=kwargs.get("id"))
        if not order.is_completed:
            return error_response(customer_notify.REASON_TEXT_NOT_COMPLETED, status=HTTP_400_BAD_REQUEST)
        if getattr(settings, "ERP_DEMO", False):
            demo_log.warning("Waybill simulation: order=%s actor=%s", order.pk, request.user.pk)
            return Response({
                "detail": _("Simulyatsiya qayd etildi. Telegramga xabar yuborilmadi."),
                "simulated": True,
            })
        state = customer_notify.order_telegram_states([order.pk])[order.pk]
        if state["reason"]:
            return error_response(f"{state['reason']}.", status=HTTP_409_CONFLICT)
        if not get_telegram_bot_token():
            return error_response(STATUS_NO_TOKEN, status=HTTP_400_BAD_REQUEST)

        try:
            file_path = waybill_file_path(ensure_waybill_pdf(order, request))
        except FileNotFoundError as error:
            return error_response(str(error), status=HTTP_400_BAD_REQUEST)

        link = core_models.CustomerTelegram.objects.filter(customer_id=order.customer_id).first()
        if link is None:  # unlinked on another page in the meantime
            return error_response(f"{customer_notify.REASON_TEXT_NOT_LINKED}.", status=HTTP_409_CONFLICT)
        if cache.get(REACHABLE_CACHE_KEY) is False:  # the buttons already show "Internet yo'q": do not wait for a timeout
            customer_notify.enqueue_waybill(order, user=request.user)
            return Response({"detail": QUEUED_OFFLINE_MESSAGE}, status=HTTP_202_ACCEPTED)
        caption = build_waybill_caption(order)
        result = TelegramAPI().send_document(link.chat_id, file_path, caption)
        now = timezone.now()
        if result.ok:
            core_models.CustomerNotification.objects.create(
                customer_id=order.customer_id, kind=core_models.CustomerNotification.KIND_WAYBILL, doc_order=order,
                text=caption, status=core_models.CustomerNotification.STATUS_SENT, sent_at=now,
                created_by=request.user)
            core_models.CustomerTelegram.objects.filter(pk=link.pk).update(last_ok_at=now, last_error="",
                                                                         last_error_at=None)
            return Response({"detail": SENT_MESSAGE}, status=HTTP_200_OK)
        if result.kind in QUEUE_KINDS:
            if result.kind == KIND_NETWORK:
                cache.delete(REACHABLE_CACHE_KEY)
            customer_notify.enqueue_waybill(order, user=request.user)
            text = QUEUED_OFFLINE_MESSAGE if result.kind == KIND_NETWORK else QUEUED_TELEGRAM_MESSAGE
            return Response({"detail": text}, status=HTTP_202_ACCEPTED)
        if result.kind in (KIND_BLOCKED, KIND_CHAT_NOT_FOUND):
            core_models.CustomerTelegram.objects.filter(pk=link.pk).update(
                is_blocked=True, last_error=customer_notify.ERROR_BLOCKED, last_error_at=now)
            return error_response(f"{customer_notify.REASON_TEXT_BLOCKED}.", status=HTTP_409_CONFLICT)
        return error_response(result.message_uz or TELEGRAM_ERROR_MESSAGE, status=HTTP_502_BAD_GATEWAY)
