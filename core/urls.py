from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

urlpatterns = [
    path("", views.landing, name="landing"),
    path("dashboard/", views.dashboard, name="dashboard"),
    path("login/", views.ThrottledLoginView.as_view(), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("book-consultation/", views.book_consultation, name="book_consultation"),
    path("privacy/", views.privacy, name="privacy"),
    path("inventory/", views.inventory, name="inventory"),
    path("checkout/", views.checkout, name="checkout"),
    path("checkout/pay/", views.pay, name="pay"),
    path("products/", views.product_list, name="product_list"),
    path("products/new/", views.product_form, name="product_add"),
    path("products/<int:pk>/edit/", views.product_form, name="product_edit"),
    path("categories/add/", views.category_add, name="category_add"),
    path("categories/<int:pk>/delete/", views.category_delete, name="category_delete"),
    path("inventory/stock/", views.stock_in, name="stock_in"),
    path("transactions/", views.transactions, name="transactions"),
    path("audit/", views.audit_log, name="audit_log"),
    path("transactions/<int:pk>/request/", views.void_refund_request, name="void_refund_request"),
    path("voids/", views.voids, name="voids"),
    path("voids/<int:pk>/approve/", views.request_approve, name="request_approve"),
    path("voids/<int:pk>/reject/", views.request_reject, name="request_reject"),
    path("settings/", views.settings_page, name="settings"),
    path("users/", views.users_list, name="users_list"),
    path("users/new/", views.user_add, name="user_add"),
    path("users/<int:pk>/edit/", views.user_edit, name="user_edit"),
    path("users/<int:pk>/password/", views.user_password, name="user_password"),
    path("receipts/", views.receipts, name="receipts"),
    path("receipts/<int:pk>/", views.receipt, name="receipt"),
    
]