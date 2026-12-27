import os,secrets,hashlib,base64,json,time
from datetime import timedelta
import pyotp
from cryptography.fernet import Fernet
from django.conf import settings
from django.utils import timezone
from django.db import transaction
from django.http import JsonResponse
from django.contrib.auth import logout
from .models import Member,Attempt,Audit
from .service import require

def denied(request,reason=''):
    return JsonResponse({'error':'Сеанс истёк. Обновите страницу и войдите снова.'},status=403)

class Headers:
    def __init__(self,get_response): self.get_response=get_response
    def __call__(self,r):
        uid=secrets.token_hex(8)
        response=self.get_response(r)
        response['Content-Security-Policy']="default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        response['Permissions-Policy']='camera=(), microphone=(), geolocation=()'
        response['X-Request-ID']=uid
        if response.status_code>=400:
            print(json.dumps(dict(id=uid,status=response.status_code,method=r.method)),flush=True)
        return response

def sha(v):return hashlib.sha256(v.encode()).hexdigest()
def cipher():return Fernet(base64.urlsafe_b64encode(hashlib.sha256((settings.SECRET_KEY+'-otp').encode()).digest()))
def seal(v):return cipher().encrypt(v.encode()).decode()
def unseal(v):return cipher().decrypt(v.encode()).decode()

def who(r):
    from .service import member
    if r.user.is_authenticated and 'role' in r.session and not Member.objects.filter(user=r.user,role=r.session['role'],org=r.session.get('org'),active=True).exists():
        logout(r)
        require(False,'Изменены права. Войдите снова',401)
    m=member(r.user)
    if r.session.get('epoch',0)!=m.epoch or r.session.get('role',m.role)!=m.role or r.session.get('org',m.org)!=m.org:
        logout(r)
        require(False,'Права изменились. Войдите снова',401)
    return m

def bind(r,m):
    r.session.update(dict(epoch=m.epoch,role=m.role,org=m.org))
    Audit.objects.create(actor=m.user.username,action='Вход')

@transaction.atomic
def rate(key,limit=8):
    now=timezone.now()
    a,_=Attempt.objects.select_for_update().get_or_create(key=sha(key),defaults={'start':now})
    if now-a.start>timedelta(minutes=10): a.count,a.start=0,now
    require(a.count<limit,'Слишком много попыток. Повторите через 10 минут',429)
    a.count+=1
    a.save()
    return a
@transaction.atomic
def factor(m,p):
    m=Member.objects.select_for_update().get(pk=m.pk)
    if not m.otp:
        require(settings.ENV in ('dev','test') or m.role in ('initiator','observer','pm'),'Требуется подключение второго фактора',403)
        return
    code=p.get('code','')
    otp=pyotp.TOTP(unseal(m.otp))
    tick=int(time.time())//30
    require(code and otp.verify(str(code)) and m.last_otp<tick,'Введите новый код приложения',401)
    m.last_otp=tick
    m.save(update_fields=['last_otp'])

from django.core.files.uploadhandler import FileUploadHandler,StopUpload
class LimitedUpload(FileUploadHandler):
    def receive_data_chunk(self,raw_data,start):
        if start+len(raw_data)>10485760:raise StopUpload()
        return raw_data
    def file_complete(self,file_size):return None
