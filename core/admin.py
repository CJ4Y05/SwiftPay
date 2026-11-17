from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import Category, Product, StockMovement, User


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