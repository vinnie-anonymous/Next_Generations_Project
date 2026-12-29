"""Dummy payment gateway. No real money moves and card numbers are never stored."""
import secrets
from datetime import date

DECLINE_TEST_CARD = "4000000000000002"
APPROVE_TEST_CARD = "4242424242424242"


class PaymentError(Exception):
    pass


def luhn_ok(number):
    total = 0
    for index, char in enumerate(reversed(number)):
        digit = int(char)
        if index % 2 == 1:
            digit *= 2
            if digit > 9:
                digit -= 9
        total += digit
    return total % 10 == 0


def expiry_ok(month, year, today=None):
    today = today or date.today()
    return 1 <= month <= 12 and (2000 + year, month) >= (today.year, today.month)


def charge_card(number, amount):
    if number == DECLINE_TEST_CARD:
        raise PaymentError("Your card was declined. Please try another card.")
    return f"TEST-{secrets.token_hex(4).upper()}"
