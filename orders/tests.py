from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from accounts.models import Address
from cart.models import Coupon
from catalog.models import Category, Product, ProductVariant

from .models import Order

User = get_user_model()
PASSWORD = "Sup3r-Secret-Pass!"
ADDRESS = {"full_name": "Amina Otieno", "phone": "0700000000", "line1": "1 Main St", "city": "Nanyuki", "country": "Kenya"}


class CheckoutBase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("amina@example.com", "amina@example.com", PASSWORD, first_name="Amina")
        category = Category.objects.create(name="Clothing")
        self.product = Product.objects.create(name="Hoodie", category=category, price=Decimal("40.00"))
        self.variant = ProductVariant.objects.create(product=self.product, size="M", color="Black", stock=10)
        self.client.force_login(self.user)

    def add_to_cart(self, qty=1, variant=None):
        variant = variant or self.variant
        self.client.post(reverse("cart:add"), {"product_id": variant.product.pk, "variant_id": variant.pk, "quantity": qty})

    def checkout(self, **extra):
        data = {"address": "new", **ADDRESS, "shipping": "standard", "payment": "cod", **extra}
        return self.client.post(reverse("orders:checkout"), data)


class CheckoutTests(CheckoutBase):
    def test_login_required_and_empty_cart_redirect(self):
        self.client.logout()
        self.assertRedirects(self.client.get(reverse("orders:checkout")), "/accounts/login/?next=/checkout/")
        self.client.force_login(self.user)
        self.assertRedirects(self.client.get(reverse("orders:checkout")), reverse("cart:detail"))

    def test_cash_on_delivery_order(self):
        self.add_to_cart(2)
        response = self.checkout()
        order = Order.objects.get()
        self.assertRedirects(response, reverse("orders:confirmation", args=[order.number]))
        self.assertTrue(order.number.startswith("NG-"))
        self.assertEqual((order.status, order.payment_method, order.payment_status), ("pending", "cod", "pending"))
        self.assertEqual((order.subtotal, order.shipping_cost, order.total), (Decimal("80.00"), Decimal("0.00"), Decimal("80.00")))
        item = order.items.get()
        self.assertEqual((item.name, item.size, item.color, item.quantity, item.unit_price), ("Hoodie", "M", "Black", 2, Decimal("40.00")))
        self.assertEqual(order.events.get().status, "pending")
        self.variant.refresh_from_db(); self.product.refresh_from_db()
        self.assertEqual(self.variant.stock, 8)
        self.assertEqual(self.product.sales_count, 2)
        self.assertEqual(self.client.session.get("cart", {}), {})

    def test_shipping_costs(self):
        self.add_to_cart(1)  # 40, under the free-shipping threshold
        self.checkout(shipping="standard")
        self.assertEqual(Order.objects.get().shipping_cost, Decimal("5.00"))
        self.add_to_cart(2)  # 80, over the threshold
        self.checkout(shipping="express")
        express = Order.objects.order_by("id").last()
        self.assertEqual((express.shipping_cost, express.total), (Decimal("15.00"), Decimal("95.00")))
        self.add_to_cart(2)
        self.checkout(shipping="standard")
        self.assertEqual(Order.objects.order_by("id").last().shipping_cost, Decimal("0.00"))

    def test_new_address_can_be_saved_or_not(self):
        self.add_to_cart(); self.checkout(save_address="on")
        self.assertEqual(Address.objects.filter(user=self.user).count(), 1)
        self.add_to_cart(); self.checkout()
        self.assertEqual(Address.objects.filter(user=self.user).count(), 1)

    def test_saved_address_is_used_and_snapshotted(self):
        saved = Address.objects.create(user=self.user, **ADDRESS)
        self.add_to_cart()
        self.client.post(reverse("orders:checkout"), {"address": str(saved.pk), "shipping": "standard", "payment": "cod"})
        order = Order.objects.get()
        saved.line1 = "Changed later"; saved.save()
        order.refresh_from_db()
        self.assertEqual(order.line1, "1 Main St")

    def test_missing_address_fields_and_foreign_address_are_rejected(self):
        self.add_to_cart()
        response = self.client.post(reverse("orders:checkout"), {"address": "new", "shipping": "standard", "payment": "cod"})
        self.assertEqual(response.status_code, 200)
        for field in ("full_name", "phone", "line1", "city", "country"):
            self.assertIn(field, response.context["form"].errors)
        other = User.objects.create_user("b@example.com", "b@example.com", PASSWORD)
        theirs = Address.objects.create(user=other, **ADDRESS)
        Address.objects.create(user=self.user, **ADDRESS)
        response = self.client.post(reverse("orders:checkout"), {"address": str(theirs.pk), "shipping": "standard", "payment": "cod"})
        self.assertIn("address", response.context["form"].errors)
        self.assertEqual(Order.objects.count(), 0)

    def test_card_payment_success(self):
        self.add_to_cart()
        self.checkout(payment="card", card_number="4242 4242 4242 4242", card_expiry="12/40", card_cvc="123")
        order = Order.objects.get()
        self.assertEqual((order.payment_method, order.payment_status, order.card_last4), ("card", "paid", "4242"))

    def test_declined_and_invalid_cards_create_no_order(self):
        self.add_to_cart()
        declined = self.checkout(payment="card", card_number="4000000000000002", card_expiry="12/40", card_cvc="123")
        self.assertEqual(declined.status_code, 200)
        self.assertContains(declined, "declined")
        for bad in ({"card_number": "1234 5678 9012 3456"}, {"card_expiry": "01/20"}, {"card_cvc": "1"}):
            card = {"card_number": "4242424242424242", "card_expiry": "12/40", "card_cvc": "123", **bad}
            self.assertEqual(self.checkout(payment="card", **card).status_code, 200)
        self.assertEqual(Order.objects.count(), 0)
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock, 10)
        self.assertEqual(self.client.session["cart"], {str(self.variant.pk): 1})

    def test_card_number_is_not_stored_or_echoed(self):
        self.add_to_cart()
        page = self.checkout(payment="card", card_number="4000000000000002", card_expiry="12/40", card_cvc="987")
        self.assertNotContains(page, "987")

    def test_stock_running_out_blocks_the_order(self):
        self.add_to_cart(3)
        ProductVariant.objects.filter(pk=self.variant.pk).update(stock=1)
        response = self.checkout()
        self.assertRedirects(response, reverse("cart:detail"))
        self.assertEqual(Order.objects.count(), 0)

    def test_coupon_discount_is_applied_and_counted(self):
        coupon = Coupon.objects.create(code="TEN", kind=Coupon.PERCENT, value=10)
        self.add_to_cart(2)
        self.client.post(reverse("cart:coupon_apply"), {"code": "ten"})
        self.checkout()
        order = Order.objects.get()
        # 80 - 8 = 72, which is under the free-shipping threshold, so standard delivery (5.00) is charged
        self.assertEqual((order.coupon_code, order.discount, order.shipping_cost, order.total),
                         ("TEN", Decimal("8.00"), Decimal("5.00"), Decimal("77.00")))
        coupon.refresh_from_db()
        self.assertEqual(coupon.times_used, 1)

    def test_first_order_coupon_is_refused_after_an_order(self):
        Coupon.objects.create(code="FIRST", kind=Coupon.PERCENT, value=10, first_order_only=True)
        self.add_to_cart(); self.checkout()
        self.add_to_cart()
        self.client.post(reverse("cart:coupon_apply"), {"code": "FIRST"})
        self.assertNotIn("coupon", self.client.session)

    def test_first_order_coupon_needs_login(self):
        Coupon.objects.create(code="FIRST", kind=Coupon.PERCENT, value=10, first_order_only=True)
        self.client.logout()
        self.client.post(reverse("cart:add"), {"product_id": self.product.pk, "variant_id": self.variant.pk, "quantity": 1})
        self.client.post(reverse("cart:coupon_apply"), {"code": "FIRST"})
        self.assertNotIn("coupon", self.client.session)

    def test_checkout_page_renders_with_saved_address(self):
        Address.objects.create(user=self.user, **ADDRESS)
        self.add_to_cart()
        page = self.client.get(reverse("orders:checkout"))
        self.assertContains(page, "Use a new address")
        self.assertEqual([o["key"] for o in page.context["shipping_options"]], ["standard", "express"])


class OrderPagesTests(CheckoutBase):
    def place(self, **extra):
        self.add_to_cart()
        self.checkout(**extra)
        return Order.objects.order_by("id").last()

    def test_confirmation_and_tracking_pages(self):
        order = self.place()
        self.assertContains(self.client.get(reverse("orders:confirmation", args=[order.number])), order.number)
        page = self.client.get(order.get_absolute_url())
        self.assertEqual([s["state"] for s in page.context["steps"]], ["current", "upcoming", "upcoming", "upcoming", "upcoming"])

    def test_tracking_progress_follows_status(self):
        order = self.place()
        order.set_status(Order.SHIPPED)
        steps = self.client.get(order.get_absolute_url()).context["steps"]
        self.assertEqual([s["state"] for s in steps], ["done", "done", "current", "upcoming", "upcoming"])
        order.set_status(Order.DELIVERED)
        steps = self.client.get(order.get_absolute_url()).context["steps"]
        self.assertTrue(all(s["state"] == "done" for s in steps))
        order.refresh_from_db()
        self.assertEqual(order.payment_status, "paid")  # cash collected on delivery

    def test_only_the_owner_can_see_an_order(self):
        order = self.place()
        self.client.force_login(User.objects.create_user("b@example.com", "b@example.com", PASSWORD))
        for name in ("detail", "confirmation"):
            self.assertEqual(self.client.get(reverse(f"orders:{name}", args=[order.number])).status_code, 404)
        self.client.post(reverse("orders:cancel", args=[order.number]))
        order.refresh_from_db()
        self.assertEqual(order.status, "pending")
        self.client.logout()
        self.assertEqual(self.client.get(order.get_absolute_url()).status_code, 302)

    def test_my_orders_lists_only_own_orders(self):
        mine = self.place()
        other = User.objects.create_user("b@example.com", "b@example.com", PASSWORD)
        Order.objects.create(user=other, subtotal=1, total=1, shipping_method="standard", shipping_label="Standard",
                             payment_method="cod", **ADDRESS)
        page = self.client.get(reverse("orders:list"))
        self.assertEqual([o.number for o in page.context["page_obj"]], [mine.number])

    def test_customer_can_cancel_pending_order_and_stock_returns(self):
        order = self.place()
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock, 9)
        self.client.post(reverse("orders:cancel", args=[order.number]))
        order.refresh_from_db(); self.variant.refresh_from_db(); self.product.refresh_from_db()
        self.assertEqual(order.status, "cancelled")
        self.assertEqual((self.variant.stock, self.product.sales_count), (10, 0))
        self.assertEqual(order.events.last().status, "cancelled")
        self.assertContains(self.client.get(order.get_absolute_url()), "This order was cancelled")

    def test_cancelling_a_paid_card_order_marks_it_refunded(self):
        order = self.place(payment="card", card_number="4242424242424242", card_expiry="12/40", card_cvc="123")
        self.client.post(reverse("orders:cancel", args=[order.number]))
        order.refresh_from_db()
        self.assertEqual((order.status, order.payment_status), ("cancelled", "refunded"))

    def test_shipped_orders_cannot_be_cancelled_by_the_customer(self):
        order = self.place()
        order.set_status(Order.SHIPPED)
        self.client.post(reverse("orders:cancel", args=[order.number]))
        order.refresh_from_db()
        self.assertEqual(order.status, "shipped")

    def test_order_numbers_are_unique(self):
        numbers = {self.place().number for _ in range(4)}
        self.assertEqual(len(numbers), 4)


class SiteWideTests(CheckoutBase):
    def test_navbar_badges_and_pages_render(self):
        self.add_to_cart(3)
        home = self.client.get("/")
        self.assertEqual(home.context["cart_count"], 3)
        for name in ("cart:detail", "wishlist:list", "orders:list"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
        self.assertContains(self.client.get(self.product.get_absolute_url()), 'action="/cart/add/"')
