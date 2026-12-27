import json
from functools import wraps
from django.contrib.auth import authenticate,login,logout
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.urls import path
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from django.conf import settings
from django.http import FileResponse,HttpResponseBase
from django.core.exceptions import ValidationError,ObjectDoesNotExist,RequestDataTooBig
from django.db import IntegrityError
from django.db import transaction,connection
from django.core.serializers.json import DjangoJSONEncoder
from .security import who,bind,rate,factor,sha
from .models import Receipt,Member,Notice,Task
from . import registry
from .workflow import name
from .service import Error,command,member,require,visible

def endpoint(*methods):
    def deco(fn):
        @never_cache
        @require_http_methods(methods)
        @wraps(fn)
        def view(request,**kw):
            try:
                payload={}
                if request.method=="POST":
                    require(request.content_type=="application/json","Ожидается JSON",415)
                    try: payload=json.loads(request.body)
                    except (ValueError,RecursionError):raise Error("Ошибка JSON",400)
                    require(type(payload) is dict,"Ожидается объект",400)
                result=fn(request,payload,**kw)
                if isinstance(result,HttpResponseBase):return result
                return JsonResponse(
                    result,
                    json_dumps_params={"ensure_ascii":False})
            except (ObjectDoesNotExist,ValidationError,RequestDataTooBig,TypeError, ValueError,AttributeError,OverflowError,KeyError):
                return JsonResponse({'error':'Проверьте значения полей'},status=422)
            except IntegrityError:
                return JsonResponse({'error':'Проверьте значения полей'},status=422)
            except Error as e:
                return JsonResponse({"error":str(e)},status=e.status)
        return view
    return deco

@endpoint('GET')
def csrf(r,p):return {"csrf":get_token(r),"oidc":bool(oidc.config())}
@endpoint('POST')
def signin(r,p):
    u,pw=p.get('username'),p.get('password')
    require(isinstance(u,str) and isinstance(pw,str) and 0<len(u)<=150 and 0<len(pw)<=512,'Проверьте данные для входа',401)
    a=rate("login:"+u.casefold())
    user = authenticate(r,username=u,password=pw)
    require(user is not None,'Проверьте данные для входа',401)
    m=member(user)
    factor(m,p)
    a.delete()
    login(r,user)
    bind(r,m)
    return dict(role=m.role,org=m.org,csrf=get_token(r))
@endpoint('POST')
def signout(r,p):
    if p.get("all"):
        m=who(r);m.epoch+=1;m.save(update_fields=["epoch"])
    logout(r)
    return {'ok':True}
@endpoint("GET")
def me(r,p):
    m=who(r)
    notices=Notice.objects.filter(owner=m,case__in=visible(m),digest=False).select_related('case').order_by('-created')
    projects=[dict(id=x.pk,name=x.name,owners=[dict(id=u.pk,name=name(u)) for u in x.team.filter(active=True,role='initiator',user__is_active=True)] if m.role=='treasury' else []) for x in m.projects.filter(active=True)]
    return dict(id=m.pk,name=name(m),org=m.org,role=m.role,export=m.export and m.role=='treasury',override=m.override,preferences=m.preferences,projects=projects,csrf=get_token(r),unread=notices.filter(seen=False).count(),notices=[dict(id=n.case_id,number=n.case.number,reason=n.reason,created=n.created) for n in notices[:40]],tasks=Task.objects.filter(registry.mine(m),closed=None,case__in=visible(m)).count())

@endpoint('POST')
def prefs(r,p):
    m=who(r)
    if p.get('read'):Notice.objects.filter(owner=m).update(seen=True)
    for k in ('compact','columns','filter','digest','collapse'):
        if k in p:
            require(len(json.dumps(p[k]))<4000)
            m.preferences[k]=p[k]
    m.save(update_fields=['preferences'])
    return {'ok':True}

@endpoint('GET')
def cases(r,p):return registry.listing(who(r),r.GET)
@endpoint('GET')
def detail(r,p,pk):return registry.detail(who(r),pk)

@endpoint('POST')
@transaction.atomic
def act(r,p,pk=None):
    m=who(r)
    key=r.headers.get('Idempotency-Key')
    if pk:require(visible(m).filter(id=pk).exists(),'Заявка не найдена',404)
    if key:
        require(len(key)<=80)
        Member.objects.select_for_update().get(pk=m.pk)
        check=sha(str(pk)+json.dumps(p,sort_keys=True))
        old=Receipt.objects.filter(owner=m,key=key).first()
        if old:
            require(old.fingerprint==check and visible(m).filter(pk=old.result['id']).exists(),'Изменились параметры запроса',409)
            return old.result
    if pk and p.get('action')=='decide' and settings.ENV in ('pilot','production'):
        target=visible(m).get(pk=pk)
        require(str(target.kopecks)==str(p.get('confirmed_amount')),'Подтвердите сумму и редакцию',409)
    c=command(r.user,pk,p) if pk else registry.create(m,p)
    result=registry.summary(c)
    if key:Receipt.objects.create(owner=m,key=key,fingerprint=check,result=json.loads(json.dumps(result,cls=DjangoJSONEncoder)))
    return result

def home(r):
    return FileResponse(open(settings.WHITENOISE_ROOT/'index.html','rb'),content_type='text/html; charset=utf-8')

def health(r):
    if r.path.endswith('ready'):
        with connection.cursor() as cur:cur.execute('SELECT count(*) FROM control_policy')
    return JsonResponse({'ok':True})
urlpatterns=[path('',home),path('live',health),path('ready',health)]+[path("api/"+route,fn) for route,fn in [
        ("csrf", csrf),("login",signin),("logout",signout),("me",me),("preferences",prefs),
        ("cases",cases),("register",act),("cases/<uuid:pk>",detail),("cases/<uuid:pk>/commands",act)]]

from . import reports,operations,documents
@endpoint('GET')
def report(r,p):
    output=reports.analytics(who(r),r.GET)
    for row in output['items']:row.pop('ids')
    return output
@endpoint('GET')
def export(r,p,fmt):return reports.export(who(r),r.GET,fmt)

@never_cache
@require_http_methods(['POST'])
def upload(r,pk):
    try:return JsonResponse(documents.upload(r,pk))
    except Error as e:return JsonResponse({'error':str(e)},status=e.status)
@endpoint('GET')
def file(r,p,pk):return documents.download(r,pk)

urlpatterns.extend([path('api/'+route,endpoint('POST')(getattr(operations,route))) for route in ['admin','recover','activate','operator','reconcile']])
urlpatterns.extend([path('api/'+route,fn) for route,fn in [('reports',report),('export/<str:fmt>',export),('cases/<uuid:pk>/upload',upload),('files/<int:pk>',file)]])

from . import oidc
urlpatterns.extend([path('api/oidc',oidc.start),path('api/oidc/callback',oidc.callback)])
