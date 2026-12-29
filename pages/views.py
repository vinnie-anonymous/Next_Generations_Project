from django.conf import settings
from django.contrib import messages
from django.core.mail import EmailMessage, send_mail
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.views import _safe_next
from catalog.models import Category, Product
from orders.shipping import SHIPPING_METHODS

from .content import faq_groups
from .forms import ContactForm, NewsletterForm
from .models import ContactMessage, Subscriber


def home(request):
    products = Product.objects.filter(is_active=True).select_related("category").prefetch_related("images")
    return render(request, "pages/home.html", {
        "categories": Category.objects.filter(parent__isnull=True, is_active=True).prefetch_related("children"),
        "new_arrivals": products.order_by("-created_at")[:4],
        "best_sellers": products.order_by("-sales_count", "-created_at")[:4],
    })


def about(request):
    return render(request, "pages/about.html", {
        "categories": Category.objects.filter(parent__isnull=True, is_active=True),
    })


def contact(request):
    initial = {}
    if request.user.is_authenticated:
        initial = {"name": request.user.get_full_name(), "email": request.user.email}
    form = ContactForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        if not data["website"]:  # honeypot empty, so this is a real visitor
            ContactMessage.objects.create(
                name=data["name"], email=data["email"], subject=data["subject"], message=data["message"],
                user=request.user if request.user.is_authenticated else None)
            EmailMessage(
                subject=f"[Contact form] {data['subject']}",
                body=f"From: {data['name']} <{data['email']}>\n\n{data['message']}",
                from_email=settings.DEFAULT_FROM_EMAIL, to=[settings.STORE_EMAIL], reply_to=[data["email"]],
            ).send(fail_silently=True)
        messages.success(request, "Thanks for getting in touch. We will reply within 1 to 2 business days.")
        return redirect("pages:contact")
    return render(request, "pages/contact.html", {"form": form})


def faq(request):
    return render(request, "pages/faq.html", {"groups": faq_groups()})


def terms(request):
    methods = [{"label": m["label"], "days": m["days"], "price": m["price"], "key": key} for key, m in SHIPPING_METHODS.items()]
    return render(request, "pages/terms.html", {"shipping_methods": methods})


# ---------- Newsletter ----------

def _subscribe(request, email):
    email = email.strip().lower()
    subscriber, created = Subscriber.objects.get_or_create(email=email)
    reactivated = False
    if not created and not subscriber.is_active:
        subscriber.is_active, subscriber.unsubscribed_at = True, None
        subscriber.save(update_fields=["is_active", "unsubscribed_at"])
        reactivated = True
    if created or reactivated:
        link = request.build_absolute_uri(reverse("pages:newsletter_unsubscribe", args=[subscriber.token]))
        send_mail(
            f"Welcome to {settings.SITE_NAME}",
            f"Thanks for subscribing to {settings.SITE_NAME}. You will get one email a week with new arrivals and offers.\n\n"
            f"If you change your mind, you can unsubscribe here:\n{link}\n",
            settings.DEFAULT_FROM_EMAIL, [email], fail_silently=True)


@require_POST
def newsletter_subscribe(request):
    form = NewsletterForm(request.POST)
    if form.is_valid():
        ok, message = True, "Thanks, you're on the list."
        if not form.cleaned_data["website"]:
            _subscribe(request, form.cleaned_data["email"])
    else:
        ok, message = False, "Please enter a valid email address."

    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        return JsonResponse({"ok": ok, "message": message}, status=200 if ok else 400)
    (messages.success if ok else messages.error)(request, message)
    return redirect(_safe_next(request) or "pages:home")


def newsletter_unsubscribe(request, token):
    subscriber = get_object_or_404(Subscriber, token=token)
    done = False
    if request.method == "POST":
        if subscriber.is_active:
            subscriber.is_active, subscriber.unsubscribed_at = False, timezone.now()
            subscriber.save(update_fields=["is_active", "unsubscribed_at"])
        done = True
    return render(request, "pages/newsletter_unsubscribe.html", {"subscriber": subscriber, "done": done})


# ---------- Errors ----------

def page_not_found(request, exception=None):
    return render(request, "404.html", status=404)


def preview_404(request):
    """Lets you see the 404 page while DEBUG is True."""
    if not settings.DEBUG:
        raise Http404
    return render(request, "404.html", status=404)
