from django import forms
from django.core.exceptions import ValidationError
from django.forms import BaseInlineFormSet, inlineformset_factory

from accounts.forms import BootstrapFormMixin
from catalog.models import Category, Product, ProductImage, ProductVariant
from orders.models import Order

MAX_IMAGE_MB = 5


class ProductForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Product
        fields = ["name", "category", "brand", "description", "price", "sale_price", "is_active", "is_featured"]
        widgets = {"description": forms.Textarea(attrs={"rows": 5})}
        labels = {"is_active": "Visible in the shop", "is_featured": "Show on the home page"}
        help_texts = {"sale_price": "Optional. Must be lower than the regular price."}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        categories = Category.objects.select_related("parent").order_by("parent__name", "sort_order", "name")
        # Products belong in a sub-category when one exists (Clothing / Men); top-level ones without children stay selectable.
        self.fields["category"].queryset = categories
        self.fields["category"].empty_label = "Choose a category"


class ProductImageForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = ProductImage
        fields = ["image", "alt", "sort_order"]
        labels = {"alt": "Description (alt text)", "sort_order": "Order"}

    def clean_image(self):
        image = self.cleaned_data.get("image")
        if image and hasattr(image, "size") and image.size > MAX_IMAGE_MB * 1024 * 1024:
            raise ValidationError(f"Images must be {MAX_IMAGE_MB} MB or smaller.")
        return image


class ProductVariantForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = ProductVariant
        fields = ["size", "color", "stock"]


class UniqueVariantFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()
        seen = set()
        for form in self.forms:
            data = getattr(form, "cleaned_data", None)
            if not data or data.get("DELETE"):
                continue
            key = (data.get("size", "").strip().lower(), data.get("color", "").strip().lower())
            if key in seen:
                raise ValidationError("Each size and colour combination can only be listed once.")
            seen.add(key)


ImageFormSet = inlineformset_factory(
    Product, ProductImage, form=ProductImageForm, extra=2, can_delete=True)
VariantFormSet = inlineformset_factory(
    Product, ProductVariant, form=ProductVariantForm, formset=UniqueVariantFormSet, extra=2, can_delete=True)


class CategoryForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Category
        fields = ["name", "parent", "description", "sort_order", "is_active"]
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}
        labels = {"parent": "Parent category", "sort_order": "Display order", "is_active": "Visible in the shop"}
        help_texts = {
            "parent": "Leave empty for a main category. Only two levels are supported.",
            "sort_order": "Lower numbers come first.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        parents = Category.objects.filter(parent__isnull=True)
        if self.instance.pk:
            parents = parents.exclude(pk=self.instance.pk)
        self.fields["parent"].queryset = parents
        self.fields["parent"].empty_label = "None (main category)"

    def clean_parent(self):
        parent = self.cleaned_data.get("parent")
        if parent and self.instance.pk and self.instance.children.exists():
            raise ValidationError("This category has sub-categories, so it can't be placed under another one.")
        return parent


def allowed_next_statuses(order):
    """Orders move forward through the delivery steps, or are cancelled. Delivered and cancelled are final."""
    if order.status in (Order.DELIVERED, Order.CANCELLED):
        return []
    later = Order.FLOW[Order.FLOW.index(order.status) + 1:]
    return later + [Order.CANCELLED]


class OrderStatusForm(BootstrapFormMixin, forms.Form):
    status = forms.ChoiceField(label="Move order to")
    note = forms.CharField(max_length=200, required=False, label="Note (optional)",
                           widget=forms.TextInput(attrs={"placeholder": "Shown in the order history"}))

    def __init__(self, *args, order, **kwargs):
        super().__init__(*args, **kwargs)
        labels = dict(Order.STATUS_CHOICES)
        self.fields["status"].choices = [(s, labels[s]) for s in allowed_next_statuses(order)]
