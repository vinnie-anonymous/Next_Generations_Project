from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from cart.cart import Cart

from .forms import CheckoutForm
from .models import Order
from .services import OrderError, PaymentError, place_order
from .shipping import SHIPPING_METHODS, shipping_cost


def _own_order(request, number):
    queryset = Order.objects.prefetch_related("items__product__images", "events")
    return get_object_or_404(queryset, number=number, user=request.user)


@login_required
def checkout(request):
    cart = Cart(request)
    lines = cart.lines()
    if not lines:
        messages.info(request, "Your cart is empty.")
        return redirect("cart:detail")
    if cart.adjusted:
        messages.warning(request, "Some items changed availability, so we updated your cart. Please check it before paying.")
        return redirect("cart:detail")

    summary = cart.summary()
    form = CheckoutForm(request.POST or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        try:
            order = place_order(request.user, cart, form)
        except PaymentError as error:
            form.add_error(None, str(error))
        except OrderError as error:
            messages.error(request, str(error))
            return redirect("cart:detail")
        else:
            return redirect("orders:confirmation", number=order.number)

    options = []
    for key, method in SHIPPING_METHODS.items():
        cost = shipping_cost(key, summary["total"])
        options.append({"key": key, "label": method["label"], "days": method["days"], "cost": cost, "free": cost == 0})
    return render(request, "orders/checkout.html", {
        "form": form, "lines": lines, "summary": summary, "shipping_options": options,
    })


@login_required
def confirmation(request, number):
    return render(request, "orders/confirmation.html", {"order": _own_order(request, number)})


@login_required
def order_list(request):
    orders = Order.objects.filter(user=request.user).prefetch_related("items")
    page = Paginator(orders, 10).get_page(request.GET.get("page"))
    return render(request, "orders/order_list.html", {"page_obj": page})


@login_required
def order_detail(request, number):
    """Order tracking page: step-by-step status plus the order's contents."""
    order = _own_order(request, number)
    steps = []
    if order.status != Order.CANCELLED:
        labels = dict(Order.STATUS_CHOICES)
        dates = {event.status: event.created_at for event in order.events.all()}
        current = Order.FLOW.index(order.status)
        for index, status in enumerate(Order.FLOW):
            done = index < current or order.status == Order.DELIVERED
            steps.append({
                "label": labels[status], "date": dates.get(status),
                "state": "done" if done else "current" if index == current else "upcoming",
            })
    return render(request, "orders/order_detail.html", {"order": order, "steps": steps})


@login_required
@require_POST
def order_cancel(request, number):
    order = _own_order(request, number)
    if not order.is_cancellable:
        messages.error(request, "This order can no longer be cancelled. Please contact us for help.")
    else:
        order.set_status(Order.CANCELLED, note="Cancelled by customer")
        messages.success(request, f"Order {order.number} was cancelled.")
    return redirect(order)
