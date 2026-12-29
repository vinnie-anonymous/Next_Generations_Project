from django import forms

from .models import Review


class ReviewForm(forms.ModelForm):
    class Meta:
        model = Review
        fields = ("rating", "title", "body")
        labels = {"rating": "Rating", "title": "Review title", "body": "Your review"}
        widgets = {
            "rating": forms.Select(attrs={"class": "form-select"}),
            "title": forms.TextInput(attrs={"class": "form-control", "maxlength": 120}),
            "body": forms.Textarea(attrs={"class": "form-control", "rows": 4, "maxlength": 2000}),
        }
