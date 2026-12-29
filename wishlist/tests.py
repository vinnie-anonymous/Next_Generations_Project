from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from catalog.models import Category, Product

from .models import WishlistItem

User = get_user_model()


class WishlistTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("a@example.com", "a@example.com", "pass-12345-Xy")
        category = Category.objects.create(name="Shoes")
        self.product = Product.objects.create(name="Boot", category=category, price=Decimal("90"))
        self.toggle = reverse("wishlist:toggle", args=[self.product.pk])

    def test_toggle_adds_then_removes(self):
        self.client.force_login(self.user)
        self.client.post(self.toggle)
        self.assertEqual(WishlistItem.objects.count(), 1)
        self.client.post(self.toggle)
        self.assertEqual(WishlistItem.objects.count(), 0)

    def test_anonymous_is_sent_to_login_and_back(self):
        response = self.client.post(self.toggle, {"next": "/shop/"})
        self.assertRedirects(response, "/accounts/login/?next=/shop/")
        self.assertEqual(WishlistItem.objects.count(), 0)

    def test_toggle_needs_post(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(self.toggle).status_code, 405)

    def test_ajax_responses(self):
        ajax = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"}
        self.assertEqual(self.client.post(self.toggle, **ajax).status_code, 401)
        self.client.force_login(self.user)
        self.assertEqual(self.client.post(self.toggle, **ajax).json(), {"wishlisted": True, "count": 1})
        self.assertEqual(self.client.post(self.toggle, **ajax).json(), {"wishlisted": False, "count": 0})

    def test_unsafe_next_is_ignored(self):
        self.client.force_login(self.user)
        response = self.client.post(self.toggle, {"next": "https://evil.example.com/"})
        self.assertRedirects(response, self.product.get_absolute_url())

    def test_page_lists_only_own_items_and_hides_inactive(self):
        other = User.objects.create_user("b@example.com", "b@example.com", "pass-12345-Xy")
        hidden = Product.objects.create(name="Gone", category=self.product.category, price=Decimal("5"), is_active=False)
        WishlistItem.objects.create(user=self.user, product=self.product)
        WishlistItem.objects.create(user=self.user, product=hidden)
        WishlistItem.objects.create(user=other, product=Product.objects.create(name="Other", category=self.product.category, price=Decimal("5")))
        self.client.force_login(self.user)
        page = self.client.get(reverse("wishlist:list"))
        self.assertEqual([p.name for p in page.context["products"]], ["Boot"])

    def test_page_requires_login(self):
        self.assertRedirects(self.client.get(reverse("wishlist:list")), "/accounts/login/?next=/wishlist/")

    def test_card_shows_filled_heart_for_saved_product(self):
        self.client.force_login(self.user)
        WishlistItem.objects.create(user=self.user, product=self.product)
        self.assertContains(self.client.get(reverse("catalog:shop")), "bi-heart-fill")
