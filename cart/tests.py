from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from catalog.models import Category, Product, ProductVariant

from .cart import COUPON_KEY
from .models import Coupon


def make_product(name="Tee", price="40.00", stock=5, **extra):
    category, _ = Category.objects.get_or_create(name="Clothing")
    product = Product.objects.create(name=name, category=category, price=Decimal(price), **extra)
    variant = ProductVariant.objects.create(product=product, size="M", color="Black", stock=stock)
    return product, variant


class CartTests(TestCase):
    def setUp(self):
        self.product, self.variant = make_product()

    def add(self, qty=1, variant=None, product=None):
        variant = variant or self.variant
        return self.client.post(reverse("cart:add"), {
            "product_id": (product or variant.product).pk, "variant_id": variant.pk, "quantity": qty})

    def test_add_puts_item_in_session_and_shows_in_cart(self):
        self.assertRedirects(self.add(2), reverse("cart:detail"))
        self.assertEqual(self.client.session["cart"], {str(self.variant.pk): 2})
        page = self.client.get(reverse("cart:detail"))
        self.assertContains(page, "Tee")
        self.assertEqual(page.context["summary"]["subtotal"], Decimal("80.00"))
        self.assertEqual(page.context["cart_count"], 2)

    def test_adding_more_than_stock_is_capped(self):
        self.add(3); self.add(9)
        self.assertEqual(self.client.session["cart"][str(self.variant.pk)], 5)

    def test_bad_input_is_handled(self):
        self.assertEqual(self.client.post(reverse("cart:add"), {"product_id": "x"}).status_code, 404)
        response = self.client.post(reverse("cart:add"), {"product_id": self.product.pk, "variant_id": "999"})
        self.assertRedirects(response, self.product.get_absolute_url())
        self.assertEqual(self.client.session.get("cart", {}), {})

    def test_out_of_stock_and_inactive_products_cannot_be_added(self):
        self.variant.stock = 0; self.variant.save()
        self.add()
        self.assertEqual(self.client.session.get("cart", {}), {})
        self.product.is_active = False; self.product.save()
        self.assertEqual(self.add().status_code, 404)

    def test_update_and_remove(self):
        self.add(2)
        self.client.post(reverse("cart:update", args=[self.variant.pk]), {"quantity": 4})
        self.assertEqual(self.client.session["cart"][str(self.variant.pk)], 4)
        self.client.post(reverse("cart:update", args=[self.variant.pk]), {"quantity": 0})
        self.assertEqual(self.client.session["cart"], {})
        self.add()
        self.client.post(reverse("cart:remove", args=[self.variant.pk]))
        self.assertEqual(self.client.session["cart"], {})

    def test_cart_adapts_when_stock_drops(self):
        self.add(4)
        ProductVariant.objects.filter(pk=self.variant.pk).update(stock=2)
        page = self.client.get(reverse("cart:detail"))
        self.assertEqual(page.context["lines"][0].quantity, 2)
        ProductVariant.objects.filter(pk=self.variant.pk).update(stock=0)
        self.assertEqual(self.client.get(reverse("cart:detail")).context["lines"], [])

    def test_sale_price_is_used(self):
        sale, variant = make_product("Sale tee", "50.00", sale_price=Decimal("30.00"))
        self.add(variant=variant)
        self.assertEqual(self.client.get(reverse("cart:detail")).context["summary"]["subtotal"], Decimal("30.00"))

    def test_empty_cart_page(self):
        self.assertContains(self.client.get(reverse("cart:detail")), "Your cart is empty")


class CouponTests(TestCase):
    def setUp(self):
        self.product, self.variant = make_product(price="40.00")
        self.client.post(reverse("cart:add"), {"product_id": self.product.pk, "variant_id": self.variant.pk, "quantity": 2})
        Coupon.objects.create(code="TEN", kind=Coupon.PERCENT, value=10)
        Coupon.objects.create(code="FIVE", kind=Coupon.FIXED, value=5, min_subtotal=100)

    def apply(self, code):
        return self.client.post(reverse("cart:coupon_apply"), {"code": code})

    def summary(self):
        return self.client.get(reverse("cart:detail")).context["summary"]

    def test_percent_coupon_any_case(self):
        self.apply("ten")
        summary = self.summary()
        self.assertEqual((summary["discount"], summary["total"]), (Decimal("8.00"), Decimal("72.00")))

    def test_unknown_expired_inactive_and_minimum(self):
        self.apply("nope"); self.assertNotIn(COUPON_KEY, self.client.session)
        self.apply("five"); self.assertNotIn(COUPON_KEY, self.client.session)  # needs 100, cart is 80
        Coupon.objects.filter(code="TEN").update(is_active=False)
        self.apply("ten"); self.assertNotIn(COUPON_KEY, self.client.session)

    def test_usage_limit(self):
        Coupon.objects.filter(code="TEN").update(usage_limit=1, times_used=1)
        self.apply("ten"); self.assertNotIn(COUPON_KEY, self.client.session)

    def test_coupon_dropped_when_cart_no_longer_qualifies(self):
        Coupon.objects.filter(code="FIVE").update(min_subtotal=70)
        self.apply("five")
        self.assertEqual(self.summary()["discount"], Decimal("5.00"))
        self.client.post(reverse("cart:update", args=[self.variant.pk]), {"quantity": 1})
        summary = self.summary()
        self.assertIsNone(summary["coupon"])
        self.assertNotIn(COUPON_KEY, self.client.session)

    def test_fixed_discount_never_exceeds_subtotal(self):
        coupon = Coupon.objects.create(code="HUGE", kind=Coupon.FIXED, value=500)
        self.assertEqual(coupon.discount_for(Decimal("80.00")), Decimal("80.00"))

    def test_remove_coupon(self):
        self.apply("ten")
        self.client.post(reverse("cart:coupon_remove"))
        self.assertNotIn(COUPON_KEY, self.client.session)
