import secrets
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.db.models import F
from django.urls import reverse
from django.utils import timezone

NUMBER_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


class Order(models.Model):
    PENDING, CONFIRMED, SHIPPED, OUT_FOR_DELIVERY, DELIVERED, CANCELLED = (
        "pending", "confirmed", "shipped", "out_for_delivery", "delivered", "cancelled")
    STATUS_CHOICES = [
        (PENDING, "Order placed"), (CONFIRMED, "Confirmed"), (SHIPPED, "Shipped"),
        (OUT_FOR_DELIVERY, "Out for delivery"), (DELIVERED, "Delivered"), (CANCELLED, "Cancelled"),
    ]
    FLOW = [PENDING, CONFIRMED, SHIPPED, OUT_FOR_DELIVERY, DELIVERED]

    COD, CARD = "cod", "card"
    PAYMENT_CHOICES = [(COD, "Cash on delivery"), (CARD, "Card (test payment)")]
    PAY_PENDING, PAY_PAID, PAY_REFUNDED = "pending", "paid", "refunded"
    PAYMENT_STATUS_CHOICES = [(PAY_PENDING, "Pending"), (PAY_PAID, "Paid"), (PAY_REFUNDED, "Refunded")]

    number = models.CharField(max_length=20, unique=True, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="orders")
    email = models.EmailField(blank=True)

    # Delivery address, copied from the customer's choice so later edits never change an old order
    full_name = models.CharField(max_length=120)
    phone = models.CharField(max_length=30)
    line1 = models.CharField(max_length=200)
    line2 = models.CharField(max_length=200, blank=True)
    city = models.CharField(max_length=100)
    region = models.CharField(max_length=100, blank=True)
    postal_code = models.CharField(max_length=20, blank=True)
    country = models.CharField(max_length=100)

    shipping_method = models.CharField(max_length=20)
    shipping_label = models.CharField(max_length=60)
    shipping_cost = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    estimated_delivery = models.DateField(null=True, blank=True)

    payment_method = models.CharField(max_length=10, choices=PAYMENT_CHOICES)
    payment_status = models.CharField(max_length=10, choices=PAYMENT_STATUS_CHOICES, default=PAY_PENDING)
    card_last4 = models.CharField(max_length=4, blank=True)

    coupon_code = models.CharField(max_length=30, blank=True)
    subtotal = models.DecimalField(max_digits=10, decimal_places=2)
    discount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=10, decimal_places=2)

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.number

    def save(self, *args, **kwargs):
        if not self.number:
            while True:
                candidate = "NG-" + "".join(secrets.choice(NUMBER_ALPHABET) for _ in range(8))
                if not Order.objects.filter(number=candidate).exists():
                    self.number = candidate
                    break
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("orders:detail", kwargs={"number": self.number})

    @property
    def is_cancellable(self):
        return self.status == self.PENDING

    @property
    def item_count(self):
        return sum(item.quantity for item in self.items.all())

    def set_status(self, new_status, note=""):
        """The one place status changes happen (customer cancel and the admin panel both use it)."""
        old_status = self.status
        if new_status == old_status:
            return
        self.status = new_status
        if new_status == self.CANCELLED:
            self._restock()
            if self.payment_status == self.PAY_PAID:
                self.payment_status = self.PAY_REFUNDED
        if new_status == self.DELIVERED and self.payment_method == self.COD:
            self.payment_status = self.PAY_PAID  # cash is collected on delivery
        self.save()
        OrderEvent.objects.create(order=self, status=new_status, note=note)

    def _restock(self):
        from catalog.models import Product, ProductVariant

        for item in self.items.all():
            if item.variant_id:
                ProductVariant.objects.filter(pk=item.variant_id).update(stock=F("stock") + item.quantity)
            if item.product_id:
                Product.objects.filter(pk=item.product_id, sales_count__gte=item.quantity).update(
                    sales_count=F("sales_count") - item.quantity)

    @staticmethod
    def delivery_date(days):
        return timezone.localdate() + timedelta(days=days)


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey("catalog.Product", null=True, on_delete=models.SET_NULL, related_name="+")
    variant = models.ForeignKey("catalog.ProductVariant", null=True, on_delete=models.SET_NULL, related_name="+")
    name = models.CharField(max_length=200)
    size = models.CharField(max_length=20, blank=True)
    color = models.CharField(max_length=30, blank=True)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    quantity = models.PositiveIntegerField()

    def __str__(self):
        return f"{self.quantity} x {self.name}"

    @property
    def line_total(self):
        return self.unit_price * self.quantity


class OrderEvent(models.Model):
    """One row per status change. The tracking page uses these for its dates."""

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="events")
    status = models.CharField(max_length=20, choices=Order.STATUS_CHOICES)
    note = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]

    def __str__(self):
        return f"{self.order.number}: {self.status}"
