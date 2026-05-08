from django.contrib.auth.models import AbstractUser

from apps.core.models import BaseModel


class User(BaseModel, AbstractUser):
    class Meta(AbstractUser.Meta):
        verbose_name = "user"
        verbose_name_plural = "users"
