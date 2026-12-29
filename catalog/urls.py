from django.urls import path

from . import views

app_name = "catalog"

urlpatterns = [
    path("shop/", views.shop, name="shop"),
    path("search/", views.search, name="search"),
    path("clothing/", views.category_page, {"slug": "clothing"}, name="clothing"),
    path("shoes/", views.category_page, {"slug": "shoes"}, name="shoes"),
    path("watches/", views.category_page, {"slug": "watches"}, name="watches"),
    path("accessories/", views.category_page, {"slug": "accessories"}, name="accessories"),
    path("category/<slug:slug>/", views.category_page, name="category"),
    path("product/<slug:slug>/", views.product_detail, name="product_detail"),
]
