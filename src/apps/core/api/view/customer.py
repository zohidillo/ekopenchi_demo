from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.status import HTTP_200_OK, HTTP_201_CREATED
from rest_framework.permissions import IsAuthenticated
from rest_framework.generics import ListAPIView
from rest_framework.viewsets import GenericViewSet

from django.shortcuts import get_object_or_404
from decimal import Decimal

from django.db.models import Case, DecimalField, F, OuterRef, Q, Subquery, Value, When
from django.db.models.functions import Coalesce, Replace

import src.core.models as models
import src.documents.models as document_models
import src.apps.core.api.serializers as serializers
from src.apps.core.api.errors import form_error_response, UniformErrorsMixin
from src.apps.core.forms.customers.customer import CustomerForm
from src.core.models import CONSTANTS


PHONE_SEPARATORS = (" ", "+", "-", "(", ")")
SEARCH_MAX_WORDS = 5
SEARCH_LIMIT_DEFAULT = 30
SEARCH_LIMIT_MAX = 100


def digits_of(text):
    """The text without phone separators when it contains a digit, otherwise an empty string."""
    for char in PHONE_SEPARATORS:
        text = text.replace(char, "")
    return text if any(char.isdigit() for char in text) else ""


def with_phone_digits(qs):
    """phone_digits: the phone number without spaces, +, -, ( and ), however it was typed in."""
    phone = F("phone_number")
    for char in PHONE_SEPARATORS:
        phone = Replace(phone, Value(char), Value(""))
    return qs.annotate(phone_digits=phone)


def customer_search_filter(search):
    """Every typed word must match the first name, last name or phone: "Valiyev Ali" finds Ali Valiyev.
    A query made only of digits and phone separators ("90 123 45 67") is one phone number."""
    search = (search or "").strip()
    if not search:
        return Q()
    compact = digits_of(search)
    if compact and compact.isdigit():
        return Q(phone_digits__icontains=compact)
    condition = Q()
    for word in search.split()[:SEARCH_MAX_WORDS]:
        word_q = Q(first_name__icontains=word) | Q(last_name__icontains=word)
        digits = digits_of(word)
        if digits:
            word_q |= Q(phone_digits__icontains=digits)
        condition &= word_q
    return condition


class CustomerListAPIView(UniformErrorsMixin, ListAPIView, GenericViewSet):
    """GET /api/customer/list/?search=<name, surname or phone>&limit=<1..100, default 30>.
    Debtors first, then by name; the debt comes from one subquery (field "get_total_debt")."""
    queryset = models.Customer.objects.all()
    serializer_class = serializers.CustomerSerializer

    def get_limit(self):
        try:
            limit = int(self.request.query_params.get("limit", SEARCH_LIMIT_DEFAULT))
        except (TypeError, ValueError):
            return SEARCH_LIMIT_DEFAULT
        return min(max(limit, 1), SEARCH_LIMIT_MAX)

    def get_queryset(self):
        debt = models.CustomerDebt.objects.filter(customer=OuterRef("pk")).order_by("id").values("total_debt")[:1]
        qs = with_phone_digits(super().get_queryset()).annotate(
            debt=Coalesce(Subquery(debt), Value(Decimal("0")), output_field=DecimalField(max_digits=15, decimal_places=2)),
        )
        qs = qs.filter(customer_search_filter(self.request.query_params.get("search")))
        qs = qs.order_by(
            Case(When(debt__gt=0, then=Value(0)), default=Value(1)), "first_name", "last_name", "id")
        return qs[:self.get_limit()]


def customer_debt_subquery():
    return Coalesce(
        Subquery(models.CustomerDebt.objects.filter(customer=OuterRef("pk")).order_by("id").values("total_debt")[:1]),
        Value(Decimal("0")), output_field=DecimalField(max_digits=15, decimal_places=2),
    )


def customers_with_debt(search=None):
    """Customers with their balance ("debt", one subquery) and phone_digits, filtered by customer_search_filter().
    Shared by the Telegram bot's customer list and search (src/services/telegram_bot/handlers.py)."""
    qs = with_phone_digits(models.Customer.objects.all()).annotate(debt=customer_debt_subquery())
    return qs.filter(customer_search_filter(search))


class CustomerCreateAPIView(UniformErrorsMixin, APIView):
    """POST /api/customer/create/ {first_name, last_name, phone_number} -> 201 {id, name, phone_number, debt}.
    The rules are the ones of the customer page (CustomerForm). The phone number is not unique in the database, so a
    customer whose phone matches exactly (ignoring spaces, +, -, brackets) is returned instead of a twin:
    200 {..., "existing": true}. Errors: 400 {"detail", "fields"} (src/apps/core/api/errors.py)."""
    permission_classes = [IsAuthenticated]

    @staticmethod
    def payload(customer, debt, **extra):
        return {"id": customer.pk, "name": customer.get_full_name, "phone_number": customer.phone_number or "",
                "debt": debt, **extra}

    def post(self, request):
        data = {name: request.data.get(name, "") for name in ("first_name", "last_name", "phone_number")}
        form = CustomerForm(data=data)
        form.fields["address"].required = False
        if not form.is_valid():
            return form_error_response(form)

        digits = digits_of(form.cleaned_data.get("phone_number") or "")
        if digits:
            existing = (
                with_phone_digits(models.Customer.objects.all())
                .annotate(debt=customer_debt_subquery())
                .filter(phone_digits=digits)
                .order_by("id")
                .first()
            )
            if existing is not None:
                return Response(self.payload(existing, existing.debt, existing=True), status=HTTP_200_OK)

        customer = form.save(commit=False)
        customer.created_by = request.user
        customer.save()
        return Response(self.payload(customer, Decimal("0"), existing=False), status=HTTP_201_CREATED)


class CustomerDebtPaymentView(APIView):

    def post(self, request):
        data = request.data
        customer_id = data.get("customer")
        amount = data.get("amount")
        customer = get_object_or_404(models.Customer, pk=customer_id)
        orders = document_models.DocOrder.objects.select_related("customer").filter(
            customer=customer, status=CONSTANTS.DOC_ORDER_STATUS.completed
        ).exclude(payment_status=CONSTANTS.DOC_ORDER_PAYMENT_STATUS.paid)

        extra = 0
        for i in orders:
            balance = i.remaining_balance
            if balance == amount:
                i.paid_amount += amount
                # i.save()
                #
                # debt = models.CustomerDebt.objects.get(customer=customer)
                # debt.total_debt -= amount
                # debt.save()
                break
            elif balance < amount:
                extra = amount - balance
                print(f"Extra: {extra}")

        return Response(f"{customer.get_total_debt}")
