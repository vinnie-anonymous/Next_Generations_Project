from urllib.parse import quote

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts.views import _safe_next
from catalog.models import Product

from .models import WishlistItem


@login_required
def wishlist_page(request):
    items = (
        WishlistItem.objects.filter(user=request.user, product__is_active=True)
        .select_related("product", "product__category")
        .prefetch_related("product__images")
    )
    return render(request, "wishlist/wishlist.html", {"products": [item.product for item in items]})


@require_POST
def toggle(request, product_id):
    product = get_object_or_404(Product, pk=product_id, is_active=True)
    is_ajax = request.headers.get("x-requested-with") == "XMLHttpRequest"
    next_url = _safe_next(request) or product.get_absolute_url()

    if not request.user.is_authenticated:
        login_url = f"{reverse('accounts:login')}?next={quote(next_url)}"
        if is_ajax:
            return JsonResponse({"login": login_url}, status=401)
        messages.info(request, "Log in to save items to your wishlist.")
        return redirect(login_url)

    item, created = WishlistItem.objects.get_or_create(user=request.user, product=product)
    if not created:
        item.delete()
    if is_ajax:
        count = WishlistItem.objects.filter(user=request.user).count()
        return JsonResponse({"wishlisted": created, "count": count})
    messages.success(request, "Saved to your wishlist." if created else "Removed from your wishlist.")
    return redirect(next_url)
