from datetime import datetime,time,timedelta
from zoneinfo import ZoneInfo
from django.utils import timezone
from django.db.models import Q
from .models import Assignment,Delegation,Task,Notice,Policy,Outgoing,Organization,ALL,Case,Event,Appeal

def name(m):
    return m.user.get_full_name() or m.user.username

def active(m):
    return m and m.active and m.user.is_active and m.role in ALL and (Organization.objects.filter(pk=m.org,kind=ALL[m.role],active=True).exists() or (m.org==ALL[m.role] and not Organization.objects.filter(pk=m.org).exists()))

def delegates(m):
    d=timezone.localdate()
    return Delegation.objects.filter(deputy=m,start__lte=d,end__gte=d,principal__active=True,principal__user__is_active=True,principal__role=m.role,principal__org=m.org,project__team=m)

def scope(m):
    base=Case.objects.filter(Q(project=None)|Q(project__active=True,project__org__in=Organization.objects.filter(active=True)))
    if m.role in ('operator','admin'): return base.none()
    if m.role=='treasury': return base.filter(project__org=m.org)
    allowed=Q(assignments__member=m,assignments__role=m.role)
    for project,principal in delegates(m).values_list('project','principal'):
        allowed |= Q(project_id=project,assignments__member_id=principal,assignments__role=m.role)
    q=base.filter(pk__in=Assignment.objects.filter(role=m.role).values('case')).filter(allowed)
    if m.role=='bank': q=q.exclude(publication={}).exclude(stage='hold')
    if m.role=='director': q=q.filter(appealed=True)
    if m.role!='initiator': q=q.exclude(stage__in=['draft','routing'])
    return q

def deadline():
    p=Policy.objects.filter(pk=1).first() or Policy()
    d=timezone.localdate(timezone=ZoneInfo(p.zone))
    left=p.days
    while left>0:
        d+=timedelta(days=1)
        if d.weekday() not in (p.weekend or [5,6]) and str(d) not in p.holidays: left-=1
    return datetime.combine(d,time(18),tzinfo=ZoneInfo(p.zone))

reasons={'review':('expert','Подготовить заключение'),'bank':('bank','Принять решение'),'director':('director','Дать резолюцию'),'reconsider':('bank','Рассмотреть повторно'),'hold':('treasury','Сверить изменения'),'routing':('treasury','Назначить участников')}
labels=dict(edit='Уточнён черновик',register='Заявка зарегистрирована',ask='Новый вопрос',answer='Получен ответ',conclude='Заключение опубликовано',decide='Решение Сбера',resolve='Получена резолюция',appeal='Новое обращение',comment='Комментарий',file='Добавлен документ',publish='Материал опубликован',resume='Вернуться к рассмотрению',reconcile='Данные сверены',imported='Получено обновление',assign='Изменено назначение',reuse='Заключение подтверждено',save='Сохранён черновик',draft='Черновик заявки',submit='Передано на проверку',payment='Обновлена оплата',scan='Завершена проверка файла')
def sync(c):
    wanted={}
    pending=list(c.questions.filter(answered=None).select_related('target')) if c.stage not in ('hold','routing') else []
    if pending:
        for q in pending: wanted[(q.target_id,q.id)]=('Ответить на вопрос',q.due)
    elif c.stage in reasons:
        role,reason=reasons[c.stage]
        person=c.assignments.filter(role=role,member__active=True,member__user__is_active=True,member__role=role).first()
        if person: wanted[(person.member_id,None)]=(reason,None)
    for t in c.tasks.filter(closed=None):
        k=t.owner_id,t.question_id
        if k in wanted and wanted[k][0]==t.reason: del wanted[k]
        else:
            t.closed=timezone.now()
            t.save()
    notified=set()
    for (owner,qid),(reason,due) in wanted.items():
        Task.objects.create(case=c,owner_id=owner,reason=reason,question_id=qid,due=due or deadline())
        Notice.objects.create(owner_id=owner,case=c,reason=reason)
        notified.add(owner)
    return notified

def log(c,m,action,text,details,private=False):
    principal=c.assignments.filter(role=m.role).select_related('member__user').first()
    if principal and principal.member!=m: details['represented']=name(principal.member)
    e=Event.objects.create(case=c,actor=m,author='Планировщик' if details.get('automatic') else name(m),org=m.org,role=m.role,revision=c.revision,action=action,text=text,details=details,private=private)
    if action=='appeal': Appeal.objects.create(case=c,event=e)
    Outgoing.objects.create(event=e)
    notified=sync(c)
    if not private:
        for a in c.assignments.exclude(member_id__in=notified|{m.id}).exclude(role__in=['observer']).select_related('member'):
            if a.role=='bank' and not c.publication or a.role=='director' and not c.appealed: continue
            Notice.objects.create(owner=a.member,case=c,reason=labels.get(action,'Заявка обновлена'))
    return e
