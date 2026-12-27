"""Read-only validation of seeded roles, using an in-process Django client."""
import os
import sys
import json
from pathlib import Path
sys.path.insert(0,os.getcwd())
os.environ.setdefault('DJANGO_SETTINGS_MODULE','settings')
import django
django.setup()
from django.test import Client
from control.models import Case
path=Path(os.environ['FC_KEYS'])
if not path.is_file():
    raise SystemExit("Нет файла учебных ключей. Проверьте том keys.")
entry=json.loads(path.read_text())['initiator']
client=Client(enforce_csrf_checks=True,HTTP_HOST='localhost')
token=client.get('/api/csrf').json()['csrf']
response=client.post('/api/login',{'username':'initiator','password':entry['password']},content_type='application/json',HTTP_X_CSRFTOKEN=token)
if response.status_code!=200:raise SystemExit('Проверка входа завершилась ошибкой')
data=client.get('/api/cases').json()
assert data['total']==20 and Case.objects.count()==21
assert client.get('/api/cases/'+data['items'][0]['id']).status_code==200
assert client.get('/api/export/csv').status_code==403
client.logout()
print('Проверены вход инициатора, 20 доступных заявок из 21, карточка и ограничение экспорта.')
