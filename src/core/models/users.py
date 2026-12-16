from django.db import models
import src.core.models.contants as cons
from django.contrib.auth.models import AbstractUser


# Uzbek role names for display; the CHOICES labels stay as they are (changing them would need a migration)
ROLE_NAMES = {cons.CONSTANTS.ROLE.admin: "admin", cons.CONSTANTS.ROLE.seller: "sotuvchi"}


class CustomUser(AbstractUser):
    class Theme(models.TextChoices):
        LIGHT = "light", "Light"
        DARK = "dark", "Dark"
        SYSTEM = "system", "System"

    theme = models.CharField(max_length=20, choices=Theme.choices, default=Theme.SYSTEM)
    role = models.CharField(max_length=50, choices=cons.CONSTANTS.ROLE.CHOICES, null=True, blank=True)
    password_2 = models.CharField(max_length=150, null=True, blank=True)

    def __str__(self):
        # "Ali Valiyev (Admin)" or "ali"; no "ali - None" in the "Sotuvchi" / "Kim" columns and PDFs
        name = self.get_full_name() or self.username
        role = ROLE_NAMES.get(self.role, self.role)
        return f"{name} ({role})" if role else name

    class Meta:
        db_table = 'users'
        verbose_name = 'User'
        verbose_name_plural = 'Users'
