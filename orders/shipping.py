from decimal import Decimal

from django.conf import settings

SHIPPING_METHODS = {
    "standard": {"label": "Standard delivery", "days": "3 to 5 business days", "max_days": 5, "price": Decimal("5.00")},
    "express": {"label": "Express delivery", "days": "1 to 2 business days", "max_days": 2, "price": Decimal("15.00")},
}


def shipping_cost(method, subtotal_after_discount):
    """Standard delivery is free once the cart reaches the free-shipping threshold."""
    if method == "standard" and subtotal_after_discount >= Decimal(str(settings.FREE_SHIPPING_THRESHOLD)):
        return Decimal("0.00")
    return SHIPPING_METHODS[method]["price"]
