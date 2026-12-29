from django.conf import settings


def site(request):
    """Makes store-wide values available in every template."""
    return {
        "SITE_NAME": settings.SITE_NAME,
        "CURRENCY": settings.CURRENCY_SYMBOL,
        "FREE_SHIPPING_THRESHOLD": settings.FREE_SHIPPING_THRESHOLD,
        "STORE": {
            "address": settings.STORE_ADDRESS, "phone": settings.STORE_PHONE,
            "email": settings.STORE_EMAIL, "hours": settings.STORE_HOURS,
        },
    }
