from django.contrib import admin

from .models import Order, OrderEvent, OrderItem


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ("product", "variant", "name", "size", "color", "unit_price", "quantity")
    can_delete = False


class OrderEventInline(admin.TabularInline):
    model = OrderEvent
    extra = 0
    readonly_fields = ("status", "note", "created_at")
    can_delete = False


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ("number", "user", "status", "payment_method", "payment_status", "total", "created_at")
    list_filter = ("status", "payment_method", "payment_status")
    search_fields = ("number", "email", "full_name")
    readonly_fields = ("number", "user", "email", "subtotal", "discount", "shipping_cost", "total", "coupon_code", "card_last4", "created_at")
    inlines = [OrderItemInline, OrderEventInline]

    def save_model(self, request, obj, form, change):
        # Route status changes through set_status so stock, payment status and the tracking history stay correct
        if change and "status" in form.changed_data:
            new_status = form.cleaned_data["status"]
            obj.status = form.initial["status"]
            super().save_model(request, obj, form, change)
            obj.set_status(new_status, note="Updated by staff")
        else:
            super().save_model(request, obj, form, change)
