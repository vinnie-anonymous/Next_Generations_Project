from dataclasses import dataclass
from decimal import Decimal

from catalog.models import ProductVariant

from .models import Coupon

SESSION_KEY = "cart"
COUPON_KEY = "coupon"
MAX_PER_LINE = 10


@dataclass
class Line:
    variant: ProductVariant
    quantity: int

    @property
    def product(self):
        return self.variant.product

    @property
    def unit_price(self):
        return self.product.current_price

    @property
    def line_total(self):
        return self.unit_price * self.quantity

    @property
    def max_qty(self):
        return Cart.limit(self.variant)

    @property
    def image(self):
        return self.product.main_image


class Cart:
    """Session-based cart: {variant_id: quantity}. Prices are always read live from the catalog."""

    def __init__(self, request):
        self.request = request
        self.session = request.session
        self.data = dict(self.session.get(SESSION_KEY, {}))
        self.adjusted = False  # True when stock changes forced us to change the cart
        self._lines = None

    @staticmethod
    def limit(variant):
        return max(0, min(variant.stock, MAX_PER_LINE))

    def _save(self):
        self.session[SESSION_KEY] = self.data
        self.session.modified = True
        self._lines = None

    def add(self, variant, quantity):
        self.set_quantity(variant, self.data.get(str(variant.pk), 0) + quantity)

    def set_quantity(self, variant, quantity):
        quantity = min(quantity, self.limit(variant))
        if quantity <= 0:
            self.data.pop(str(variant.pk), None)
        else:
            self.data[str(variant.pk)] = quantity
        self._save()

    def remove(self, variant_id):
        self.data.pop(str(variant_id), None)
        self._save()

    def clear(self):
        self.data = {}
        self.session.pop(COUPON_KEY, None)
        self._save()

    def __len__(self):
        return sum(self.data.values())

    def lines(self):
        if self._lines is None:
            variants = (
                ProductVariant.objects.filter(pk__in=[int(k) for k in self.data], product__is_active=True)
                .select_related("product", "product__category")
                .prefetch_related("product__images")
            )
            by_id = {v.pk: v for v in variants}
            lines, cleaned = [], {}
            for key, qty in self.data.items():
                variant = by_id.get(int(key))
                if variant is None or variant.stock < 1:
                    self.adjusted = True
                    continue
                allowed = min(qty, self.limit(variant))
                self.adjusted = self.adjusted or allowed != qty
                cleaned[key] = allowed
                lines.append(Line(variant, allowed))
            if cleaned != self.data:
                self.data = cleaned
                self._save()
            self._lines = lines
        return self._lines

    def summary(self):
        subtotal = sum((line.line_total for line in self.lines()), Decimal("0.00"))
        coupon, discount, notice = None, Decimal("0.00"), ""
        code = self.session.get(COUPON_KEY)
        if code:
            found = Coupon.objects.filter(code__iexact=code).first()
            error = found.error_for(subtotal, self.request.user) if found else "This code isn't valid."
            if error:
                self.session.pop(COUPON_KEY, None)
                self.session.modified = True
                notice = f"{code}: {error}"
            else:
                coupon, discount = found, found.discount_for(subtotal)
        return {"subtotal": subtotal, "discount": discount, "total": subtotal - discount, "coupon": coupon, "notice": notice}
