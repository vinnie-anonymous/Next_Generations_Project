import re

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase
from django.urls import reverse

from .models import Address

User = get_user_model()
PASSWORD = "Sup3r-Secret-Pass!"


def make_user(email="amina@example.com", **extra):
    return User.objects.create_user(username=email, email=email, password=PASSWORD, first_name="Amina", **extra)


class SignUpTests(TestCase):
    url = reverse("accounts:signup")
    data = {"first_name": "Amina", "last_name": "Otieno", "email": "Amina@Example.com",
            "password1": PASSWORD, "password2": PASSWORD}

    def test_signup_creates_user_and_logs_in(self):
        response = self.client.post(self.url, self.data)
        self.assertRedirects(response, "/")
        user = User.objects.get()
        self.assertEqual(user.email, "amina@example.com")
        self.assertEqual(user.username, "amina@example.com")
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)

    def test_duplicate_email_is_rejected_ignoring_case(self):
        make_user()
        response = self.client.post(self.url, self.data)
        self.assertEqual(response.status_code, 200)
        self.assertIn("email", response.context["form"].errors)
        self.assertEqual(User.objects.count(), 1)

    def test_weak_and_mismatched_passwords_are_rejected(self):
        weak = self.client.post(self.url, {**self.data, "password1": "12345678", "password2": "12345678"})
        self.assertIn("password1", weak.context["form"].errors)
        mismatch = self.client.post(self.url, {**self.data, "password2": "Different-Pass-9!"})
        self.assertIn("password2", mismatch.context["form"].errors)
        self.assertEqual(User.objects.count(), 0)

    def test_signup_ignores_unsafe_next(self):
        response = self.client.post(self.url, {**self.data, "next": "https://evil.example.com/"})
        self.assertRedirects(response, "/")


class LoginTests(TestCase):
    url = reverse("accounts:login")

    def setUp(self):
        self.user = make_user()

    def test_login_with_email_any_case(self):
        response = self.client.post(self.url, {"username": "AMINA@example.com", "password": PASSWORD})
        self.assertRedirects(response, "/")
        self.assertIn("_auth_user_id", self.client.session)

    def test_wrong_password(self):
        response = self.client.post(self.url, {"username": "amina@example.com", "password": "nope"})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_staff_can_still_use_username(self):
        User.objects.create_superuser("boss", "", PASSWORD)
        self.client.post(self.url, {"username": "boss", "password": PASSWORD})
        self.assertIn("_auth_user_id", self.client.session)

    def test_remember_me(self):
        self.client.post(self.url, {"username": "amina@example.com", "password": PASSWORD})
        self.assertTrue(self.client.session.get_expire_at_browser_close())
        self.client.post(reverse("accounts:logout"))
        self.client.post(self.url, {"username": "amina@example.com", "password": PASSWORD, "remember_me": "on"})
        self.assertFalse(self.client.session.get_expire_at_browser_close())

    def test_next_is_followed_when_safe(self):
        response = self.client.post(self.url, {"username": "amina@example.com", "password": PASSWORD, "next": "/shop/"})
        self.assertRedirects(response, "/shop/")

    def test_logout_needs_post(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse("accounts:logout")).status_code, 405)
        self.client.post(reverse("accounts:logout"))
        self.assertNotIn("_auth_user_id", self.client.session)


class ProfileTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.client.force_login(self.user)

    def test_login_required(self):
        self.client.logout()
        response = self.client.get(reverse("accounts:profile"))
        self.assertRedirects(response, "/accounts/login/?next=/accounts/profile/")

    def test_update_details_keeps_username_in_step_with_email(self):
        self.client.post(reverse("accounts:profile"), {
            "first_name": "Amina", "last_name": "Otieno", "email": "new@example.com", "phone": "0700 000 000"})
        self.user.refresh_from_db()
        self.assertEqual((self.user.email, self.user.username, self.user.last_name),
                         ("new@example.com", "new@example.com", "Otieno"))
        self.assertEqual(self.user.profile.phone, "0700 000 000")

    def test_cannot_take_another_customers_email(self):
        make_user("taken@example.com")
        response = self.client.post(reverse("accounts:profile"), {
            "first_name": "Amina", "last_name": "", "email": "taken@example.com", "phone": ""})
        self.assertIn("email", response.context["form"].errors)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "amina@example.com")


class AddressTests(TestCase):
    payload = {"full_name": "Amina Otieno", "phone": "0700", "line1": "1 Main St", "city": "Nanyuki", "country": "Kenya"}

    def setUp(self):
        self.user = make_user()
        self.client.force_login(self.user)

    def add(self, **extra):
        return self.client.post(reverse("accounts:address_add"), {**self.payload, **extra})

    def test_first_address_is_default_and_default_can_move(self):
        self.add()
        self.add(line1="2 Side St")
        first, second = Address.objects.order_by("id")
        self.assertTrue(first.is_default and not second.is_default)
        self.client.post(reverse("accounts:address_default", args=[second.pk]))
        first.refresh_from_db(); second.refresh_from_db()
        self.assertTrue(second.is_default and not first.is_default)

    def test_deleting_default_promotes_another(self):
        self.add(); self.add(line1="2 Side St")
        default = Address.objects.get(is_default=True)
        self.client.post(reverse("accounts:address_delete", args=[default.pk]))
        self.assertEqual(Address.objects.count(), 1)
        self.assertTrue(Address.objects.get().is_default)

    def test_other_users_addresses_are_off_limits(self):
        other = Address.objects.create(user=make_user("b@example.com"), **self.payload)
        self.assertEqual(self.client.get(reverse("accounts:address_edit", args=[other.pk])).status_code, 404)
        self.client.post(reverse("accounts:address_delete", args=[other.pk]))
        self.assertTrue(Address.objects.filter(pk=other.pk).exists())

    def test_delete_requires_post(self):
        address = Address.objects.create(user=self.user, **self.payload)
        self.assertEqual(self.client.get(reverse("accounts:address_delete", args=[address.pk])).status_code, 405)


class PasswordTests(TestCase):
    NEW = "An0ther-Strong-Pass!"

    def setUp(self):
        self.user = make_user()

    def test_change_password_keeps_session(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse("accounts:password_change"), {
            "old_password": PASSWORD, "new_password1": self.NEW, "new_password2": self.NEW})
        self.assertRedirects(response, reverse("accounts:profile"))
        self.assertEqual(self.client.get(reverse("accounts:profile")).status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(self.NEW))

    def test_full_reset_flow(self):
        response = self.client.post(reverse("accounts:password_reset"), {"email": "amina@example.com"})
        self.assertRedirects(response, reverse("accounts:password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)
        link = re.search(r"http://testserver(/accounts/reset/\S+)", mail.outbox[0].body).group(1)
        page = self.client.get(link, follow=True)
        self.assertTrue(page.context["validlink"])
        post_url = page.redirect_chain[-1][0]
        done = self.client.post(post_url, {"new_password1": self.NEW, "new_password2": self.NEW})
        self.assertRedirects(done, reverse("accounts:password_reset_complete"))
        self.assertTrue(self.client.login(username="amina@example.com", password=self.NEW))

    def test_reset_for_unknown_email_reveals_nothing(self):
        response = self.client.post(reverse("accounts:password_reset"), {"email": "ghost@example.com"})
        self.assertRedirects(response, reverse("accounts:password_reset_done"))
        self.assertEqual(len(mail.outbox), 0)

    def test_bad_reset_link_shows_expired_page(self):
        page = self.client.get("/accounts/reset/MQ/bad-token/")
        self.assertFalse(page.context["validlink"])


class PageRenderTests(TestCase):
    def test_public_pages_render(self):
        for name in ("login", "signup", "password_reset", "password_reset_done", "password_reset_complete"):
            self.assertEqual(self.client.get(reverse(f"accounts:{name}")).status_code, 200, name)

    def test_logged_in_pages_render(self):
        self.client.force_login(make_user())
        for name in ("profile", "address_add", "password_change"):
            self.assertEqual(self.client.get(reverse(f"accounts:{name}")).status_code, 200, name)
        self.assertContains(self.client.get("/"), 'action="/accounts/logout/"')
