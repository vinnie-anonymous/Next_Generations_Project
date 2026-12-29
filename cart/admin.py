from django.contrib import admin

from .models import Coupon


@admin.register(Coupon)
class CouponAdmin(admin.ModelAdmin):
    list_display = ("code", "kind", "value", "min_subtotal", "first_order_only", "is_active", "times_used", "usage_limit")
    list_filter = ("kind", "is_active", "first_order_only")
    search_fields = ("code",)
