import shutil
import tempfile
from decimal import Decimal
from io import BytesIO

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from catalog.models import Category, Product, ProductImage, ProductVariant
from orders.models import Order, OrderItem

User = get_user_model()
PASSWORD = "Sup3r-Secret-Pass!"
TEMP_MEDIA = tempfile.mkdtemp()


def make_image(name="photo.png", size=(20, 20)):
    buffer = BytesIO()
    Image.new("RGB", size, "gray").save(buffer, "PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff = User.objects.create_user("staff@example.com", "staff@example.com", PASSWORD, is_staff=True)
        cls.boss = User.objects.create_superuser("boss@example.com", "boss@example.com", PASSWORD)
        cls.customer = User.objects.create_user("amina@example.com", "amina@example.com", PASSWORD, first_name="Amina", last_name="Otieno")
        cls.clothing = Category.objects.create(name="Clothing")
        cls.men = Category.objects.create(name="Men", parent=cls.clothing)
        cls.shoes = Category.objects.create(name="Shoes")
        cls.tee = Product.objects.create(name="Basic Tee", category=cls.men, price=Decimal("30"), brand="NG")
        cls.tee_m = ProductVariant.objects.create(product=cls.tee, size="M", color="Black", stock=10)
        cls.boot = Product.objects.create(name="Boot", category=cls.shoes, price=Decimal("100"), sale_price=Decimal("80"), is_featured=True)
        cls.boot_42 = ProductVariant.objects.create(product=cls.boot, size="42", color="Brown", stock=2)
        cls.hidden = Product.objects.create(name="Old Cap", category=cls.shoes, price=Decimal("10"), is_active=False)

    def login(self, user=None):
        self.client.force_login(user or self.staff)


def make_order(user, product, variant, qty=2, status=Order.PENDING, method=Order.COD, paid=Order.PAY_PENDING):
    price = product.current_price
    order = Order.objects.create(
        user=user, email=user.email, full_name="Amina Otieno", phone="0700", line1="1 Main St", city="Nanyuki",
        country="Kenya", shipping_method="standard", shipping_label="Standard delivery", payment_method=method,
        payment_status=paid, subtotal=price * qty, total=price * qty, status=status)
    OrderItem.objects.create(order=order, product=product, variant=variant, name=product.name,
                             size=variant.size, color=variant.color, unit_price=price, quantity=qty)
    order.events.create(status=status)
    # mimic checkout: stock and sales were already taken
    variant.stock -= qty
    variant.save()
    product.sales_count += qty
    product.save()
    return order


class AccessTests(Base):
    URLS = [
        ("dashboard:index", []), ("dashboard:product_list", []), ("dashboard:product_add", []),
        ("dashboard:category_list", []), ("dashboard:category_add", []),
        ("dashboard:order_list", []), ("dashboard:user_list", []),
    ]

    def test_anonymous_visitors_go_to_login(self):
        for name, args in self.URLS:
            url = reverse(name, args=args)
            response = self.client.get(url)
            self.assertRedirects(response, f"/accounts/login/?next={url}", msg_prefix=name)

    def test_customers_are_forbidden(self):
        self.login(self.customer)
        for name, args in self.URLS:
            self.assertEqual(self.client.get(reverse(name, args=args)).status_code, 403, name)

    def test_inactive_staff_are_forbidden(self):
        self.staff.is_active = False
        self.staff.save()
        self.client.force_login(self.staff)  # backend rejects inactive users, so this stays anonymous
        self.assertNotEqual(self.client.get(reverse("dashboard:index")).status_code, 200)

    def test_staff_can_open_every_page(self):
        order = make_order(self.customer, self.tee, self.tee_m)
        self.login()
        pages = self.URLS + [
            ("dashboard:product_edit", [self.tee.pk]), ("dashboard:product_delete", [self.tee.pk]),
            ("dashboard:category_edit", [self.men.pk]), ("dashboard:category_delete", [self.men.pk]),
            ("dashboard:order_detail", [order.number]), ("dashboard:user_detail", [self.customer.pk]),
        ]
        for name, args in pages:
            self.assertEqual(self.client.get(reverse(name, args=args)).status_code, 200, name)

    def test_post_only_actions_reject_get(self):
        self.login()
        self.assertEqual(self.client.get(reverse("dashboard:product_toggle", args=[self.tee.pk, "is_active"])).status_code, 405)
        self.assertEqual(self.client.get(reverse("dashboard:user_toggle", args=[self.customer.pk, "active"])).status_code, 405)

    def test_navbar_link_points_at_dashboard(self):
        self.login()
        self.assertContains(self.client.get(reverse("pages:home")), reverse("dashboard:index"))


class DashboardHomeTests(Base):
    def test_numbers(self):
        make_order(self.customer, self.tee, self.tee_m, qty=2)                      # 60, counted
        make_order(self.customer, self.tee, self.tee_m, qty=1, status=Order.CANCELLED)  # excluded from revenue
        self.login()
        ctx = self.client.get(reverse("dashboard:index")).context
        self.assertEqual(ctx["revenue"], Decimal("60"))
        self.assertEqual(ctx["orders_total"], 2)
        self.assertEqual(ctx["orders_today"], 2)
        self.assertEqual(ctx["pending_orders"], 1)
        self.assertEqual(ctx["customers"], 1)
        self.assertEqual(ctx["products_active"], 2)
        self.assertEqual(ctx["chart_total"], Decimal("60"))
        self.assertEqual(ctx["chart"][-1]["height"], 100)
        self.assertEqual(len(ctx["chart"]), 7)

    def test_low_stock_lists_scarce_variants_of_active_products(self):
        ProductVariant.objects.create(product=self.hidden, size="S", color="Red", stock=0)  # hidden product, ignored
        self.login()
        ctx = self.client.get(reverse("dashboard:index")).context
        self.assertEqual(list(ctx["low_variants"]), [self.boot_42])
        self.assertEqual(ctx["low_stock_count"], 1)

    def test_empty_store_renders(self):
        Order.objects.all().delete()
        self.login()
        response = self.client.get(reverse("dashboard:index"))
        self.assertEqual(response.context["revenue"], 0)
        self.assertEqual(response.context["chart"][0]["height"], 0)


class ProductListTests(Base):
    def names(self, **params):
        self.login()
        response = self.client.get(reverse("dashboard:product_list"), params)
        return [p.name for p in response.context["page_obj"]]

    def test_lists_hidden_products_too(self):
        self.assertCountEqual(self.names(), ["Basic Tee", "Boot", "Old Cap"])

    def test_search_and_filters(self):
        self.assertEqual(self.names(q="tee"), ["Basic Tee"])
        self.assertEqual(self.names(q="NG"), ["Basic Tee"])
        self.assertEqual(self.names(state="hidden"), ["Old Cap"])
        self.assertEqual(self.names(state="featured"), ["Boot"])
        self.assertCountEqual(self.names(state="active"), ["Basic Tee", "Boot"])

    def test_top_level_category_includes_subcategories(self):
        self.assertEqual(self.names(category=self.clothing.pk), ["Basic Tee"])
        self.assertCountEqual(self.names(category=self.shoes.pk), ["Boot", "Old Cap"])

    def test_stock_filters(self):
        self.assertEqual(self.names(stock="low"), ["Boot"])
        self.assertEqual(self.names(stock="out"), ["Old Cap"])  # no variants at all

    def test_sorting_and_bad_input(self):
        self.assertEqual(self.names(sort="price")[0], "Old Cap")
        self.assertEqual(self.names(sort="-price")[0], "Boot")
        self.assertEqual(len(self.names(sort="nonsense", category="abc", state="x", stock="y")), 3)

    def test_pagination(self):
        for i in range(20):
            Product.objects.create(name=f"Item {i:02d}", category=self.shoes, price=5)
        self.login()
        response = self.client.get(reverse("dashboard:product_list"), {"page": 2})
        self.assertEqual(len(response.context["page_obj"]), 8)
        self.assertEqual(response.context["page_obj"].paginator.count, 23)

    def test_toggle_visibility_and_featured(self):
        self.login()
        self.client.post(reverse("dashboard:product_toggle", args=[self.tee.pk, "is_active"]))
        self.tee.refresh_from_db()
        self.assertFalse(self.tee.is_active)
        self.client.post(reverse("dashboard:product_toggle", args=[self.tee.pk, "is_featured"]))
        self.tee.refresh_from_db()
        self.assertTrue(self.tee.is_featured)

    def test_toggle_rejects_other_fields_and_outside_redirects(self):
        self.login()
        self.client.post(reverse("dashboard:product_toggle", args=[self.tee.pk, "price"]))
        self.tee.refresh_from_db()
        self.assertEqual(self.tee.price, Decimal("30"))
        response = self.client.post(reverse("dashboard:product_toggle", args=[self.tee.pk, "is_active"]), {"next": "https://evil.example/"})
        self.assertRedirects(response, reverse("dashboard:product_list"))
        response = self.client.post(reverse("dashboard:product_toggle", args=[self.tee.pk, "is_active"]), {"next": "/dashboard/products/?q=tee"})
        self.assertRedirects(response, "/dashboard/products/?q=tee")


@override_settings(MEDIA_ROOT=TEMP_MEDIA)
class ProductFormTests(Base):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TEMP_MEDIA, ignore_errors=True)

    def data(self, **extra):
        data = {
            "name": "Linen Shirt", "category": self.men.pk, "brand": "NG", "description": "Light.", "price": "45.00",
            "sale_price": "", "is_active": "on",
            "images-TOTAL_FORMS": "2", "images-INITIAL_FORMS": "0", "images-MIN_NUM_FORMS": "0", "images-MAX_NUM_FORMS": "1000",
            "variants-TOTAL_FORMS": "2", "variants-INITIAL_FORMS": "0", "variants-MIN_NUM_FORMS": "0", "variants-MAX_NUM_FORMS": "1000",
            "variants-0-size": "M", "variants-0-color": "White", "variants-0-stock": "7",
            "variants-1-size": "L", "variants-1-color": "White", "variants-1-stock": "3",
            "images-0-image": make_image(), "images-0-alt": "Front", "images-0-sort_order": "0",
            "images-1-alt": "", "images-1-sort_order": "0",  # the untouched spare row, as a browser submits it
        }
        data.update(extra)
        return data

    def test_create_product_with_images_and_variants(self):
        self.login()
        response = self.client.post(reverse("dashboard:product_add"), self.data())
        self.assertRedirects(response, reverse("dashboard:product_list"))
        product = Product.objects.get(name="Linen Shirt")
        self.assertEqual(product.slug, "linen-shirt")
        self.assertEqual(product.total_stock, 10)
        self.assertEqual(product.images.get().alt, "Front")
        self.assertTrue(self.client.get(product.get_absolute_url()).status_code == 200)

    def test_duplicate_variant_is_rejected_not_crashed(self):
        self.login()
        response = self.client.post(reverse("dashboard:product_add"), self.data(**{"variants-1-size": "M"}))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "duplicate data for size and color")
        self.assertFalse(Product.objects.filter(name="Linen Shirt").exists())

    def test_duplicate_variant_ignoring_letter_case_is_rejected(self):
        self.login()
        response = self.client.post(reverse("dashboard:product_add"), self.data(**{"variants-1-size": "m", "variants-1-color": "white"}))
        self.assertContains(response, "only be listed once")
        self.assertFalse(Product.objects.filter(name="Linen Shirt").exists())

    def test_sale_price_must_be_lower(self):
        self.login()
        response = self.client.post(reverse("dashboard:product_add"), self.data(sale_price="50"))
        self.assertContains(response, "Sale price must be lower")
        self.assertFalse(Product.objects.filter(name="Linen Shirt").exists())

    def test_non_image_upload_is_rejected(self):
        self.login()
        bad = SimpleUploadedFile("evil.png", b"not really an image", content_type="image/png")
        response = self.client.post(reverse("dashboard:product_add"), self.data(**{"images-0-image": bad}))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Product.objects.filter(name="Linen Shirt").exists())

    def test_oversized_image_is_rejected(self):
        self.login()
        raw = make_image().read() + b"\0" * (5 * 1024 * 1024 + 1)  # a valid PNG followed by padding
        big = SimpleUploadedFile("big.png", raw, content_type="image/png")
        response = self.client.post(reverse("dashboard:product_add"), self.data(**{"images-0-image": big}))
        self.assertContains(response, "5 MB or smaller")

    def test_product_without_variants_warns(self):
        self.login()
        data = self.data(**{"variants-0-size": "", "variants-0-color": "", "variants-0-stock": "0",
                            "variants-1-size": "", "variants-1-color": "", "variants-1-stock": "0"})
        response = self.client.post(reverse("dashboard:product_add"), data, follow=True)
        self.assertContains(response, "no sizes or colours")

    def test_edit_updates_variants_and_can_remove_one(self):
        self.login()
        extra = ProductVariant.objects.create(product=self.tee, size="L", color="Black", stock=4)
        data = {
            "name": "Basic Tee v2", "category": self.men.pk, "brand": "NG", "description": "", "price": "32.00", "sale_price": "", "is_active": "on",
            "images-TOTAL_FORMS": "0", "images-INITIAL_FORMS": "0", "images-MIN_NUM_FORMS": "0", "images-MAX_NUM_FORMS": "1000",
            "variants-TOTAL_FORMS": "2", "variants-INITIAL_FORMS": "2", "variants-MIN_NUM_FORMS": "0", "variants-MAX_NUM_FORMS": "1000",
            "variants-0-id": self.tee_m.pk, "variants-0-product": self.tee.pk, "variants-0-size": "M", "variants-0-color": "Black", "variants-0-stock": "25",
            "variants-1-id": extra.pk, "variants-1-product": self.tee.pk, "variants-1-size": "L", "variants-1-color": "Black", "variants-1-stock": "4", "variants-1-DELETE": "on",
        }
        response = self.client.post(reverse("dashboard:product_edit", args=[self.tee.pk]), data)
        self.assertRedirects(response, reverse("dashboard:product_list"))
        self.tee.refresh_from_db()
        self.assertEqual((self.tee.name, self.tee.price, self.tee.slug), ("Basic Tee v2", Decimal("32.00"), "basic-tee"))
        self.assertEqual([(v.size, v.stock) for v in self.tee.variants.all()], [("M", 25)])

    def test_delete_keeps_order_history(self):
        order = make_order(self.customer, self.tee, self.tee_m)
        self.login()
        self.assertContains(self.client.get(reverse("dashboard:product_delete", args=[self.tee.pk])), "Basic Tee")
        self.client.post(reverse("dashboard:product_delete", args=[self.tee.pk]))
        self.assertFalse(Product.objects.filter(pk=self.tee.pk).exists())
        item = order.items.get()
        self.assertEqual((item.name, item.product), ("Basic Tee", None))


class CategoryTests(Base):
    def setUp(self):
        self.login()

    def test_list_shows_tree_and_counts(self):
        response = self.client.get(reverse("dashboard:category_list"))
        rows = {r["obj"].name: r for r in response.context["rows"]}
        self.assertEqual(rows["Clothing"]["products"], 1)
        self.assertEqual(rows["Clothing"]["children"][0]["obj"], self.men)
        self.assertEqual(rows["Shoes"]["products"], 2)

    def test_create_main_and_sub_category(self):
        self.client.post(reverse("dashboard:category_add"), {"name": "Bags", "sort_order": 3, "is_active": "on"})
        bags = Category.objects.get(name="Bags")
        self.assertEqual((bags.slug, bags.parent), ("bags", None))
        self.client.post(reverse("dashboard:category_add"), {"name": "Totes", "parent": bags.pk, "sort_order": 0, "is_active": "on"})
        self.assertEqual(Category.objects.get(name="Totes").parent, bags)

    def test_only_main_categories_can_be_parents(self):
        response = self.client.get(reverse("dashboard:category_add"))
        self.assertNotIn(self.men, response.context["form"].fields["parent"].queryset)

    def test_category_with_children_cannot_move_under_another(self):
        response = self.client.post(reverse("dashboard:category_edit", args=[self.clothing.pk]),
                                    {"name": "Clothing", "parent": self.shoes.pk, "sort_order": 0, "is_active": "on"})
        self.assertContains(response, "has sub-categories")
        self.clothing.refresh_from_db()
        self.assertIsNone(self.clothing.parent)

    def test_rename_keeps_slug(self):
        self.client.post(reverse("dashboard:category_edit", args=[self.men.pk]),
                         {"name": "Gents", "parent": self.clothing.pk, "sort_order": 0, "is_active": "on"})
        self.men.refresh_from_db()
        self.assertEqual((self.men.name, self.men.slug), ("Gents", "men"))

    def test_cannot_delete_category_with_products_or_children(self):
        self.client.post(reverse("dashboard:category_delete", args=[self.men.pk]))
        self.assertTrue(Category.objects.filter(pk=self.men.pk).exists())
        self.client.post(reverse("dashboard:category_delete", args=[self.clothing.pk]))
        self.assertTrue(Category.objects.filter(pk=self.clothing.pk).exists())

    def test_four_store_menu_categories_are_protected(self):
        empty = Category.objects.create(name="Watches")
        response = self.client.post(reverse("dashboard:category_delete", args=[empty.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(Category.objects.filter(pk=empty.pk).exists())

    def test_empty_category_can_be_deleted(self):
        empty = Category.objects.create(name="Bags")
        self.assertRedirects(self.client.post(reverse("dashboard:category_delete", args=[empty.pk])), reverse("dashboard:category_list"))
        self.assertFalse(Category.objects.filter(pk=empty.pk).exists())


class OrderTests(Base):
    def setUp(self):
        self.order = make_order(self.customer, self.tee, self.tee_m, qty=2)  # tee stock 10 -> 8
        self.login()

    def post_status(self, status, note="", order=None):
        order = order or self.order
        return self.client.post(reverse("dashboard:order_status", args=[order.number]), {"status": status, "note": note}, follow=True)

    def test_list_filters(self):
        other = make_order(self.customer, self.boot, self.boot_42, qty=1, status=Order.SHIPPED, method=Order.CARD, paid=Order.PAY_PAID)
        url = reverse("dashboard:order_list")
        numbers = lambda **p: [o.number for o in self.client.get(url, p).context["page_obj"]]
        self.assertCountEqual(numbers(), [self.order.number, other.number])
        self.assertEqual(numbers(status="shipped"), [other.number])
        self.assertEqual(numbers(payment="paid"), [other.number])
        self.assertEqual(numbers(q=self.order.number[3:8].lower()), [self.order.number])
        self.assertEqual(numbers(q="amina@example"), numbers())
        self.assertEqual(numbers(**{"from": "2999-01-01"}), [])
        self.assertCountEqual(numbers(**{"to": "2999-01-01", "from": "2000-01-01"}), [self.order.number, other.number])
        self.assertCountEqual(numbers(status="bogus", payment="bogus", **{"from": "garbage"}), [self.order.number, other.number])

    def test_status_tabs_show_counts(self):
        tabs = {t["key"]: t["count"] for t in self.client.get(reverse("dashboard:order_list")).context["tabs"]}
        self.assertEqual((tabs[""], tabs["pending"], tabs["shipped"]), (1, 1, 0))

    def test_detail_shows_everything(self):
        response = self.client.get(reverse("dashboard:order_detail", args=[self.order.number]))
        for text in (self.order.number, "Basic Tee", "1 Main St", "Cash on delivery", "Update status"):
            self.assertContains(response, text)

    def test_forward_move_records_history_with_note(self):
        response = self.post_status("confirmed", note="Called customer")
        self.assertContains(response, "now confirmed")
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "confirmed")
        last = self.order.events.last()
        self.assertEqual((last.status, last.note), ("confirmed", "Called customer"))

    def test_cannot_move_backwards(self):
        self.order.set_status(Order.SHIPPED)
        self.post_status("pending")
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "shipped")

    def test_can_skip_ahead(self):
        self.post_status("out_for_delivery")
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "out_for_delivery")

    def test_cancel_restocks_and_reverses_sales_count(self):
        self.post_status("cancelled")
        self.order.refresh_from_db(); self.tee_m.refresh_from_db(); self.tee.refresh_from_db()
        self.assertEqual(self.order.status, "cancelled")
        self.assertEqual(self.tee_m.stock, 10)
        self.assertEqual(self.tee.sales_count, 0)

    def test_cancelling_paid_card_order_marks_refunded(self):
        card = make_order(self.customer, self.boot, self.boot_42, qty=1, method=Order.CARD, paid=Order.PAY_PAID)
        self.post_status("cancelled", order=card)
        card.refresh_from_db()
        self.assertEqual((card.status, card.payment_status), ("cancelled", "refunded"))

    def test_delivering_cash_order_marks_it_paid(self):
        self.post_status("delivered")
        self.order.refresh_from_db()
        self.assertEqual((self.order.status, self.order.payment_status), ("delivered", "paid"))

    def test_final_orders_are_locked(self):
        self.post_status("delivered")
        response = self.post_status("cancelled")
        self.assertContains(response, "be changed")
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "delivered")
        self.assertNotContains(self.client.get(reverse("dashboard:order_detail", args=[self.order.number])), "Update order")

    def test_invalid_status_is_rejected(self):
        response = self.post_status("teleported")
        self.assertContains(response, "valid next status")
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "pending")

    def test_customer_cannot_change_status(self):
        self.client.force_login(self.customer)
        response = self.client.post(reverse("dashboard:order_status", args=[self.order.number]), {"status": "delivered"})
        self.assertEqual(response.status_code, 403)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "pending")

    def test_unknown_order_is_404(self):
        self.assertEqual(self.client.get(reverse("dashboard:order_detail", args=["NG-NOPE"])).status_code, 404)


class UserTests(Base):
    def test_list_and_filters(self):
        make_order(self.customer, self.tee, self.tee_m, qty=2)
        self.login()
        url = reverse("dashboard:user_list")
        users = lambda **p: [u.email for u in self.client.get(url, p).context["page_obj"]]
        self.assertCountEqual(users(), [self.staff.email, self.boss.email, self.customer.email])
        self.assertEqual(users(role="customers"), [self.customer.email])
        self.assertCountEqual(users(role="staff"), [self.staff.email, self.boss.email])
        self.assertEqual(users(q="otieno"), [self.customer.email])
        self.assertEqual(users(state="inactive"), [])
        row = next(u for u in self.client.get(url).context["page_obj"] if u == self.customer)
        self.assertEqual((row.order_count, row.spent), (1, Decimal("60")))

    def test_detail_shows_orders_and_addresses(self):
        order = make_order(self.customer, self.tee, self.tee_m)
        self.login()
        response = self.client.get(reverse("dashboard:user_detail", args=[self.customer.pk]))
        self.assertContains(response, order.number)
        self.assertContains(response, "Deactivate account")

    def test_staff_can_deactivate_and_reactivate_a_customer(self):
        self.login()
        url = reverse("dashboard:user_toggle", args=[self.customer.pk, "active"])
        self.client.post(url)
        self.customer.refresh_from_db()
        self.assertFalse(self.customer.is_active)
        self.client.post(url)
        self.customer.refresh_from_db()
        self.assertTrue(self.customer.is_active)

    def test_deactivated_customer_cannot_log_in(self):
        self.login()
        self.client.post(reverse("dashboard:user_toggle", args=[self.customer.pk, "active"]))
        self.client.logout()
        self.assertFalse(self.client.login(username="amina@example.com", password=PASSWORD))

    def test_nobody_can_change_themselves_or_superusers(self):
        self.login()
        self.client.post(reverse("dashboard:user_toggle", args=[self.staff.pk, "active"]))
        self.client.post(reverse("dashboard:user_toggle", args=[self.boss.pk, "active"]))
        self.staff.refresh_from_db(); self.boss.refresh_from_db()
        self.assertTrue(self.staff.is_active and self.boss.is_active)
        self.login(self.boss)
        self.client.post(reverse("dashboard:user_toggle", args=[self.boss.pk, "active"]))
        self.boss.refresh_from_db()
        self.assertTrue(self.boss.is_active)

    def test_plain_staff_cannot_touch_other_staff_or_grant_staff(self):
        other = User.objects.create_user("other@example.com", "other@example.com", PASSWORD, is_staff=True)
        self.login()
        self.client.post(reverse("dashboard:user_toggle", args=[other.pk, "active"]))
        self.client.post(reverse("dashboard:user_toggle", args=[self.customer.pk, "staff"]))
        other.refresh_from_db(); self.customer.refresh_from_db()
        self.assertTrue(other.is_active)
        self.assertFalse(self.customer.is_staff)

    def test_superuser_can_grant_and_remove_staff(self):
        self.login(self.boss)
        url = reverse("dashboard:user_toggle", args=[self.customer.pk, "staff"])
        self.client.post(url)
        self.customer.refresh_from_db()
        self.assertTrue(self.customer.is_staff)
        self.client.post(url)
        self.customer.refresh_from_db()
        self.assertFalse(self.customer.is_staff)

    def test_unknown_action_is_refused(self):
        self.login(self.boss)
        self.client.post(reverse("dashboard:user_toggle", args=[self.customer.pk, "superuser"]))
        self.customer.refresh_from_db()
        self.assertFalse(self.customer.is_superuser)
