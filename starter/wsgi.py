import os
from pathlib import Path
import json
from django.core.wsgi import get_wsgi_application
path=Path(os.environ.get("FC_CONFIG","../../run/cloud.json"))
if path.is_file():
    os.environ.update(json.loads(path.read_text()))
os.environ.setdefault("DJANGO_SETTINGS_MODULE","settings")
application=get_wsgi_application()
