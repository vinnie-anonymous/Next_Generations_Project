from django.utils.functional import SimpleLazyObject

from .models import WishlistItem


def wishlist(request):
    """`wishlist_ids` is the set of product ids the customer saved. It is only queried if a template uses it."""
    user = getattr(request, "user", None)

    def load():
        if user is None or not user.is_authenticated:
            return set()
        return set(WishlistItem.objects.filter(user=user).values_list("product_id", flat=True))

    return {"wishlist_ids": SimpleLazyObject(load)}
