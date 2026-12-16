from django.utils.translation import gettext
from django.views.generic import ListView
from django_filters.views import FilterView
from django.shortcuts import render, redirect, get_object_or_404

from django.contrib import messages
import src.documents.models as models
import src.apps.documents.filters as filters
from src.apps.documents.forms.warehouse import WarehouseForm
from src.apps.core.forms.base import FORM_ERROR_SUMMARY
from src.apps.core.views.mixins import SortableListMixin


class WarehouseListView(SortableListMixin, FilterView, ListView):
    ORDERING_FIELDS = {
        "product__name": "product__name",
        "product__category__name": "product__category__name",
        "quantity": "quantity",
        "sell_price": "sell_price",
        "updated_at": "updated_at",
    }
    model = models.Warehouse
    queryset = models.Warehouse.objects.select_related(
        "product__category", "product__measurement", "modified_by")
    paginate_by = 15
    filterset_class = filters.WarehouseFilter
    template_name = "pages/documents/warehouse/list.html"


def update_warehouse(request, pk):
    warehouse = get_object_or_404(models.Warehouse, id=pk)

    if request.method == 'POST':
        form = WarehouseForm(request.POST, instance=warehouse)
        if form.is_valid():
            obj = form.save(commit=False)
            obj.modified_by = request.user
            obj.save()
            messages.success(request, gettext('Saqlandi'))
            return redirect(f'/document/warehouse/update/{pk}')
        else:
            messages.error(request, FORM_ERROR_SUMMARY)
    else:
        form = WarehouseForm(instance=warehouse)

    return render(request, 'pages/documents/warehouse/form.html', {'form': form, 'warehouse': warehouse})


import json
from decimal import Decimal, InvalidOperation
from django.http import JsonResponse
from src.apps.core.api.errors import json_error

PRICE_ERROR = "Narx 0 yoki undan katta son bo'lishi kerak (verguldan keyin ko'pi bilan 2 raqam)."


def update_quantity(request, pk):
    """POST {"sell_price"} from the inline price editor of the warehouse list.
    Errors keep their old status codes (200 with success=false, 405) and carry {"detail", "fields"}."""
    if request.method != 'POST':
        return json_error("Bu so'rov turi qo'llanmaydi.", status=405, success=False)
    try:
        data = json.loads(request.body or b"{}")
    except ValueError:
        return json_error("So'rov ma'lumoti noto'g'ri.", status=200, success=False)
    try:
        sell_price = Decimal(str(data.get('sell_price', "")).strip())
    except (InvalidOperation, ValueError):
        return json_error(PRICE_ERROR, {"sell_price": [PRICE_ERROR]}, status=200, success=False)
    if not sell_price.is_finite() or sell_price < 0 or sell_price.as_tuple().exponent < -2 or sell_price >= Decimal("1e13"):
        return json_error(PRICE_ERROR, {"sell_price": [PRICE_ERROR]}, status=200, success=False)
    obj = models.Warehouse.objects.filter(pk=pk).first()
    if obj is None:
        return json_error("Mahsulot omborda topilmadi.", status=200, success=False)
    obj.sell_price = sell_price
    obj.modified_by = request.user
    obj.save()
    return JsonResponse({'success': True})
