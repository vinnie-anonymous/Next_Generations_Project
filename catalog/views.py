import math
import re
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.core.paginator import Paginator
from django.db.models import Avg, Count, Max, Min, Q
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from .forms import ReviewForm
from .models import Category, Product, ProductVariant, Review

PAGE_SIZE = 12

SORTS = {
    "newest": ("Newest", ("-created_at",)),
    "popular": ("Best selling", ("-sales_count", "-created_at")),
    "price_asc": ("Price: low to high", ("effective_price", "-created_at")),
    "price_desc": ("Price: high to low", ("-effective_price", "-created_at")),
    "name": ("Name: A to Z", ("name",)),
}

SIZE_ORDER = ["XXS", "XS", "S", "M", "L", "XL", "XXL", "XXXL"]


def size_key(size):
    """Sort letter sizes first (S, M, L), then numeric sizes (38, 39, 4-5Y)."""
    if size in SIZE_ORDER:
        return (0, SIZE_ORDER.index(size), size)
    match = re.match(r"\d+(\.\d+)?", size)
    if match:
        return (1, float(match.group()), size)
    return (2, 0, size)


def parse_price(value):
    try:
        number = Decimal((value or "").strip())
        return number if number.is_finite() and number >= 0 else None
    except InvalidOperation:
        return None


def _category_nav(request, category, from_path, mode, q):
    """Links for the sidebar category list."""
    base = reverse("catalog:search" if mode == "search" else "catalog:shop")

    def url_for(cat):
        if from_path:
            return cat.get_absolute_url() if cat else reverse("catalog:shop")
        params = {"q": q} if q else {}
        if cat:
            params["category"] = cat.slug
        return f"{base}?{urlencode(params)}" if params else base

    if category is None:
        parent = None
    else:
        parent = category if category.parent_id is None else category.parent
    children = Category.objects.filter(parent=parent, is_active=True)
    all_label = "All products" if parent is None else f"All {parent.name.lower()}"
    rows = [{"name": all_label, "url": url_for(parent), "active": category == parent}]
    rows += [{"name": c.name, "url": url_for(c), "active": c == category} for c in children]
    return rows


def _listing(request, category=None, mode="shop"):
    get = request.GET
    from_path = category is not None
    q = get.get("q", "").strip() if mode == "search" else ""

    if category is None and get.get("category"):
        category = Category.objects.filter(slug=get["category"], is_active=True).first()

    products = Product.objects.filter(is_active=True)
    if category:
        products = products.filter(Q(category=category) | Q(category__parent=category))
    for term in q.split():
        products = products.filter(
            Q(name__icontains=term) | Q(brand__icontains=term)
            | Q(description__icontains=term) | Q(category__name__icontains=term)
        )
    if mode == "search" and not q:
        products = products.none()
    products = products.annotate(effective_price=Coalesce("sale_price", "price"))

    # Filter options come from the products before filters are applied
    variants = ProductVariant.objects.filter(product__in=products.values("pk"))
    sizes = sorted(set(variants.exclude(size="").values_list("size", flat=True)), key=size_key)
    colors = sorted(set(variants.exclude(color="").values_list("color", flat=True)))
    brands = sorted(set(products.exclude(brand="").values_list("brand", flat=True)))
    bounds = products.aggregate(lo=Min("effective_price"), hi=Max("effective_price"))
    price_lo = math.floor(bounds["lo"]) if bounds["lo"] is not None else 0
    price_hi = math.ceil(bounds["hi"]) if bounds["hi"] is not None else 0

    sel_sizes = [s for s in get.getlist("size") if s in sizes]
    sel_colors = [c for c in get.getlist("color") if c in colors]
    sel_brands = [b for b in get.getlist("brand") if b in brands]
    price_min = parse_price(get.get("price_min"))
    price_max = parse_price(get.get("price_max"))
    on_sale = get.get("on_sale") == "1"

    variant_filter = {}
    if sel_sizes:
        variant_filter["variants__size__in"] = sel_sizes
    if sel_colors:
        variant_filter["variants__color__in"] = sel_colors
    if variant_filter:  # one filter() call, so size and colour match the same variant
        products = products.filter(**variant_filter).distinct()
    if sel_brands:
        products = products.filter(brand__in=sel_brands)
    if price_min is not None:
        products = products.filter(effective_price__gte=price_min)
    if price_max is not None:
        products = products.filter(effective_price__lte=price_max)
    if on_sale:
        products = products.filter(sale_price__isnull=False)

    sort = get.get("sort") if get.get("sort") in SORTS else "newest"
    products = (
        products.select_related("category")
        .prefetch_related("images")
        .order_by(*SORTS[sort][1])
    )

    paginator = Paginator(products, PAGE_SIZE)
    page_obj = paginator.get_page(get.get("page"))
    page_links = [
        {"n": n, "gap": not isinstance(n, int)}
        for n in paginator.get_elided_page_range(page_obj.number, on_each_side=1, on_ends=1)
    ]

    if mode == "search":
        title = f"Results for “{q}”" if q else "Search"
        crumbs = [{"name": "Search"}]
    elif category:
        title = category.name
        crumbs = []
        if category.parent_id:
            crumbs.append({"name": category.parent.name, "url": category.parent.get_absolute_url()})
        crumbs.append({"name": category.name})
    else:
        title = "All products"
        crumbs = [{"name": "Shop"}]

    subcategories = []
    if category and category.parent_id is None:
        subcategories = category.children.filter(is_active=True)

    clear_params = {}
    if q:
        clear_params["q"] = q
    if category and not from_path:
        clear_params["category"] = category.slug

    context = {
        "mode": mode,
        "q": q,
        "category": category,
        "category_param": category.slug if category and not from_path else "",
        "page_title": title,
        "breadcrumbs": crumbs,
        "subcategories": subcategories,
        "category_nav": _category_nav(request, category, from_path, mode, q),
        "page_obj": page_obj,
        "page_links": page_links,
        "total": paginator.count,
        "sizes": sizes, "colors": colors, "brands": brands,
        "selected_sizes": sel_sizes, "selected_colors": sel_colors, "selected_brands": sel_brands,
        "price_min": price_min, "price_max": price_max,
        "price_lo": price_lo, "price_hi": price_hi,
        "on_sale": on_sale,
        "sort": sort,
        "sort_options": [(key, label) for key, (label, _) in SORTS.items()],
        "form_action": request.path,
        "clear_url": request.path + (f"?{urlencode(clear_params)}" if clear_params else ""),
        "active_filter_count": (
            len(sel_sizes) + len(sel_colors) + len(sel_brands) + on_sale
            + (price_min is not None or price_max is not None)
        ),
    }
    return render(request, "catalog/product_list.html", context)


def shop(request):
    return _listing(request, mode="shop")


def search(request):
    return _listing(request, mode="search")


def category_page(request, slug):
    category = get_object_or_404(Category, slug=slug, is_active=True)
    return _listing(request, category=category, mode="category")


@require_http_methods(["GET", "POST"])
def product_detail(request, slug):
    product = get_object_or_404(
        Product.objects.select_related("category", "category__parent").prefetch_related("images", "variants"),
        slug=slug, is_active=True,
    )
    if request.method == "POST" and not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path())

    review = Review.objects.filter(product=product, user=request.user).first() if request.user.is_authenticated else None
    review_form = ReviewForm(request.POST if request.method == "POST" else None, instance=review) if request.user.is_authenticated else None
    if request.method == "POST" and review_form.is_valid():
        review = review_form.save(commit=False)
        review.product = product
        review.user = request.user
        review.is_approved = False
        review.save()
        messages.success(request, "Your review was submitted for approval.")
        return redirect(product.get_absolute_url())

    variants = list(product.variants.all())
    sizes = sorted({v.size for v in variants if v.size}, key=size_key)
    colors = sorted({v.color for v in variants if v.color})

    related_qs = Product.objects.filter(is_active=True).exclude(pk=product.pk)
    related = list(related_qs.filter(category=product.category).select_related("category").prefetch_related("images")[:4])
    if len(related) < 4 and product.category.parent_id:
        extra = related_qs.filter(category__parent=product.category.parent_id).exclude(pk__in=[p.pk for p in related])
        related += list(extra.select_related("category").prefetch_related("images")[: 4 - len(related)])

    reviews = product.reviews.filter(is_approved=True).select_related("user")
    review_summary = reviews.aggregate(average=Avg("rating"), total=Count("id"))
    return render(request, "catalog/product_detail.html", {
        "product": product,
        "images": list(product.images.all()),
        "sizes": sizes,
        "colors": colors,
        "variants_json": [{"id": v.id, "size": v.size, "color": v.color, "stock": v.stock} for v in variants],
        "related": related,
        "reviews": reviews,
        "average_rating": review_summary["average"],
        "review_count": review_summary["total"],
        "review_form": review_form,
        "own_review": review,
    })
