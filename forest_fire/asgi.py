"""ASGI config for forest_fire project."""
import os
from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "forest_fire.settings")
application = get_asgi_application()
