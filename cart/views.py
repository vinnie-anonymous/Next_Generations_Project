from decimal import Decimal

from django.conf import settings
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from catalog.models import Product, ProductVariant

from .cart import COUPON_KEY, Cart
from .models import Coupon


def _to_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def cart_detail(request):
    cart = Cart(request)
    lines = cart.lines()
    if cart.adjusted:
        messages.warning(request, "Some items changed availability, so we updated your cart.")
    summary = cart.summary()
    remaining = max(Decimal(str(settings.FREE_SHIPPING_THRESHOLD)) - summary["total"], Decimal("0"))
    return render(request, "cart/cart.html", {"lines": lines, "summary": summary, "free_ship_remaining": remaining})


@require_POST
def cart_add(request):
    product = get_object_or_404(Product, pk=_to_int(request.POST.get("product_id")), is_active=True)
    variant = ProductVariant.objects.filter(pk=_to_int(request.POST.get("variant_id")), product=product).first()
    if variant is None:
        messages.error(request, "Please choose your options before adding to cart.")
        return redirect(product)
    if variant.stock < 1:
        messages.error(request, "Sorry, that option is out of stock.")
        return redirect(product)
    Cart(request).add(variant, max(1, _to_int(request.POST.get("quantity"), 1)))
    messages.success(request, f"{product.name} was added to your cart.")
    return redirect("cart:detail")


@require_POST
def cart_update(request, variant_id):
    variant = get_object_or_404(ProductVariant, pk=variant_id)
    Cart(request).set_quantity(variant, _to_int(request.POST.get("quantity"), 1))
    return redirect("cart:detail")


@require_POST
def cart_remove(request, variant_id):
    Cart(request).remove(variant_id)
    messages.success(request, "Item removed from your cart.")
    return redirect("cart:detail")


@require_POST
def coupon_apply(request):
    cart = Cart(request)
    code = request.POST.get("code", "").strip()
    coupon = Coupon.objects.filter(code__iexact=code).first() if code else None
    error = coupon.error_for(cart.summary()["subtotal"], request.user) if coupon else "That code isn't valid."
    if error:
        messages.error(request, error)
    else:
        request.session[COUPON_KEY] = coupon.code
        messages.success(request, f"Code {coupon.code} applied.")
    return redirect("cart:detail")


@require_POST
def coupon_remove(request):
    request.session.pop(COUPON_KEY, None)
    messages.success(request, "Code removed.")
    return redirect("cart:detail")
