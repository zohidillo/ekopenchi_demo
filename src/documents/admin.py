from django.contrib import admin
from django.core.exceptions import PermissionDenied

import src.documents.models as models


class BaseModelAdmin(admin.ModelAdmin):
    list_per_page = 20
    search_fields = ("id",)


class CompletedDocumentAdmin(BaseModelAdmin):
    """A completed document has already changed stock and debt: deleting it would not undo that.
    Single delete and the bulk "delete selected" action are refused for completed rows."""
    completed_flag = None

    def is_completed(self, obj):
        return bool(getattr(obj, self.completed_flag, False))

    def has_delete_permission(self, request, obj=None):
        if obj is not None and self.is_completed(obj):
            return False
        return super().has_delete_permission(request, obj)

    def delete_queryset(self, request, queryset):
        if queryset.filter(**{self.completed_flag: True}).exists():
            raise PermissionDenied("Yakunlangan hujjatni o'chirib bo'lmaydi.")
        super().delete_queryset(request, queryset)


@admin.register(models.Warehouse)
class WarehouseAdmin(BaseModelAdmin):
    search_fields = ("id", "product__name")
    list_display_links = ("id", "product")
    list_display = ("id", "product", "category", "quantity", "sell_price")
    list_editable = ("category", "quantity", "sell_price")


@admin.register(models.DocPurchase)
class DocPurchaseAdmin(CompletedDocumentAdmin):
    completed_flag = "writen_to_warehouse"
    list_filter = ("added_at",)
    list_display_links = ("id", "supplier")
    list_display = ("id", "supplier", "added_at")


@admin.register(models.DocPurchaseItem)
class DocPurchaseItemAdmin(BaseModelAdmin):
    list_editable = ("category",)
    list_filter = ("added_at", "category")
    list_display_links = ("id", "doc_purchase")
    list_display = ("id", "doc_purchase", "category", "product", "quantity", "purchase_price")


@admin.register(models.DocPurchaseReturn)
class DocPurchaseReturnAdmin(CompletedDocumentAdmin):
    completed_flag = "returned"


@admin.register(models.DocPurchaseReturnItem)
class DocPurchaseReturnItemAdmin(BaseModelAdmin):
    pass


@admin.register(models.ProductResidual)
class ProductResidualAdmin(BaseModelAdmin):
    list_filter = ("product",)
    list_display_links = ("id", "party")
    list_display = ("id", "party", "product", "quantity")

    def has_change_permission(self, request, obj=None):
        # stock is changed only by documents; a residual is a history row and stays read-only
        return False


@admin.register(models.DocOrder)
class DocOrderAdmin(CompletedDocumentAdmin):
    completed_flag = "is_completed"
    list_display = ("id", "waybill_number", "customer", "added_at")
    list_display_links = ("id", "waybill_number")


@admin.register(models.DocOrderItem)
class DocOrderItemAdmin(BaseModelAdmin):
    list_display = ("id", "doc_order", "category", "product", "quantity", "added_at")
    list_display_links = ("id", "doc_order")
    list_editable = ("category",)


@admin.register(models.DocOrderReturn)
class DocOrderReturnAdmin(CompletedDocumentAdmin):
    completed_flag = "returned"
    list_display = ("id", "doc_order", "status", "added_at")
    list_display_links = ("id", "doc_order")


@admin.register(models.DocOrderReturnItem)
class DocOrderReturnItemAdmin(BaseModelAdmin):
    pass
