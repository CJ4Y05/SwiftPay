from django import forms
from django.db.models import Sum
from django.db.models.functions import Coalesce
from .models import Category, Product


class StyledModelForm(forms.ModelForm):
    """Gives every input the app's .inp style."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if not isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs["class"] = "inp"


class ProductForm(StyledModelForm):
    class Meta:
        model = Product
        fields = [
            "name", "sku", "barcode", "category",
            "price", "reorder_level", "expiry_date", "active",
        ]
        labels = {
            "sku": "SKU",
            "reorder_level": "Reorder level",
            "expiry_date": "Expiry date (optional)",
            "active": "Active (can be sold)",
        }
        help_texts = {
            "price": "Selling price, VAT included.",
            "reorder_level": "Shows a low-stock warning at or below this number.",
        }
        widgets = {
            "expiry_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }

    def clean_price(self):
        price = self.cleaned_data["price"]
        if price <= 0:
            raise forms.ValidationError("Price must be more than zero.")
        return price

    def clean_barcode(self):
        barcode = self.cleaned_data["barcode"].strip()
        taken = Product.objects.filter(barcode=barcode).exclude(pk=self.instance.pk)
        if barcode and taken.exists():
            raise forms.ValidationError("Another product already uses this barcode.")
        return barcode


class CategoryForm(StyledModelForm):
    class Meta:
        model = Category
        fields = ["name"]


class ProductChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f"{obj.name} ({obj.sku}) · {obj.stock_qty} in stock"


class StockForm(forms.Form):
    REASON_CHOICES = [
        ("restock", "Stock in (delivery or restock)"),
        ("return", "Customer return (adds stock)"),
        ("damaged", "Remove: damaged"),
        ("expired", "Remove: expired"),
    ]

    product = ProductChoiceField(
        queryset=Product.objects.filter(active=True)
        .annotate(stock_qty=Coalesce(Sum("movements__quantity"), 0))
        .order_by("name")
    )
    reason = forms.ChoiceField(choices=REASON_CHOICES)
    quantity = forms.IntegerField(min_value=1)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "inp"