import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django_application = get_asgi_application()

from apps.route.core.runtime import Lifespan  # noqa: E402

application = Lifespan(django_application)
