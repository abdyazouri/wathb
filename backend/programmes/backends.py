from accounts.models import Role
from observers.backends import ObserverEmailBackend


class InstitutionEmailBackend(ObserverEmailBackend):
    """Institution members sign in to /org/ with email and password, exactly like observers."""

    role = Role.INSTITUTION
