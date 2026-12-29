from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import Category, Product, ProductVariant, Review


class CatalogTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.clothing = Category.objects.create(name="Clothing")
        cls.men = Category.objects.create(name="Men", parent=cls.clothing)
        cls.shoes = Category.objects.create(name="Shoes")
        cls.tee = Product.objects.create(name="Basic Tee", category=cls.men, price=Decimal("30"), brand="NG")
        ProductVariant.objects.create(product=cls.tee, size="M", color="Black", stock=5)
        cls.boot = Product.objects.create(name="Boot", category=cls.shoes, price=Decimal("100"), sale_price=Decimal("80"))
        ProductVariant.objects.create(product=cls.boot, size="42", color="Brown", stock=2)
        cls.hidden = Product.objects.create(name="Hidden", category=cls.shoes, price=Decimal("10"), is_active=False)

    def names(self, response):
        return [p.name for p in response.context["page_obj"]]

    def test_price_helpers(self):
        self.assertTrue(self.boot.on_sale)
        self.assertEqual(self.boot.current_price, Decimal("80"))
        self.assertEqual(self.boot.discount_percent, 20)
        self.assertFalse(self.tee.on_sale)

    def test_slugs_are_unique(self):
        twin = Product.objects.create(name="Basic Tee", category=self.men, price=1)
        self.assertNotEqual(twin.slug, self.tee.slug)

    def test_shop_hides_inactive_products(self):
        names = self.names(self.client.get(reverse("catalog:shop")))
        self.assertCountEqual(names, ["Basic Tee", "Boot"])

    def test_top_category_includes_subcategories(self):
        response = self.client.get(reverse("catalog:clothing"))
        self.assertEqual(self.names(response), ["Basic Tee"])

    def test_size_and_colour_filters(self):
        url = reverse("catalog:shop")
        self.assertEqual(self.names(self.client.get(url, {"size": "42"})), ["Boot"])
        self.assertEqual(self.names(self.client.get(url, {"color": "Black"})), ["Basic Tee"])
        self.assertEqual(self.names(self.client.get(url, {"size": "42", "color": "Black"})), [])

    def test_price_filter_uses_sale_price(self):
        url = reverse("catalog:shop")
        self.assertCountEqual(self.names(self.client.get(url, {"price_max": "85"})), ["Basic Tee", "Boot"])
        self.assertEqual(self.names(self.client.get(url, {"price_max": "50"})), ["Basic Tee"])

    def test_sorting(self):
        response = self.client.get(reverse("catalog:shop"), {"sort": "price_desc"})
        self.assertEqual(self.names(response), ["Boot", "Basic Tee"])

    def test_search(self):
        url = reverse("catalog:search")
        self.assertEqual(self.names(self.client.get(url, {"q": "boot"})), ["Boot"])
        self.assertEqual(self.names(self.client.get(url, {"q": "ng"})), ["Basic Tee"])
        self.assertEqual(self.names(self.client.get(url, {"q": ""})), [])

    def test_product_detail(self):
        self.assertEqual(self.client.get(self.tee.get_absolute_url()).status_code, 200)
        self.assertEqual(self.client.get(self.hidden.get_absolute_url()).status_code, 404)


class ReviewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        category = Category.objects.create(name="Clothing")
        cls.product = Product.objects.create(name="Reviewable Tee", category=category, price=Decimal("25"))
        cls.user = get_user_model().objects.create_user(username="reviewer", password="test-pass-123")

    def test_customer_can_submit_review_for_moderation(self):
        self.client.force_login(self.user)
        response = self.client.post(self.product.get_absolute_url(), {
            "rating": "5", "title": "Great fit", "body": "Comfortable and well made.",
        })

        self.assertRedirects(response, self.product.get_absolute_url())
        review = Review.objects.get(product=self.product, user=self.user)
        self.assertFalse(review.is_approved)

    def test_review_form_rejects_out_of_range_rating(self):
        self.client.force_login(self.user)
        response = self.client.post(self.product.get_absolute_url(), {
            "rating": "6", "title": "Great fit", "body": "Comfortable and well made.",
        })

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["review_form"].errors)
        self.assertFalse(Review.objects.exists())

    def test_resubmitting_review_updates_it_and_requires_approval_again(self):
        review = Review.objects.create(
            product=self.product, user=self.user, rating=4, title="Good", body="A good product.", is_approved=True,
        )
        self.client.force_login(self.user)
        self.client.post(self.product.get_absolute_url(), {
            "rating": "3", "title": "Updated", "body": "Changed my mind.",
        })

        review.refresh_from_db()
        self.assertEqual(Review.objects.filter(product=self.product, user=self.user).count(), 1)
        self.assertEqual(review.title, "Updated")
        self.assertFalse(review.is_approved)

    def test_only_approved_reviews_are_displayed(self):
        Review.objects.create(
            product=self.product, user=self.user, rating=5, title="Approved", body="Looks good.", is_approved=True,
        )
        response = self.client.get(self.product.get_absolute_url())

        self.assertContains(response, "Approved")
        self.assertContains(response, "5.0 / 5")
