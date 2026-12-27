from datetime import timedelta
import json,time,os,secrets
from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction,close_old_connections
from django.db.models import Q
from django.utils import timezone
from .models import Task,Notice,Member,Case,Event,Material,Profile
from .workflow import active,scope,log
from .documents import process

@transaction.atomic
def resume(pk):
    c=Case.objects.select_for_update(skip_locked=True).filter(id=pk,stage='deferred',due_back__lte=timezone.localdate()).first()
    if not c:return
    a=c.assignments.filter(role='bank').first()
    if not a or not active(a.member):return
    c.stage='reconsider' if c.appealed else 'bank'
    c.due_back=None
    c.revision+=1
    c.save()
    log(c,a.member,'resume','Автоматический возврат в срок',{'automatic':True})
@transaction.atomic
def reminder(pk):
    t=Task.objects.select_for_update(skip_locked=True).filter(pk=pk,closed=None).first()
    if not t:return
    level=2 if t.due<timezone.now() else 1
    if t.reminder>=level:return
    t.reminder=level
    t.save()
    Notice.objects.create(owner=t.owner,case=t.case,reason=('Просрочено: ' if level==2 else 'Срок сегодня: ')+t.reason)
@transaction.atomic
def digest(pk):
    m=Member.objects.select_for_update(skip_locked=True).filter(pk=pk).first()
    if not active(m):return
    period=m.preferences.get('digest','daily')
    now=timezone.now()
    start=m.last_digest or now-timedelta(days=1)
    if period=='off' or m.last_digest and now-start<timedelta(days=7 if period=='weekly' else 1):return
    for c in scope(m).filter(pk__in=Event.objects.filter(created__gt=start,private=False).values('case')).order_by('pk'):
        Notice.objects.create(owner=m,case=c,reason='Сводка изменений',digest=True)
    m.last_digest=now
    m.save(update_fields=['last_digest'])
@transaction.atomic
def deliver():
    now=timezone.now()
    batch=Notice.objects.select_for_update(skip_locked=True).filter(sent=False,attempts__lt=5).filter(Q(retry=None)|Q(retry__lte=now)).order_by('id')
    n=batch.first()
    if not n:return False
    m=n.owner
    entries=list(batch.filter(owner=m,digest=True)[:50]) if n.digest else [n]
    lines=[]
    if active(m) and (not n.digest or m.preferences.get('digest')!='off'):
        allowed=set(scope(m).filter(id__in=[e.case_id for e in entries]).values_list('id',flat=True))
        for e in entries:
            if e.case_id not in allowed:continue
            if e.reason in ('Подготовить заключение','Принять решение','Дать резолюцию','Рассмотреть повторно','Ответить на вопрос') and not Task.objects.filter(case=e.case,owner=m,closed=None,reason=e.reason).exists():continue
            lines.append(f'{e.case.number} · {e.reason}\n{settings.PUBLIC}/#case/{e.case_id}')
    items=Notice.objects.filter(id__in=[x.id for x in entries])
    try:
        if lines and m.user.email:send_mail('Финконтроль · '+n.reason,'\n\n'.join(lines),None,[m.user.email])
    except Exception:
        items.update(attempts=n.attempts+1,retry=now+timedelta(seconds=30*2**n.attempts))
    else:items.update(sent=True)
    return True
def tick():
    now=timezone.now()
    for qs,fn in [(Case.objects.filter(stage='deferred',due_back__lte=timezone.localdate()),resume),(Task.objects.filter(closed=None,due__lte=now+timedelta(hours=12),reminder__lt=2),reminder),(Member.objects.filter(active=True).filter(Q(last_digest=None)|Q(last_digest__lt=now-timedelta(days=1))),digest),(Material.objects.filter(status='quarantine'),process)]:
        for pk in qs.values_list('pk',flat=True)[:500]:
            try:fn(pk)
            except Exception:print(json.dumps({'job':fn.__name__,'status':'retry','id':secrets.token_hex(8)}),flush=True)
    for i in range(75):
        if not deliver():break
    from .exchange import cycle
    cycle()
