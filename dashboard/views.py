from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.db.models.functions import Coalesce, TruncDate
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST

from catalog.models import Category, Product, ProductVariant
from orders.models import Order

from .decorators import staff_required
from .forms import CategoryForm, ImageFormSet, OrderStatusForm, ProductForm, VariantFormSet, allowed_next_statuses

User = get_user_model()
PER_PAGE = 15
# The storefront navigation links straight to these four pages, so they can't be deleted.
PROTECTED_CATEGORY_SLUGS = {"clothing", "shoes", "watches", "accessories"}


def low_stock_limit():
    return getattr(settings, "LOW_STOCK_THRESHOLD", 5)


def paginate(request, queryset, per_page=PER_PAGE):
    paginator = Paginator(queryset, per_page)
    page = paginator.get_page(request.GET.get("page"))
    links = [None if n == paginator.ELLIPSIS else n
             for n in paginator.get_elided_page_range(page.number, on_each_side=1, on_ends=1)]
    return page, links


def back_to(request, fallback):
    """Return to the page the action came from, but never to another site."""
    target = request.POST.get("next", "")
    if target and url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}):
        return redirect(target)
    return redirect(fallback)


# ---------------------------------------------------------------- Dashboard

@staff_required
def index(request):
    today = timezone.localdate()
    live_orders = Order.objects.exclude(status=Order.CANCELLED)
    limit = low_stock_limit()

    # Sales for the last 7 days, drawn as simple bars
    start = today - timedelta(days=6)
    per_day = {
        row["day"]: row["total"]
        for row in live_orders.filter(created_at__date__gte=start)
        .annotate(day=TruncDate("created_at")).values("day").annotate(total=Sum("total"))
    }
    days = [start + timedelta(days=i) for i in range(7)]
    peak = max([per_day.get(d, Decimal("0")) for d in days] + [Decimal("0")])
    chart = [{
        "label": d.strftime("%a"), "date": d, "total": per_day.get(d, Decimal("0")),
        "height": int(per_day.get(d, Decimal("0")) / peak * 100) if peak else 0,
    } for d in days]

    counts = dict(Order.objects.values_list("status").annotate(n=Count("id")))
    status_rows = [{"key": key, "label": label, "count": counts.get(key, 0)} for key, label in Order.STATUS_CHOICES]

    low_variants = ProductVariant.objects.filter(stock__lte=limit, product__is_active=True)
    context = {
        "revenue": live_orders.aggregate(t=Sum("total"))["t"] or Decimal("0"),
        "orders_total": Order.objects.count(),
        "orders_today": Order.objects.filter(created_at__date=today).count(),
        "pending_orders": counts.get(Order.PENDING, 0),
        "customers": User.objects.filter(is_staff=False).count(),
        "products_active": Product.objects.filter(is_active=True).count(),
        "low_stock_count": low_variants.count(),
        "low_variants": low_variants.select_related("product").order_by("stock", "product__name")[:8],
        "low_stock_limit": limit,
        "chart": chart, "chart_total": sum(row["total"] for row in chart),
        "status_rows": status_rows,
        "recent_orders": Order.objects.select_related("user")[:8],
        "top_products": Product.objects.filter(sales_count__gt=0).order_by("-sales_count")[:5],
    }
    return render(request, "dashboard/index.html", context)


# ---------------------------------------------------------------- Products

PRODUCT_SORTS = {"newest": "-created_at", "name": "name", "price": "price", "-price": "-price", "stock": "stock_total"}


@staff_required
def product_list(request):
    limit = low_stock_limit()
    products = (Product.objects.select_related("category", "category__parent").prefetch_related("images")
                .annotate(stock_total=Coalesce(Sum("variants__stock"), 0)))

    q = request.GET.get("q", "").strip()
    if q:
        products = products.filter(Q(name__icontains=q) | Q(brand__icontains=q))
    category = request.GET.get("category", "")
    if category.isdigit():
        products = products.filter(Q(category_id=category) | Q(category__parent_id=category))
    state = request.GET.get("state", "")
    if state == "active":
        products = products.filter(is_active=True)
    elif state == "hidden":
        products = products.filter(is_active=False)
    elif state == "featured":
        products = products.filter(is_featured=True)
    stock = request.GET.get("stock", "")
    if stock == "out":
        products = products.filter(stock_total=0)
    elif stock == "low":
        products = products.filter(stock_total__gt=0, stock_total__lte=limit)

    sort = request.GET.get("sort", "newest")
    products = products.order_by(PRODUCT_SORTS.get(sort, "-created_at"), "-id")

    page, links = paginate(request, products)
    return render(request, "dashboard/product_list.html", {
        "page_obj": page, "page_links": links, "low_stock_limit": limit,
        "categories": Category.objects.select_related("parent").order_by("parent__name", "name"),
        "filters": {"q": q, "category": category, "state": state, "stock": stock, "sort": sort},
        "has_filters": bool(q or category or state or stock),
    })


@staff_required
def product_edit(request, pk=None):
    product = get_object_or_404(Product, pk=pk) if pk else None
    posted = request.method == "POST"
    form = ProductForm(request.POST if posted else None, instance=product)
    images = ImageFormSet(request.POST if posted else None, request.FILES if posted else None,
                          instance=product, prefix="images")
    variants = VariantFormSet(request.POST if posted else None, instance=product, prefix="variants")

    if posted:
        valid = all([form.is_valid(), images.is_valid(), variants.is_valid()])  # validate all three so every error shows
        if valid:
            with transaction.atomic():
                saved = form.save()
                images.instance = saved
                images.save()
                variants.instance = saved
                variants.save()
            verb = "updated" if product else "added"
            messages.success(request, f"{saved.name} was {verb}.")
            if not saved.variants.exists():
                messages.warning(request, "This product has no sizes or colours yet, so customers can't buy it. Add at least one variant with stock.")
            return redirect("dashboard:product_list")
        messages.error(request, "Please fix the highlighted fields and save again.")

    return render(request, "dashboard/product_form.html", {
        "form": form, "images": images, "variants": variants, "product": product,
    })


@staff_required
def product_delete(request, pk):
    product = get_object_or_404(Product, pk=pk)
    if request.method == "POST":
        name = product.name
        product.delete()  # past orders keep their own copy of the name and price
        messages.success(request, f"{name} was deleted.")
        return redirect("dashboard:product_list")
    return render(request, "dashboard/product_confirm_delete.html", {"product": product})


@staff_required
@require_POST
def product_toggle(request, pk, field):
    if field not in ("is_active", "is_featured"):
        return redirect("dashboard:product_list")
    product = get_object_or_404(Product, pk=pk)
    setattr(product, field, not getattr(product, field))
    product.save(update_fields=[field, "updated_at"])
    if field == "is_active":
        messages.success(request, f"{product.name} is now {'visible' if product.is_active else 'hidden'} in the shop.")
    else:
        messages.success(request, f"{product.name} {'is now' if product.is_featured else 'is no longer'} featured.")
    return back_to(request, "dashboard:product_list")


# ---------------------------------------------------------------- Categories

@staff_required
def category_list(request):
    mains = (Category.objects.filter(parent__isnull=True)
             .prefetch_related("children").annotate(product_total=Count("products", distinct=True)))
    child_counts = dict(Category.objects.filter(parent__isnull=False).values_list("id").annotate(n=Count("products")))
    rows = []
    for main in mains:
        children = [{"obj": c, "products": child_counts.get(c.id, 0)} for c in main.children.all()]
        rows.append({"obj": main, "products": main.product_total + sum(c["products"] for c in children),
                     "children": children, "protected": main.slug in PROTECTED_CATEGORY_SLUGS})
    return render(request, "dashboard/category_list.html", {"rows": rows})


@staff_required
def category_edit(request, pk=None):
    category = get_object_or_404(Category, pk=pk) if pk else None
    form = CategoryForm(request.POST or None, instance=category)
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        messages.success(request, f"{saved.name} was {'updated' if category else 'added'}.")
        return redirect("dashboard:category_list")
    return render(request, "dashboard/category_form.html", {"form": form, "category": category})


@staff_required
def category_delete(request, pk):
    category = get_object_or_404(Category, pk=pk)
    product_count = category.products.count()
    child_count = category.children.count()
    protected = category.parent_id is None and category.slug in PROTECTED_CATEGORY_SLUGS
    blocked = protected or product_count or child_count
    if request.method == "POST":
        if blocked:
            messages.error(request, "This category can't be deleted.")
        else:
            name = category.name
            category.delete()
            messages.success(request, f"{name} was deleted.")
            return redirect("dashboard:category_list")
    return render(request, "dashboard/category_confirm_delete.html", {
        "category": category, "product_count": product_count, "child_count": child_count,
        "protected": protected, "blocked": blocked,
    })


# ---------------------------------------------------------------- Orders

@staff_required
def order_list(request):
    orders = Order.objects.select_related("user").prefetch_related("items")
    q = request.GET.get("q", "").strip()
    if q:
        orders = orders.filter(Q(number__icontains=q) | Q(email__icontains=q) | Q(full_name__icontains=q))
    status = request.GET.get("status", "")
    if status in dict(Order.STATUS_CHOICES):
        orders = orders.filter(status=status)
    payment = request.GET.get("payment", "")
    if payment in dict(Order.PAYMENT_STATUS_CHOICES):
        orders = orders.filter(payment_status=payment)
    date_from = parse_date(request.GET.get("from", "") or "")
    date_to = parse_date(request.GET.get("to", "") or "")
    if date_from:
        orders = orders.filter(created_at__date__gte=date_from)
    if date_to:
        orders = orders.filter(created_at__date__lte=date_to)

    counts = dict(Order.objects.values_list("status").annotate(n=Count("id")))
    tabs = [{"key": "", "label": "All", "count": sum(counts.values())}] + [
        {"key": key, "label": label, "count": counts.get(key, 0)} for key, label in Order.STATUS_CHOICES]
    page, links = paginate(request, orders)
    return render(request, "dashboard/order_list.html", {
        "page_obj": page, "page_links": links, "tabs": tabs,
        "payment_choices": Order.PAYMENT_STATUS_CHOICES,
        "filters": {"q": q, "status": status, "payment": payment,
                    "from": request.GET.get("from", ""), "to": request.GET.get("to", "")},
        "has_filters": bool(q or payment or date_from or date_to),
    })


@staff_required
def order_detail(request, number):
    order = get_object_or_404(Order.objects.select_related("user").prefetch_related("items__product__images", "events"), number=number)
    form = OrderStatusForm(order=order)
    return render(request, "dashboard/order_detail.html", {
        "order": order, "form": form, "can_update": bool(allowed_next_statuses(order)),
    })


@staff_required
@require_POST
def order_status(request, number):
    order = get_object_or_404(Order, number=number)
    form = OrderStatusForm(request.POST, order=order)
    if not allowed_next_statuses(order):
        messages.error(request, f"Order {order.number} is {order.get_status_display().lower()} and can't be changed.")
    elif form.is_valid():
        new_status = form.cleaned_data["status"]
        note = form.cleaned_data["note"] or "Updated by staff"
        order.set_status(new_status, note=note)
        messages.success(request, f"Order {order.number} is now {order.get_status_display().lower()}.")
    else:
        messages.error(request, "Choose a valid next status for this order.")
    return redirect("dashboard:order_detail", number=order.number)


# ---------------------------------------------------------------- Users

def can_manage(actor, target):
    """Staff can deactivate customers. Only superusers can change other staff. Nobody can touch themselves or a superuser here."""
    if actor.pk == target.pk or target.is_superuser:
        return False
    if target.is_staff:
        return actor.is_superuser
    return True


@staff_required
def user_list(request):
    non_cancelled = [s for s, _ in Order.STATUS_CHOICES if s != Order.CANCELLED]
    users = User.objects.annotate(
        order_count=Count("orders", distinct=True),
        spent=Sum("orders__total", filter=Q(orders__status__in=non_cancelled)),
    )
    q = request.GET.get("q", "").strip()
    if q:
        users = users.filter(Q(email__icontains=q) | Q(username__icontains=q)
                             | Q(first_name__icontains=q) | Q(last_name__icontains=q))
    role = request.GET.get("role", "")
    if role == "customers":
        users = users.filter(is_staff=False)
    elif role == "staff":
        users = users.filter(is_staff=True)
    state = request.GET.get("state", "")
    if state == "active":
        users = users.filter(is_active=True)
    elif state == "inactive":
        users = users.filter(is_active=False)
    page, links = paginate(request, users.order_by("-date_joined", "-id"))
    return render(request, "dashboard/user_list.html", {
        "page_obj": page, "page_links": links,
        "filters": {"q": q, "role": role, "state": state}, "has_filters": bool(q or role or state),
    })


@staff_required
def user_detail(request, pk):
    person = get_object_or_404(User.objects.prefetch_related("addresses"), pk=pk)
    orders = person.orders.exclude(status=Order.CANCELLED)
    return render(request, "dashboard/user_detail.html", {
        "person": person, "addresses": person.addresses.all(),
        "recent_orders": person.orders.all()[:8],
        "order_total": person.orders.count(),
        "spent": orders.aggregate(t=Sum("total"))["t"] or Decimal("0"),
        "can_manage": can_manage(request.user, person),
    })


@staff_required
@require_POST
def user_toggle(request, pk, what):
    person = get_object_or_404(User, pk=pk)
    if what not in ("active", "staff") or not can_manage(request.user, person):
        messages.error(request, "You can't change this account.")
        return redirect("dashboard:user_detail", pk=person.pk)
    if what == "staff" and not request.user.is_superuser:
        messages.error(request, "Only a superuser can give or remove staff access.")
        return redirect("dashboard:user_detail", pk=person.pk)
    name = person.get_full_name() or person.email or person.username
    if what == "active":
        person.is_active = not person.is_active
        person.save(update_fields=["is_active"])
        messages.success(request, f"{name} was {'reactivated' if person.is_active else 'deactivated'}.")
    else:
        person.is_staff = not person.is_staff
        person.save(update_fields=["is_staff"])
        messages.success(request, f"{name} {'now has' if person.is_staff else 'no longer has'} staff access.")
    return redirect("dashboard:user_detail", pk=person.pk)
