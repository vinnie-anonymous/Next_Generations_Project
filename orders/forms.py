import re
from datetime import date

from django import forms

from accounts.forms import BootstrapFormMixin

from .models import Order
from .payments import expiry_ok, luhn_ok
from .shipping import SHIPPING_METHODS

ADDRESS_FIELDS = ("full_name", "phone", "line1", "line2", "city", "region", "postal_code", "country")
REQUIRED_NEW_ADDRESS = ("full_name", "phone", "line1", "city", "country")


class CheckoutForm(BootstrapFormMixin, forms.Form):
    NEW = "new"

    address = forms.CharField(required=False)
    full_name = forms.CharField(label="Full name", max_length=120, required=False, widget=forms.TextInput(attrs={"autocomplete": "name"}))
    phone = forms.CharField(label="Phone", max_length=30, required=False, widget=forms.TextInput(attrs={"autocomplete": "tel"}))
    line1 = forms.CharField(label="Address line 1", max_length=200, required=False, widget=forms.TextInput(attrs={"autocomplete": "address-line1"}))
    line2 = forms.CharField(label="Address line 2", max_length=200, required=False, widget=forms.TextInput(attrs={"autocomplete": "address-line2"}))
    city = forms.CharField(label="City / town", max_length=100, required=False, widget=forms.TextInput(attrs={"autocomplete": "address-level2"}))
    region = forms.CharField(label="State / county", max_length=100, required=False, widget=forms.TextInput(attrs={"autocomplete": "address-level1"}))
    postal_code = forms.CharField(label="Postal code", max_length=20, required=False, widget=forms.TextInput(attrs={"autocomplete": "postal-code"}))
    country = forms.CharField(label="Country", max_length=100, required=False, widget=forms.TextInput(attrs={"autocomplete": "country-name"}))
    save_address = forms.BooleanField(label="Save this address to my account", required=False, initial=True)

    shipping = forms.ChoiceField(choices=[(key, m["label"]) for key, m in SHIPPING_METHODS.items()], initial="standard")
    payment = forms.ChoiceField(choices=Order.PAYMENT_CHOICES, initial=Order.COD)

    card_number = forms.CharField(label="Card number", max_length=23, required=False, widget=forms.TextInput(
        attrs={"autocomplete": "cc-number", "inputmode": "numeric", "placeholder": "4242 4242 4242 4242"}))
    card_expiry = forms.CharField(label="Expiry (MM/YY)", max_length=7, required=False, widget=forms.TextInput(
        attrs={"autocomplete": "cc-exp", "placeholder": "MM/YY"}))
    card_cvc = forms.CharField(label="CVC", max_length=4, required=False, widget=forms.PasswordInput(
        render_value=False, attrs={"autocomplete": "cc-csc", "inputmode": "numeric"}))

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.saved = list(user.addresses.all())
        self.chosen = None
        default = next((a for a in self.saved if a.is_default), self.saved[0] if self.saved else None)
        self.fields["address"].initial = str(default.pk) if default else self.NEW
        self.fields["full_name"].initial = user.get_full_name()

    def clean(self):
        data = super().clean()

        choice = (data.get("address") or "").strip()
        if self.saved and choice != self.NEW:
            self.chosen = next((a for a in self.saved if str(a.pk) == choice), None)
            if self.chosen is None:
                self.add_error("address", "Please choose a delivery address.")
        else:
            for name in REQUIRED_NEW_ADDRESS:
                if not (data.get(name) or "").strip():
                    self.add_error(name, "This field is required.")

        if data.get("payment") == Order.CARD:
            number = re.sub(r"[\s-]", "", data.get("card_number") or "")
            if not (number.isdigit() and 13 <= len(number) <= 19 and luhn_ok(number)):
                self.add_error("card_number", "Enter a valid card number.")
            else:
                data["card_number"] = number
            match = re.fullmatch(r"(\d{1,2})\s*/\s*(\d{2})", (data.get("card_expiry") or "").strip())
            if not match or not expiry_ok(int(match.group(1)), int(match.group(2)), date.today()):
                self.add_error("card_expiry", "Enter a valid expiry date that is not in the past.")
            if not re.fullmatch(r"\d{3,4}", (data.get("card_cvc") or "").strip()):
                self.add_error("card_cvc", "Enter the 3 or 4 digit security code.")
        return data

    def address_data(self):
        if self.chosen:
            return {name: getattr(self.chosen, name) for name in ADDRESS_FIELDS}
        return {name: (self.cleaned_data.get(name) or "").strip() for name in ADDRESS_FIELDS}
