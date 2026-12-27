from datetime import date
from decimal import Decimal
from django.db import transaction
from django.db.models import Q,Sum,Count,Exists,OuterRef,Prefetch,F
from django.utils import timezone
from django.contrib.auth.models import User
from .models import Case,Assignment,Task,Event,Question,Sequence,Project,Member
from .workflow import active,name,delegates,log
from .service import require,clean,visible,Error
from bridge import money

def seats(project,owner):
    require(project and project.active and project.team.filter(id=owner.pk).exists() and owner.role=='initiator' and owner.org==project.org and active(owner))
    result={'initiator':owner}
    for r,pk in project.routes.items():
        a=project.team.filter(pk=pk,role=r).select_related('user').first()
        if a and active(a) and r in ('pm','expert','bank','director','treasury','observer') and (r in ('expert','bank') or a.org==project.org): result[r]=a
    return result

@transaction.atomic
def create(m,p):
    require(m.role in ('initiator','treasury'))
    project=m.projects.filter(pk=p.get('project'),org=m.org,active=True).first()
    require(project,'Проект недоступен')
    owner=m if m.role=='initiator' else project.team.filter(pk=p.get('owner'),role='initiator').first()
    require(owner,'Выберите инициатора',422)
    route=seats(project,owner)
    try:
        amt=money(p.get('amount'))
        plan=date.fromisoformat(p.get('planned_on'))
        registry=date.fromisoformat(p.get('registry_on') or str(timezone.localdate()))
    except (ValueError,TypeError):raise Error('Проверьте сумму и даты')
    params={k:clean(p[k],250) for k in ('contract','invoice','department','order','customer','category','payer') if p.get(k)}
    lines=[]
    for l in p.get('lines',[])[:100]:
        require(isinstance(l,dict))
        line={}
        for k in ('volume','need','reserve'):
            if l.get(k) not in (None,''):
                import re
                require(isinstance(l[k],str) and re.fullmatch(r'\d{1,14}(?:\.\d{1,6})?',l[k]),'Проверьте количество',422)
                line[k]=l[k]
        for k in ('unit','item','order'):
            if l.get(k):line[k]=clean(l[k],100)
        if line: lines.append(line)
    params['lines']=lines
    stage='review' if all(k in route for k in ('pm','bank','expert','director')) else 'routing'
    if m.role=='initiator' and p.get('draft') is True:stage='draft'
    seq,_=Sequence.objects.select_for_update().get_or_create(name='manual')
    seq.value+=1
    seq.save()
    c=Case.objects.create(number=f'ЗР-{seq.value:06}',project=project,party=clean(p.get('party'),255),kopecks=amt,planned_on=plan,registry_on=registry,purpose=clean(p.get('purpose')),params=params,priority='Высокий' if p.get('urgent') else 'Обычный',stage=stage)
    Assignment.objects.bulk_create([Assignment(member=a,case=c,role=r) for r,a in route.items()])
    log(c,m,'draft' if stage=='draft' else 'register','Черновик сохранён' if stage=='draft' else 'Заявка зарегистрирована',{})
    return c

def metrics(line):
    row=line.copy()
    if 'volume' in line and 'need' in line:
        x,y=Decimal(line['volume']),Decimal(line['need'])
        row.update(extra=str(max(x-y,0)),percent=str(round(100*max(x-y,0)/x,2)) if x else None)
    return row

def mine(m):
    q=Q(owner=m)
    for project,principal in delegates(m).values_list('project','principal'):
        q |= Q(owner_id=principal,case__project_id=project)
    return q

def query(m,p):
    qs=visible(m)
    if p.get('date'):qs=qs.filter(registry_on=date.fromisoformat(p['date']))
    for k,op in [('from','gte'),('until','lte')]:
        if p.get(k):qs=qs.filter(**{'registry_on__'+op:date.fromisoformat(p[k])})
    if p.get('project'):qs=qs.filter(project_id=int(p['project']))
    if p.get('metric'):
        from .reports import analytics
        selection=analytics(m,{k:p[k] for k in ('from','until') if p.get(k)})
        ids=next((x['ids'] for x in selection['items'] if x['key']==p['metric']),[])
        qs=qs.filter(pk__in=ids)
    qs=qs.annotate(has_pending=Exists(Question.objects.filter(case=OuterRef('pk'),answered=None)))
    groups={'review':Q(stage__in=['review','bank','director','reconsider']),'approved':Q(stage='approved'),'negative':Q(stage__in=['refused','repeat_refusal','deferred']),'waiting':Q(has_pending=True),'unknown':Q(decision='unknown'),'risk':Q(risk__in=['risk','partial','remains']),'late':Q(pk__in=Task.objects.filter(closed=None,due__lt=timezone.now()).values('case'))}
    base=qs
    if p.get('group') in groups:qs=qs.filter(groups[p['group']])
    if p.get('stage'):qs=qs.filter(stage=p['stage'])
    if p.get('q'):
        s=p['q'][:150].strip()
        match=Assignment.objects.filter(role='initiator').filter(Q(member__user__first_name__icontains=s)|Q(member__user__last_name__icontains=s))
        qs=qs.filter(Q(number__icontains=s)|Q(party__icontains=s)|Q(pk__in=match.values('case')))
    sort=p.get('sort','-created')
    if sort.lstrip('-') not in ('party','planned_on','kopecks','created','number','registry_on'):sort='-created'
    return qs.order_by(sort,'id'),base,groups

def summary(c):
    return {**{k:getattr(c,k) for k in 'id number party planned_on registry_on stage revision risk decision payment appealed created priority tedo bank due_back paid_on'.split()},'kopecks':c.kopecks if c.kopecks<2**53 else str(c.kopecks)}

def task(t):
    return dict(id=t.id,owner=name(t.owner),role=t.owner.role,due=t.due,assigned=t.assigned,reason=t.reason,late=t.due<timezone.now())
def expand(qs):
    return qs.select_related('project').prefetch_related(Prefetch('assignments',Assignment.objects.select_related('member__user'),to_attr='team'),Prefetch('tasks',Task.objects.filter(closed=None).select_related('owner__user').order_by('due'),to_attr='todo'))
def row(c):
    return {**summary(c),'project':c.project.name if c.project else '—','people':{a.role:name(a.member) for a in c.team},'tasks':[task(t) for t in c.todo]}
def listing(m,p):
    if p.get('view')=='tasks':
        ts=Task.objects.filter(mine(m),case__in=visible(m),closed=None).select_related('owner__user','case').order_by('due')
        return dict(items=[{**summary(t.case),'task':task(t)} for t in ts[:500]],total=ts.count())
    if p.get('view')=='log':
        es=events(m,Event.objects.filter(case__in=visible(m))).select_related('case').order_by('-created')
        return dict(items=[{**summary(e.case),'event':event(e)} for e in es[:300]])
    qs,base,groups=query(m,p)
    stats={}
    for k in ['all','waiting','unknown','approved']:
        extra={'filter':groups[k]} if k in groups else {}
        stats[k]=Count('pk',**extra)
        stats[k+'Sum']=Sum('kopecks',**extra,default=0)
    totals=base.aggregate(**stats)
    offset=max(0,int(p.get('page',1))-1)*25
    return dict(items=[row(c) for c in expand(qs[offset:offset+25])],stats={k:str(v) for k,v in totals.items()},total=qs.count(),sum=str(qs.aggregate(x=Sum('kopecks',default=0))['x']))
def events(m,qs):
    return qs if m.role=='expert' else qs.filter(Q(private=False)|Q(actor=m))
def event(e):
    return dict(action=e.action,author=e.author,org=e.org,actor_id=e.actor_id,role=e.role,text=e.text,created=e.created,details=e.details,revision=e.revision,private=e.private)
def materials(c,m):
    q=c.files.all()
    if m.role!='expert':q=q.filter(Q(public=True)|Q(owner=m))
    return q
def detail(m,pk):
    c=expand(visible(m)).filter(pk=pk).first()
    require(c,'Заявка не найдена',404)
    owner=next((a.member_id for a in c.team if a.role==m.role),m.id)
    return {**row(c),'purpose':c.purpose,'params':{**c.params,'lines':[metrics(l) for l in c.params.get('lines',[])]},'source':c.source,'formal':c.formal,'publication':c.publication,'hold':c.hold,'draft':c.draft if m.role=='expert' else {},'events':[event(e) for e in events(m,c.events.all())],'files':[{**f,'owner':f.get('owner__user__first_name')} for f in materials(c,m).order_by('-created').values('id','name','version','public','status','created','size','owner_id','owner__user__first_name')],'questions':[dict(id=q.pk,sender_id=q.sender_id,target_id=q.target_id,body=q.body,answer=q.answer,sender=name(q.sender),target=name(q.target),respondent=name(q.respondent) if q.respondent else '',answered=q.answered,opened=q.opened,due=q.due,direction=q.direction,file=q.file_id,canAnswer=not q.answered and (owner==q.target_id or m.role=='pm' and q.target.role=='initiator')) for q in c.questions.select_related('sender__user','target__user','respondent__user').order_by('id')]}
