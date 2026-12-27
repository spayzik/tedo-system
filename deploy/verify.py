"""Generate a stable, content-free inventory and validate all stored versions."""
import django,hashlib,os,sys,json
sys.path.insert(0,os.getcwd())
os.environ.setdefault('DJANGO_SETTINGS_MODULE','settings')
django.setup()
from django.apps import apps
from control.models import Material
result={m.__name__:m.objects.count() for m in apps.get_app_config('control').get_models()}
sha=hashlib.sha256()
for v in Material.objects.order_by('pk'):
    with v.blob.open('rb') as f:
        digest=hashlib.file_digest(f,'sha256').hexdigest()
    if digest!=v.digest:raise SystemExit('Повреждена версия № '+str(v.id))
    sha.update(f'{v.pk}:{v.version}:{digest}'.encode())
print(json.dumps(dict(counts=result,contents=sha.hexdigest()),sort_keys=True))
