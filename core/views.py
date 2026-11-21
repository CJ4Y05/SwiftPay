import json
import math
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, DecimalField, F, Q, Sum, Value
from django.db.models.functions import Coalesce, TruncDate
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import CategoryForm, ProductForm, StockForm
from .models import Category, Payment, Product, Sale, SaleItem, StockMovement, User
from .permissions import role_required
from .services import (
    CheckoutError,
    StockError,
    create_sale,
    receipt_is_valid,
    record_stock_change,
)

PLOT_HEIGHT_PX = 200  # height of the bar chart area
CHART_COLORS = ["var(--accent)", "var(--green)", "var(--green-soft)"]


def active_products():
    """Active products, each with a stock_qty number added by annotate."""
    return (
        Product.objects.filter(active=True)
        .select_related("category")
        .annotate(stock_qty=Coalesce(Sum("movements__quantity"), 0))
    )


def stock_status(product, today, soon):
    """Return (label, css class) for one product's status chip."""
    if product.expiry_date and product.expiry_date < today:
        return "Expired", "red"
    if product.stock_qty <= 0:
        return "Out of stock", "red"
    if product.expiry_date and product.expiry_date <= soon:
        days = (product.expiry_date - today).days
        if days == 0:
            return "Expires today", "red"
        return f"Expires in {days} day{'s' if days != 1 else ''}", "red"
    if product.stock_qty <= product.reorder_level:
        return "Low stock", "yellow"
    return "In stock", ""


# ---------- Dashboard helpers ----------

def change_label(today, yesterday, higher_is_good=True):
    """Compare today with yesterday. Returns (text, is_bad)."""
    if not yesterday:
        if not today:
            return "—", False
        return "New", not higher_is_good
    change = (today - yesterday) / yesterday * 100
    if change == 0:
        return "0.0%", False
    went_up = change > 0
    return f"{change:+.1f}%", (not went_up if higher_is_good else went_up)


def day_totals(day):
    """Sales numbers for one calendar day."""
    completed = Sale.Status.COMPLETED
    sums = Sale.objects.filter(created_at__date=day, status=completed).aggregate(
        revenue=Coalesce(
            Sum("total"), Value(Decimal("0")), output_field=DecimalField()
        ),
        count=Count("id"),
    )
    items = SaleItem.objects.filter(
        sale__created_at__date=day, sale__status=completed
    ).aggregate(n=Coalesce(Sum("quantity"), 0))["n"]
    voids = Sale.objects.filter(
        created_at__date=day,
        status__in=[Sale.Status.VOIDED, Sale.Status.REFUNDED],
    ).count()
    return {
        "revenue": sums["revenue"],
        "count": sums["count"],
        "items": items,
        "voids": voids,
    }


def chart_top(max_value):
    """A tidy number for the top of the chart whose quarters are also tidy."""
    value = max(float(max_value), 1.0)
    magnitude = 10 ** math.floor(math.log10(value))
    return next(m * magnitude for m in (1, 2, 4, 8, 10) if m * magnitude >= value)


def axis_label(amount):
    if amount >= 1000:
        return f"₱{amount / 1000:g}K"
    return f"₱{amount:g}"


def category_counts(day):
    """{category name: items sold} for one day, biggest first."""
    rows = (
        SaleItem.objects.filter(
            sale__created_at__date=day, sale__status=Sale.Status.COMPLETED
        )
        .values("product__category__name")
        .annotate(count=Sum("quantity"))
        .order_by("-count")
    )
    return {r["product__category__name"]: r["count"] for r in rows}


def real_dashboard():
    today = timezone.localdate()
    yesterday = today - timedelta(days=1)
    now_totals, before = day_totals(today), day_totals(yesterday)

    # --- KPI cards ---
    def kpi(key, text, higher_is_good=True):
        label, bad = change_label(now_totals[key], before[key], higher_is_good)
        return {"value": text, "change": label, "bad": bad}

    kpis = {
        "sales": kpi("revenue", f"₱{now_totals['revenue']:,.2f}"),
        "transactions": kpi("count", f"{now_totals['count']:,}"),
        "items_sold": kpi("items", f"{now_totals['items']:,}"),
        "voids": kpi("voids", f"{now_totals['voids']:,}", higher_is_good=False),
    }

    # --- Sales vs. target, Monday to Sunday of this week ---
    target = Decimal(getattr(settings, "DAILY_SALES_TARGET", 20000))
    monday = today - timedelta(days=today.weekday())
    days = [monday + timedelta(days=i) for i in range(7)]
    per_day = dict(
        Sale.objects.filter(
            status=Sale.Status.COMPLETED,
            created_at__date__gte=days[0],
            created_at__date__lte=days[-1],
        )
        .annotate(day=TruncDate("created_at"))
        .values("day")
        .annotate(day_total=Sum("total"))
        .order_by()
        .values_list("day", "day_total")
    )
    sales_by_day = [per_day.get(d, Decimal("0")) for d in days]
    top = chart_top(max([target] + sales_by_day))
    week = [
        {
            "day": d.strftime("%a"),
            "target_px": round(float(target) / top * PLOT_HEIGHT_PX),
            "sales_px": round(float(s) / top * PLOT_HEIGHT_PX),
        }
        for d, s in zip(days, sales_by_day)
    ]
    axis = [axis_label(top * i / 4) for i in (4, 3, 2, 1, 0)]

    # --- Top categories today (items sold) ---
    todays, earlier = category_counts(today), category_counts(yesterday)
    categories = []
    for name, count in list(todays.items())[:3]:
        label, bad = change_label(count, earlier.get(name, 0))
        categories.append(
            {"name": name, "count": count, "change": label, "bad": bad}
        )
    stops, start = [], 0.0
    total_items = sum(c["count"] for c in categories)
    for category, color in zip(categories, CHART_COLORS):
        share = category["count"] / total_items * 100
        stops.append(f"{color} {start:.1f}% {start + share:.1f}%")
        start += share

    # --- Payment methods today ---
    method_rows = (
        Payment.objects.filter(
            sale__created_at__date=today, sale__status=Sale.Status.COMPLETED
        )
        .values("method")
        .annotate(n=Count("id"))
        .order_by("-n")
    )
    total_payments = sum(r["n"] for r in method_rows)
    payments = [
        {
            "name": Payment.Method(r["method"]).label,
            "share": round(r["n"] / total_payments * 100),
        }
        for r in method_rows
    ]

    # --- Receipt integrity: re-check today's receipts ---
    checked = mismatched = 0
    for sale in Sale.objects.filter(created_at__date=today)[:500]:
        checked += 1
        if not receipt_is_valid(sale):
            mismatched += 1

    return {
        "kpis": kpis,
        "week": week,
        "axis": axis,
        "categories": categories,
        "pie_gradient": ", ".join(stops),
        "payments": payments,
        "voids_today": now_totals["voids"],
        "receipts_checked": checked,
        "receipts_mismatched": mismatched,
    }


@login_required
def dashboard(request):
    # Store-wide sales numbers are not for cashiers
    if request.user.role == User.Role.CASHIER and not request.user.is_superuser:
        return redirect("checkout")

    context = real_dashboard()
    context["low_stock_count"] = (
        active_products().filter(stock_qty__lte=F("reorder_level")).count()
    )
    return render(request, "core/dashboard.html", context)


# ---------- Inventory ----------

@login_required
def inventory(request):
    today = timezone.localdate()
    soon = today + timedelta(days=30)
    q = request.GET.get("q", "").strip()

    all_products = active_products()

    # The table can be narrowed by the search box; the cards above it cannot
    products = all_products.order_by("name")
    if q:
        products = products.filter(
            Q(name__icontains=q) | Q(sku__icontains=q) | Q(barcode__icontains=q)
        )

    products = list(products)
    for p in products:
        p.status_label, p.status_class = stock_status(p, today, soon)

    low_stock = all_products.filter(stock_qty__lte=F("reorder_level"))

    context = {
        "products": products,
        "q": q,
        "total_products": all_products.count(),
        "low_stock_count": low_stock.count(),
        # includes items that have already expired
        "expiring_count": all_products.filter(expiry_date__lte=soon).count(),
        "restock": low_stock.order_by("stock_qty")[:5],
    }
    return render(request, "core/inventory.html", context)


# ---------- Checkout ----------

@login_required
def checkout(request):
    context = {
        "products": active_products().order_by("name"),
        "categories": Category.objects.order_by("name"),
    }
    return render(request, "core/checkout.html", context)


@login_required
@require_POST
def pay(request):
    # Auditors can only read. The server checks this, not just the page.
    if request.user.role == User.Role.AUDITOR:
        return JsonResponse({"error": "Your role cannot make sales."}, status=403)

    try:
        data = json.loads(request.body)
        cart, payments = data["cart"], data["payments"]
    except (ValueError, KeyError, TypeError):
        return JsonResponse({"error": "Invalid request."}, status=400)

    if not (
        isinstance(cart, list)
        and isinstance(payments, list)
        and all(isinstance(x, dict) for x in cart + payments)
    ):
        return JsonResponse({"error": "Invalid request."}, status=400)

    try:
        sale, change = create_sale(cashier=request.user, cart=cart, payments=payments)
    except CheckoutError as e:
        return JsonResponse({"error": str(e)}, status=400)

    return JsonResponse(
        {
            "receipt_no": sale.receipt_no,
            "total": str(sale.total),
            "change": str(change),
        }
    )

# ---------- Products ----------

MANAGE_ROLES = (User.Role.ADMIN, User.Role.MANAGER)
VIEW_ROLES = MANAGE_ROLES + (User.Role.AUDITOR,)


@login_required
@role_required(*VIEW_ROLES)
def product_list(request):
    q = request.GET.get("q", "").strip()
    items = (
        Product.objects.select_related("category")
        .annotate(stock_qty=Coalesce(Sum("movements__quantity"), 0))
        .order_by("name")
    )
    if q:
        items = items.filter(
            Q(name__icontains=q) | Q(sku__icontains=q) | Q(barcode__icontains=q)
        )

    context = {
        "products": items,
        "q": q,
        "categories": Category.objects.annotate(n=Count("products")).order_by("name"),
        "can_edit": request.user.is_superuser or request.user.role in MANAGE_ROLES,
    }
    return render(request, "core/product_list.html", context)


@login_required
@role_required(*MANAGE_ROLES)
def product_form(request, pk=None):
    product = get_object_or_404(Product, pk=pk) if pk else None
    form = ProductForm(
        request.POST if request.method == "POST" else None, instance=product
    )
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        messages.success(request, f"{saved.name} saved.")
        return redirect("product_list")
    return render(request, "core/product_form.html", {"form": form, "product": product})


@login_required
@role_required(*MANAGE_ROLES)
@require_POST
def category_add(request):
    form = CategoryForm(request.POST)
    if form.is_valid():
        form.save()
        messages.success(request, f"Category “{form.cleaned_data['name']}” added.")
    else:
        messages.error(request, " ".join(form.errors["name"]))
    return redirect("product_list")

# ---------- Stock In ----------

@login_required
@role_required(*MANAGE_ROLES)
def stock_in(request):
    form = StockForm(request.POST if request.method == "POST" else None)

    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        try:
            record_stock_change(
                request.user, data["product"].pk, data["reason"], data["quantity"]
            )
        except StockError as e:
            form.add_error(None, str(e))
        else:
            messages.success(request, f"Stock updated for {data['product'].name}.")
            return redirect("stock_in")

    recent = StockMovement.objects.select_related("product", "user").order_by(
        "-created_at"
    )[:15]
    return render(request, "core/stock_form.html", {"form": form, "recent": recent})
