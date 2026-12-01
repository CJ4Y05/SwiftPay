from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import AuditLog, Category, Payment, Product, Sale, SaleItem, StockMovement, User
from .models import Category, Product, StockMovement, User

from .models import (
    AuditLog, Category, ConsultationRequest, Payment, Product, Sale, SaleItem, StockMovement, User, VoidRefund,
)


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (("SwiftPay", {"fields": ("role",)}),)
    add_fieldsets = UserAdmin.add_fieldsets + (("SwiftPay", {"fields": ("role",)}),)
    list_display = ("username", "role", "is_active")


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name",)


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("name", "sku", "category", "price", "stock", "active")
    list_filter = ("category", "active")
    search_fields = ("name", "sku", "barcode")


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = ("product", "quantity", "reason", "user", "created_at")
    list_filter = ("reason",)

@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "username", "action", "reference", "details", "ip")
    list_filter = ("action",)
    search_fields = ("username", "reference", "details")

    # Nobody adds, edits, or deletes audit entries by hand
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

@admin.register(VoidRefund)
class VoidRefundAdmin(admin.ModelAdmin):
    list_display = ("sale", "kind", "status", "requested_by", "decided_by", "created_at")
    list_filter = ("kind", "status")

    # Requests are made and decided through the app, never by hand
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

@admin.register(ConsultationRequest)
class ConsultationRequestAdmin(admin.ModelAdmin):
    list_display = ("full_name", "email", "business_name", "preferred_date", "created_at", "contacted")
    list_filter = ("contacted", "created_at")
    list_editable = ("contacted",)
    search_fields = ("full_name", "email", "business_name")
    readonly_fields = ("created_at",)
