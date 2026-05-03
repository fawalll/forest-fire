"""WSGI config for forest_fire project."""
import os
from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "forest_fire.settings")
application = get_wsgi_application()
