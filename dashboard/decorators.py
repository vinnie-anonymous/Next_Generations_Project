from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied


def staff_required(view):
    """Only logged-in staff may open the admin panel.

    Visitors who aren't logged in are sent to the login page and come back afterwards.
    Logged-in customers get a 403 so the panel never reveals anything to them.
    """

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        user = request.user
        if not user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if not (user.is_staff and user.is_active):
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return wrapper
