from django import forms

from accounts.forms import BootstrapFormMixin


class HoneypotMixin(forms.Form):
    """A field real visitors never see. Bots tend to fill it in, and we then quietly drop the submission."""

    website = forms.CharField(required=False, label="Leave this field empty", widget=forms.TextInput(
        attrs={"tabindex": "-1", "autocomplete": "off"}))


class ContactForm(BootstrapFormMixin, HoneypotMixin):
    name = forms.CharField(max_length=120, widget=forms.TextInput(attrs={"autocomplete": "name"}))
    email = forms.EmailField(widget=forms.EmailInput(attrs={"autocomplete": "email"}))
    subject = forms.CharField(max_length=150)
    message = forms.CharField(max_length=2000, widget=forms.Textarea(attrs={"rows": 6}))

    def clean_subject(self):
        return " ".join(self.cleaned_data["subject"].split())  # no line breaks, so it is safe in an email header


class NewsletterForm(HoneypotMixin):
    email = forms.EmailField(max_length=254)
