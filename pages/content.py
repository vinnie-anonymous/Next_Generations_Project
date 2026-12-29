from django.conf import settings

from orders.shipping import SHIPPING_METHODS


def faq_groups():
    """FAQ text. Amounts come from settings so the answers never disagree with checkout."""
    cur = settings.CURRENCY_SYMBOL
    threshold = settings.FREE_SHIPPING_THRESHOLD
    standard, express = SHIPPING_METHODS["standard"], SHIPPING_METHODS["express"]
    return [
        ("Orders and delivery", [
            ("How long does delivery take?",
             f"Standard delivery takes {standard['days']} and express delivery takes {express['days']}. "
             "You will see an estimated delivery date as soon as you place your order."),
            ("How much does delivery cost?",
             f"Standard delivery is {cur}{standard['price']:.2f}, and free on orders of {cur}{threshold} or more after any discounts. "
             f"Express delivery is {cur}{express['price']:.2f}."),
            ("How can I track my order?",
             "Log in, open My orders and choose Track order. The page shows each step from order placed to delivered."),
            ("Can I change or cancel my order?",
             "You can cancel an order yourself from its tracking page while its status is Order placed. "
             "After that, please contact us and we will do our best to help."),
        ]),
        ("Payment", [
            ("Which payment methods can I use?",
             "You can pay by card or choose cash on delivery and pay when your order arrives."),
            ("Is my card information safe?",
             "We never store your card number or security code. Card payments on this site currently run in test mode, "
             "so no real money is taken."),
            ("How do coupon codes work?",
             "Enter your code in the cart before checking out. One code can be used per order, "
             "and some codes are only for a first order."),
        ]),
        ("Returns and refunds", [
            ("What is your returns policy?",
             "You can return unworn items in their original condition within 30 days of delivery. "
             "The full details are in our Terms and Privacy page under Returns and refunds."),
            ("How do I start a return?",
             "Contact us with your order number and the items you want to send back, and we will send you the next steps."),
            ("When will I get my refund?",
             "Refunds are issued within 7 to 10 days after we receive and check your return."),
        ]),
        ("Your account", [
            ("Do I need an account to order?",
             "You can browse and fill your cart without one. You need an account to check out, "
             "so that we can save your addresses and let you follow your orders."),
            ("I forgot my password. What do I do?",
             "Choose Forgot password on the login page and enter your email. We will send you a link to set a new one."),
            ("How do I change my delivery address?",
             "Go to My account, then Profile. You can add, edit or remove saved addresses there. "
             "Changing an address does not change orders you have already placed."),
        ]),
    ]
