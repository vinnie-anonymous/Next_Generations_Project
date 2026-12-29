from django import forms
from django.contrib.auth import get_user_model, password_validation
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm, PasswordResetForm, SetPasswordForm
from django.core.exceptions import ValidationError
from django.db.models import Q

from .models import Address

User = get_user_model()


class BootstrapFormMixin:
    """Adds Bootstrap classes to every widget so forms match the theme."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                css = "form-check-input"
            elif isinstance(widget, (forms.Select, forms.SelectMultiple)):
                css = "form-select"
            else:
                css = "form-control"
            widget.attrs["class"] = f"{widget.attrs.get('class', '')} {css}".strip()


def email_in_use(email, exclude_pk=None):
    users = User.objects.filter(Q(email__iexact=email) | Q(username__iexact=email))
    if exclude_pk:
        users = users.exclude(pk=exclude_pk)
    return users.exists()


class SignUpForm(BootstrapFormMixin, forms.Form):
    first_name = forms.CharField(max_length=150, widget=forms.TextInput(attrs={"autocomplete": "given-name", "autofocus": True}))
    last_name = forms.CharField(max_length=150, widget=forms.TextInput(attrs={"autocomplete": "family-name"}))
    email = forms.EmailField(max_length=150, widget=forms.EmailInput(attrs={"autocomplete": "email"}))
    password1 = forms.CharField(
        label="Password", strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text=password_validation.password_validators_help_text_html(),
    )
    password2 = forms.CharField(
        label="Confirm password", strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if email_in_use(email):
            raise ValidationError("An account with this email already exists. Try logging in instead.")
        return email

    def clean(self):
        data = super().clean()
        p1, p2 = data.get("password1"), data.get("password2")
        if p1 and p2:
            if p1 != p2:
                self.add_error("password2", "The two passwords don't match.")
            else:
                candidate = User(username=data.get("email", ""), email=data.get("email", ""),
                                 first_name=data.get("first_name", ""), last_name=data.get("last_name", ""))
                try:
                    password_validation.validate_password(p1, candidate)
                except ValidationError as error:
                    self.add_error("password1", error)
        return data

    def save(self):
        d = self.cleaned_data
        return User.objects.create_user(
            username=d["email"], email=d["email"], password=d["password1"],
            first_name=d["first_name"].strip(), last_name=d["last_name"].strip(),
        )


class EmailLoginForm(BootstrapFormMixin, AuthenticationForm):
    remember_me = forms.BooleanField(required=False, label="Keep me logged in")
    error_messages = {
        **AuthenticationForm.error_messages,
        "invalid_login": "Incorrect email or password.",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].label = "Email"
        self.fields["username"].widget.attrs.update({"autocomplete": "username", "autofocus": True})
        self.fields["password"].widget.attrs["autocomplete"] = "current-password"


class ProfileForm(BootstrapFormMixin, forms.ModelForm):
    phone = forms.CharField(max_length=30, required=False, widget=forms.TextInput(attrs={"autocomplete": "tel"}))

    class Meta:
        model = User
        fields = ("first_name", "last_name", "email")

    def __init__(self, *args, profile, **kwargs):
        super().__init__(*args, **kwargs)
        self.profile = profile
        self.fields["phone"].initial = profile.phone
        self.fields["first_name"].required = True
        self.fields["email"].required = True
        self._old_email = (self.instance.email or "").lower()
        self._old_username = self.instance.username

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if len(email) > 150:
            raise ValidationError("Please use an email address under 150 characters.")
        if email_in_use(email, self.instance.pk):
            raise ValidationError("Another account already uses this email.")
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        if self._old_email and self._old_username.lower() == self._old_email:
            user.username = user.email  # customers log in with their email, so keep the two in step
        user.save()
        self.profile.phone = self.cleaned_data["phone"].strip()
        self.profile.save()
        return user


class AddressForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Address
        fields = ("label", "full_name", "phone", "line1", "line2", "city", "region", "postal_code", "country", "is_default")
        widgets = {
            "label": forms.TextInput(attrs={"placeholder": "Home, Work..."}),
            "full_name": forms.TextInput(attrs={"autocomplete": "name"}),
            "phone": forms.TextInput(attrs={"autocomplete": "tel"}),
            "line1": forms.TextInput(attrs={"autocomplete": "address-line1"}),
            "line2": forms.TextInput(attrs={"autocomplete": "address-line2"}),
            "city": forms.TextInput(attrs={"autocomplete": "address-level2"}),
            "region": forms.TextInput(attrs={"autocomplete": "address-level1"}),
            "postal_code": forms.TextInput(attrs={"autocomplete": "postal-code"}),
            "country": forms.TextInput(attrs={"autocomplete": "country-name"}),
        }


class StyledPasswordResetForm(BootstrapFormMixin, PasswordResetForm):
    pass


class StyledSetPasswordForm(BootstrapFormMixin, SetPasswordForm):
    pass


class StyledPasswordChangeForm(BootstrapFormMixin, PasswordChangeForm):
    pass
