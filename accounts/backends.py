from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend


class EmailOrUsernameBackend(ModelBackend):
    """Customers log in with their email. Staff accounts made with createsuperuser can still use their username."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        User = get_user_model()
        username = username or kwargs.get(User.USERNAME_FIELD)
        if not username or password is None:
            return None

        by_email = list(User.objects.filter(email__iexact=username)[:2])
        if len(by_email) == 1:
            user = by_email[0]
        else:
            user = User.objects.filter(username__iexact=username).first()

        if user is None:
            User().set_password(password)  # keeps timing similar whether or not the account exists
            return None
        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None
