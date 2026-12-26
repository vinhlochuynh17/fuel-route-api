import os

os.environ.setdefault("DJANGO_ALLOW_INSECURE_KEY", "true")

from config.settings import *  # noqa: F403

ALLOWED_HOSTS = ["testserver", "localhost"]
if not os.environ.get("DATABASE_URL"):
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}
