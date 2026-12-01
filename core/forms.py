from django.utils import timezone
from django import forms
from django.db.models import Sum
from django.db.models.functions import Coalesce
from .models import Category, Product
from django import forms
from django.contrib.auth import password_validation
from django.contrib.auth.forms import SetPasswordForm
from django.core.exceptions import ValidationError
from django.db.models import Sum
from django.db.models.functions import Coalesce
from .models import Category, ConsultationRequest, Product, StoreSettings, User
from .models import Category, Product, User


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

class PinForm(forms.Form):
    current_password = forms.CharField(
        label="Your account password",
        widget=forms.PasswordInput(attrs={"class": "inp", "autocomplete": "current-password"}),
    )
    new_pin = forms.RegexField(
        regex=r"^\d{4,6}$",
        label="New PIN (4 to 6 digits)",
        error_messages={"invalid": "Use 4 to 6 digits, numbers only."},
        widget=forms.PasswordInput(
            attrs={"class": "inp", "inputmode": "numeric", "autocomplete": "off", "maxlength": "6"}
        ),
    )
    confirm_pin = forms.CharField(
        label="Confirm PIN",
        widget=forms.PasswordInput(
            attrs={"class": "inp", "inputmode": "numeric", "autocomplete": "off", "maxlength": "6"}
        ),
    )

    def clean(self):
        data = super().clean()
        if data.get("new_pin") and data.get("new_pin") != data.get("confirm_pin"):
            self.add_error("confirm_pin", "The two PINs do not match.")
        return data

class UserAddForm(StyledModelForm):
    password1 = forms.CharField(
        label="Password",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    password2 = forms.CharField(
        label="Confirm password",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    class Meta:
        model = User
        fields = ["username", "first_name", "last_name", "role"]

    def clean(self):
        data = super().clean()
        p1, p2 = data.get("password1"), data.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", "The two passwords do not match.")
        elif p1:
            try:
                password_validation.validate_password(p1, self.instance)
            except ValidationError as e:
                self.add_error("password1", e)
        return data

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_password(self.cleaned_data["password1"])
        if commit:
            user.save()
        return user


class UserEditForm(StyledModelForm):
    class Meta:
        model = User
        fields = ["first_name", "last_name", "role", "is_active"]
        labels = {"is_active": "Active (can sign in)"}

    def __init__(self, *args, editing_self=False, **kwargs):
        super().__init__(*args, **kwargs)
        if editing_self:
            # Disabled fields ignore anything sent by the browser
            for name in ("role", "is_active"):
                self.fields[name].disabled = True
                self.fields[name].help_text = (
                    "You cannot change your own role or deactivate yourself."
                )


class AdminSetPasswordForm(SetPasswordForm):
    """An admin choosing a new password for someone."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "inp"

class StoreSettingsForm(StyledModelForm):
    class Meta:
        model = StoreSettings
        fields = ["store_name", "address", "phone", "tin", "receipt_footer"]
        labels = {
            "store_name": "Store name",
            "tin": "TIN (tax ID, optional)",
            "receipt_footer": "Message at the bottom of receipts",
        }

class ConsultationForm(StyledModelForm):
    """Public 'Book a consultation' form."""

    class Meta:
        model = ConsultationRequest
        fields = ["full_name", "email", "business_name", "phone", "preferred_date", "message"]
        labels = {
            "full_name": "Full name",
            "email": "Email",
            "business_name": "Business name (optional)",
            "phone": "Phone (optional)",
            "preferred_date": "Preferred demo date (optional)",
            "message": "What would you like to see? (optional)",
        }
        widgets = {
            "preferred_date": forms.DateInput(attrs={"type": "date"}),
            "message": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["full_name"].widget.attrs.update(autocomplete="name", autofocus=True)
        self.fields["email"].widget.attrs["autocomplete"] = "email"
        self.fields["phone"].widget.attrs["autocomplete"] = "tel"
        self.fields["preferred_date"].widget.attrs["min"] = timezone.localdate().isoformat()

    def clean_preferred_date(self):
        day = self.cleaned_data.get("preferred_date")
        if day and day < timezone.localdate():
            raise ValidationError("Please pick today or a later date.")
        return day
