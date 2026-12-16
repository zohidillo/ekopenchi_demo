import logging
import os
import threading

from django.conf import settings
from django.db import connection, transaction
from django.template.loader import get_template

from src.apps.utils.generate_pdf import generate_pdf, waybill_filename, waybill_template_name

logger = logging.getLogger(__name__)

FILE_NOT_FOUND_MESSAGE = "Yuk xati fayli topilmadi."

# one build at a time per order inside a worker process (the file itself is always replaced atomically)
_build_locks = {}
_build_locks_guard = threading.Lock()


def _order_lock(order_id):
    with _build_locks_guard:
        return _build_locks.setdefault(order_id, threading.Lock())


def waybill_fingerprint(order) -> str:
    """Everything the PDF prints, in short: when it is the same, a PDF built earlier is still right.
    The order row (sums, paid part, due date, lines through updated_at), the customer, the customer's debt
    (the waybill shows the total debt) and the template file."""
    import src.core.models as core_models
    import src.documents.models as doc_models

    order_row = doc_models.DocOrder.objects.filter(pk=order.pk).values_list(
        "updated_at", "total_sum", "paid_amount", "due_date", "payment_method", "status", "waybill_number").first()
    items = list(doc_models.DocOrderItem.objects.filter(doc_order_id=order.pk).order_by("id").values_list(
        "id", "product_id", "quantity", "sale_price", "updated_at"))
    customer = core_models.Customer.objects.filter(pk=order.customer_id).values_list("updated_at", flat=True).first()
    debts = list(core_models.CustomerDebt.objects.filter(customer_id=order.customer_id).order_by("id").values_list(
        "id", "total_debt"))
    try:
        template_mtime = os.path.getmtime(get_template(waybill_template_name()).origin.name)
    except (OSError, AttributeError, TypeError):
        template_mtime = None
    return repr((order.pk, order_row, items, customer, debts, template_mtime))


def _key_path(pdf_path):
    return pdf_path + ".key"


def _read_key(pdf_path):
    try:
        with open(_key_path(pdf_path), encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


def _write_key(pdf_path, fingerprint):
    tmp = f"{_key_path(pdf_path)}.{os.getpid()}.{threading.get_ident()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(fingerprint)
    os.replace(tmp, _key_path(pdf_path))


def _fresh_waybill_url(order, fingerprint):
    """The stored PDF URL when its file exists and was built from the same data, else None."""
    url = (
        f"{settings.MEDIA_URL.rstrip('/')}/docs/{waybill_filename(order)}"
        if getattr(settings, "ERP_DEMO", False) else order.waybill_path
    )
    if not url:
        return None
    try:
        path = waybill_file_path(url)
    except FileNotFoundError:
        return None
    return url if _read_key(path) == fingerprint else None


def ensure_waybill_pdf(order, request=None) -> str:
    """URL of an up-to-date waybill PDF, e.g. "/media/docs/waybill_YX-0001.pdf".
    A PDF built earlier (by the background build after the sale, or an earlier click) is reused while nothing it
    prints has changed; otherwise it is built now, as before. `request` is not needed any more."""
    with _order_lock(order.pk):
        fingerprint = waybill_fingerprint(order)
        url = _fresh_waybill_url(order, fingerprint)
        if url:
            return url
        url = generate_pdf(order)
        _write_key(waybill_file_path(url), fingerprint)
        # update() instead of save(): no side effects and updated_at (part of the fingerprint) stays
        type(order).objects.filter(pk=order.pk).update(waybill_path=url)
        order.waybill_path = url
        return url


def _run_in_background(job):
    """A daemon thread with its own database connection (tests replace this to run the job inline)."""
    def run():
        try:
            job()
        finally:
            connection.close()

    threading.Thread(target=run, name="waybill-pdf", daemon=True).start()


def build_waybill_in_background(order_id):
    """After the sale is committed, build its waybill PDF in the background, so the first "Yuk xati" click
    opens it at once. Never raises into the request: a failure is only logged, the click then builds it."""
    def job():
        import src.documents.models as doc_models

        try:
            order = doc_models.DocOrder.objects.select_related("customer").get(pk=order_id)
            ensure_waybill_pdf(order)
        except Exception:  # noqa: BLE001 - a background warm-up must never break anything
            logger.warning("Yuk xatini fonda tayyorlab bo'lmadi (order %s)", order_id, exc_info=True)

    def start():
        try:
            _run_in_background(job)
        except Exception:  # noqa: BLE001
            logger.warning("Yuk xati uchun fon jarayonini boshlab bo'lmadi (order %s)", order_id, exc_info=True)

    transaction.on_commit(start)


def waybill_file_path(waybill_path: str) -> str:
    """Absolute file path under MEDIA_ROOT for a stored waybill URL ("/media/docs/x.pdf"), a path relative
    to MEDIA_ROOT ("docs/x.pdf") or an absolute path already inside MEDIA_ROOT.
    Raises FileNotFoundError (Uzbek message) when the value leaves MEDIA_ROOT or the file is missing."""
    media_root = os.path.normpath(os.path.abspath(settings.MEDIA_ROOT))
    media_url = settings.MEDIA_URL or "/media/"
    value = (waybill_path or "").strip()
    if not value:
        raise FileNotFoundError(FILE_NOT_FOUND_MESSAGE)
    if value.startswith(media_url):
        candidate = os.path.join(media_root, value[len(media_url):].lstrip("/"))
    elif value.startswith(media_root + os.sep):
        candidate = value
    else:
        candidate = os.path.join(media_root, value.lstrip("/"))
    candidate = os.path.normpath(os.path.abspath(candidate))
    if os.path.commonpath([media_root, candidate]) != media_root:
        raise FileNotFoundError(FILE_NOT_FOUND_MESSAGE)
    if not os.path.isfile(candidate):
        raise FileNotFoundError(FILE_NOT_FOUND_MESSAGE)
    return candidate
