from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase
from django.urls import reverse

from .models import ContactMessage, Subscriber

User = get_user_model()
AJAX = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"}


class StaticPageTests(TestCase):
    def test_pages_render(self):
        for name in ("home", "about", "contact", "faq", "terms"):
            self.assertEqual(self.client.get(reverse(f"pages:{name}")).status_code, 200, name)

    def test_faq_and_policies_use_the_real_shipping_numbers(self):
        faq = self.client.get(reverse("pages:faq"))
        self.assertContains(faq, "free on orders of $75 or more")
        self.assertContains(faq, "Express delivery is $15.00")
        terms = self.client.get(reverse("pages:terms"))
        for text in ("Standard delivery", "Express delivery", "$5.00", "$15.00", 'id="returns"', 'id="privacy"'):
            self.assertContains(terms, text)

    def test_footer_links_resolve(self):
        home = self.client.get("/")
        for path in ("/faq/", "/contact/", "/terms/", "/about/"):
            self.assertContains(home, f'href="{path}"')

    def test_contact_details_come_from_settings(self):
        self.assertContains(self.client.get(reverse("pages:contact")), "support@nextgenerations.example")


class ContactTests(TestCase):
    url = reverse("pages:contact")
    data = {"name": "Amina", "email": "amina@example.com", "subject": "Where is my order?", "message": "Please help."}

    def test_message_is_saved_and_emailed_with_reply_to(self):
        response = self.client.post(self.url, self.data)
        self.assertRedirects(response, self.url)
        saved = ContactMessage.objects.get()
        self.assertEqual((saved.email, saved.subject, saved.is_resolved), ("amina@example.com", "Where is my order?", False))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].reply_to, ["amina@example.com"])
        self.assertIn("Please help.", mail.outbox[0].body)

    def test_invalid_submission_shows_errors_and_saves_nothing(self):
        response = self.client.post(self.url, {**self.data, "email": "not-an-email", "message": ""})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.context["form"].errors), {"email", "message"})
        self.assertEqual(ContactMessage.objects.count(), 0)

    def test_honeypot_is_dropped_silently(self):
        response = self.client.post(self.url, {**self.data, "website": "http://spam.example"})
        self.assertRedirects(response, self.url)
        self.assertEqual((ContactMessage.objects.count(), len(mail.outbox)), (0, 0))

    def test_subject_line_breaks_are_removed(self):
        self.client.post(self.url, {**self.data, "subject": "Hello\r\nBcc: victim@example.com"})
        self.assertNotIn("\n", mail.outbox[0].subject)
        self.assertEqual(ContactMessage.objects.get().subject, "Hello Bcc: victim@example.com")

    def test_logged_in_user_is_prefilled_and_linked(self):
        user = User.objects.create_user("amina@example.com", "amina@example.com", "pass-12345-Xy", first_name="Amina", last_name="Otieno")
        self.client.force_login(user)
        form = self.client.get(self.url).context["form"]
        self.assertEqual((form.initial["name"], form.initial["email"]), ("Amina Otieno", "amina@example.com"))
        self.client.post(self.url, self.data)
        self.assertEqual(ContactMessage.objects.get().user, user)


class NewsletterTests(TestCase):
    subscribe = reverse("pages:newsletter_subscribe")

    def test_subscribe_stores_lowercase_and_sends_welcome_with_unsubscribe_link(self):
        response = self.client.post(self.subscribe, {"email": "Fan@Example.com", "next": "/"})
        self.assertRedirects(response, "/")
        subscriber = Subscriber.objects.get()
        self.assertEqual((subscriber.email, subscriber.is_active), ("fan@example.com", True))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(reverse("pages:newsletter_unsubscribe", args=[subscriber.token]), mail.outbox[0].body)

    def test_subscribing_twice_makes_one_subscriber_and_one_email(self):
        for email in ("fan@example.com", "FAN@example.com"):
            self.client.post(self.subscribe, {"email": email})
        self.assertEqual((Subscriber.objects.count(), len(mail.outbox)), (1, 1))

    def test_invalid_email_and_honeypot(self):
        self.client.post(self.subscribe, {"email": "nope"})
        self.client.post(self.subscribe, {"email": "bot@example.com", "website": "x"})
        self.assertEqual(Subscriber.objects.count(), 0)

    def test_ajax_responses(self):
        ok = self.client.post(self.subscribe, {"email": "fan@example.com"}, **AJAX)
        self.assertEqual((ok.status_code, ok.json()["ok"]), (200, True))
        bad = self.client.post(self.subscribe, {"email": "nope"}, **AJAX)
        self.assertEqual((bad.status_code, bad.json()["ok"]), (400, False))

    def test_unsafe_next_is_ignored_and_get_is_not_allowed(self):
        response = self.client.post(self.subscribe, {"email": "fan@example.com", "next": "https://evil.example.com/"})
        self.assertRedirects(response, "/")
        self.assertEqual(self.client.get(self.subscribe).status_code, 405)

    def test_unsubscribe_needs_a_post_and_can_be_undone(self):
        self.client.post(self.subscribe, {"email": "fan@example.com"})
        subscriber = Subscriber.objects.get()
        url = reverse("pages:newsletter_unsubscribe", args=[subscriber.token])
        self.assertEqual(self.client.get(url).status_code, 200)
        subscriber.refresh_from_db()
        self.assertTrue(subscriber.is_active)  # visiting the link alone changes nothing
        self.client.post(url)
        subscriber.refresh_from_db()
        self.assertFalse(subscriber.is_active)
        self.assertIsNotNone(subscriber.unsubscribed_at)
        mail.outbox.clear()
        self.client.post(self.subscribe, {"email": "fan@example.com"})
        subscriber.refresh_from_db()
        self.assertTrue(subscriber.is_active)
        self.assertEqual(len(mail.outbox), 1)

    def test_bad_token_is_404(self):
        self.assertEqual(self.client.get(reverse("pages:newsletter_unsubscribe", args=["nope"])).status_code, 404)

    def test_home_page_form_points_at_the_subscribe_view(self):
        self.assertContains(self.client.get("/"), f'action="{self.subscribe}"')
