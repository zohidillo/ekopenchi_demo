from django.db.models import DecimalField, ExpressionWrapper, F
from django.db.models.expressions import BaseExpression
from django.utils.http import url_has_allowed_host_and_scheme


def safe_next_url(request):
    """?next= / POST next when it points back into this site (e.g. "/customers/12"), else "" (the caller's normal
    target). Absolute URLs to other hosts, "//host" and "javascript:" are rejected."""
    value = request.POST.get("next") or request.GET.get("next") or ""
    if value and url_has_allowed_host_and_scheme(value, allowed_hosts={request.get_host()},
                                                 require_https=request.is_secure()):
        return value
    return ""


def money_difference(minuend, subtrahend):
    """minuend - subtrahend as a money expression (for sorting by a remaining balance)."""
    return ExpressionWrapper(F(minuend) - F(subtrahend), output_field=DecimalField(max_digits=15, decimal_places=2))


class SortableListMixin:
    """Server-side column sorting for list views: ?o=<key> ascending, ?o=-<key> descending.

    ORDERING_FIELDS maps the public key to a model field path or an expression. Only these keys are accepted;
    anything else (or no ?o=) keeps the view's default ordering. The ordering is applied to the filtered queryset
    right before pagination, so filters, annotations and ?page= all keep working. Templates build the header links
    with widgets/sort_th.html ({% querystring o=... %} keeps the other parameters).
    """

    ORDERING_FIELDS = {}
    ordering_param = "o"

    def current_ordering(self):
        """(key, descending) of a valid ?o=, else None."""
        value = self.request.GET.get(self.ordering_param, "")
        key = value[1:] if value.startswith("-") else value
        if key not in self.ORDERING_FIELDS:
            return None
        return key, value.startswith("-")

    def apply_ordering(self, queryset):
        current = self.current_ordering()
        if current is None:
            return queryset
        key, descending = current
        expression = self.ORDERING_FIELDS[key]
        if not isinstance(expression, BaseExpression):
            expression = F(expression)
        expression = expression.desc(nulls_last=True) if descending else expression.asc(nulls_last=True)
        # the primary key keeps equal values in a stable order across pages
        return queryset.order_by(expression, "-pk" if descending else "pk")

    def paginate_queryset(self, queryset, page_size):
        return super().paginate_queryset(self.apply_ordering(queryset), page_size)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        current = self.current_ordering()
        context["sort_key"], context["sort_desc"] = current if current else ("", False)
        return context
