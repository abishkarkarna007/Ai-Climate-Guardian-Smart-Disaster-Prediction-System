"""Role-based authorisation."""
from functools import wraps

from flask_login import current_user, login_required

from app.utils.responses import error


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if not current_user.is_admin:
            return error("Administrator access required.", 403)
        return view(*args, **kwargs)

    return wrapped
