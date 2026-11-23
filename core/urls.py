from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("login/", auth_views.LoginView.as_view(), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("inventory/", views.inventory, name="inventory"),
    path("checkout/", views.checkout, name="checkout"),
    path("checkout/pay/", views.pay, name="pay"),
    path("products/", views.product_list, name="product_list"),
    path("products/new/", views.product_form, name="product_add"),
    path("products/<int:pk>/edit/", views.product_form, name="product_edit"),
    path("categories/add/", views.category_add, name="category_add"),
    path("inventory/stock/", views.stock_in, name="stock_in"),
    path("transactions/", views.transactions, name="transactions"),
    path("audit/", views.audit_log, name="audit_log"),
    path("transactions/<int:pk>/request/", views.void_refund_request, name="void_refund_request"),
]