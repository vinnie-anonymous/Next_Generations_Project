from django.db import transaction
from django.db.models import F

from accounts.models import Address
from cart.models import Coupon
from catalog.models import Product, ProductVariant

from .models import Order, OrderEvent, OrderItem
from .payments import PaymentError, charge_card  # noqa: F401  (PaymentError is re-exported for the views)
from .shipping import SHIPPING_METHODS, shipping_cost


class OrderError(Exception):
    pass


@transaction.atomic
def place_order(user, cart, form):
    """Turns the cart into an order. Everything is rolled back if stock runs out or the payment fails."""
    lines = cart.lines()
    summary = cart.summary()
    if not lines:
        raise OrderError("Your cart is empty.")

    locked = {v.pk: v for v in ProductVariant.objects.select_for_update().filter(pk__in=[l.variant.pk for l in lines])}
    for line in lines:
        variant = locked.get(line.variant.pk)
        available = variant.stock if variant else 0
        if available < line.quantity:
            raise OrderError(f"Sorry, only {available} of {line.product.name} left in stock. Please update your cart.")

    data = form.cleaned_data
    method = data["shipping"]
    shipping = shipping_cost(method, summary["total"])
    total = summary["total"] + shipping

    payment_status, last4 = Order.PAY_PENDING, ""
    if data["payment"] == Order.CARD:
        charge_card(data["card_number"], total)  # raises PaymentError when declined
        payment_status, last4 = Order.PAY_PAID, data["card_number"][-4:]

    address = form.address_data()
    order = Order.objects.create(
        user=user, email=user.email, **address,
        shipping_method=method, shipping_label=SHIPPING_METHODS[method]["label"], shipping_cost=shipping,
        estimated_delivery=Order.delivery_date(SHIPPING_METHODS[method]["max_days"]),
        payment_method=data["payment"], payment_status=payment_status, card_last4=last4,
        coupon_code=summary["coupon"].code if summary["coupon"] else "",
        subtotal=summary["subtotal"], discount=summary["discount"], total=total,
    )
    for line in lines:
        variant = line.variant
        OrderItem.objects.create(
            order=order, product=line.product, variant=variant, name=line.product.name,
            size=variant.size, color=variant.color, unit_price=line.unit_price, quantity=line.quantity)
        ProductVariant.objects.filter(pk=variant.pk).update(stock=F("stock") - line.quantity)
        Product.objects.filter(pk=line.product.pk).update(sales_count=F("sales_count") + line.quantity)

    if summary["coupon"]:
        Coupon.objects.filter(pk=summary["coupon"].pk).update(times_used=F("times_used") + 1)
    OrderEvent.objects.create(order=order, status=Order.PENDING, note="Order placed")

    if form.chosen is None and data.get("save_address"):
        Address.objects.create(user=user, **address)

    cart.clear()
    return order
