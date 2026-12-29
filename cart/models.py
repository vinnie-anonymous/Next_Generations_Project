from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

TWO_PLACES = Decimal("0.01")


class Coupon(models.Model):
    PERCENT = "percent"
    FIXED = "fixed"
    KIND_CHOICES = [(PERCENT, "Percentage off"), (FIXED, "Fixed amount off")]

    code = models.CharField(max_length=30, unique=True)
    kind = models.CharField(max_length=10, choices=KIND_CHOICES, default=PERCENT)
    value = models.DecimalField(max_digits=8, decimal_places=2, help_text="A percentage (10 means 10%) or an amount (5.00).")
    min_subtotal = models.DecimalField(max_digits=8, decimal_places=2, default=0, help_text="Minimum cart subtotal needed to use the code.")
    first_order_only = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    valid_from = models.DateTimeField(null=True, blank=True)
    valid_until = models.DateTimeField(null=True, blank=True)
    usage_limit = models.PositiveIntegerField(null=True, blank=True, help_text="Leave empty for unlimited.")
    times_used = models.PositiveIntegerField(default=0)

    def __str__(self):
        return self.code

    def clean(self):
        if self.kind == self.PERCENT and self.value is not None and not (0 < self.value <= 100):
            raise ValidationError({"value": "A percentage must be between 0 and 100."})

    def save(self, *args, **kwargs):
        self.code = self.code.strip().upper()
        super().save(*args, **kwargs)

    def error_for(self, subtotal, user):
        """Returns an error message, or None when the code can be used."""
        now = timezone.now()
        if not self.is_active or (self.valid_from and now < self.valid_from) or (self.valid_until and now > self.valid_until):
            return "This code isn't valid."
        if self.usage_limit is not None and self.times_used >= self.usage_limit:
            return "This code has been fully redeemed."
        if subtotal < self.min_subtotal:
            return f"Spend {settings.CURRENCY_SYMBOL}{self.min_subtotal:.2f} or more to use this code."
        if self.first_order_only:
            if not user.is_authenticated:
                return "Log in to use this code."
            from orders.models import Order

            if Order.objects.filter(user=user).exclude(status=Order.CANCELLED).exists():
                return "This code is for first orders only."
        return None

    def discount_for(self, subtotal):
        if self.kind == self.PERCENT:
            amount = (subtotal * self.value / 100).quantize(TWO_PLACES, ROUND_HALF_UP)
        else:
            amount = self.value
        return min(amount, subtotal)
