from django.db import transaction
from django.conf import settings
from django.utils import timezone
from datetime import date, timedelta
from .workflow import active, scope, log, deadline, name
from .models import ROLES,Assignment,Case,Event,Member,Question
CHECKS={"documents","market","party","need","order","timing","coverage"}
class Error(Exception):
    def __init__(self,reason,status=422):
        self.status=status
        super().__init__(reason)
def require(condition,reason="Действие недоступно",status=403):
    if not condition:raise Error(reason,status)
def clean(value,limit=4000):
    require(isinstance(value,str) and 0<len(value.strip())<=limit and "\x00" not in value,"Проверьте текст",422)
    return value.strip()
def member(user):
    require(user.is_authenticated and user.is_active,'Войдите в систему',401)
    m=Member.objects.select_related('user').filter(user=user,active=True).first()
    require(active(m))
    return m
def visible(m):
    return scope(m)
record=log
@transaction.atomic
def command(user,pk,payload):
    m=member(user)
    c=visible(m).select_for_update(of=('self',)).filter(pk=pk).first()
    require(c is not None,'Заявка не найдена',404)
    require(type(payload.get('revision')) is int and payload['revision']==c.revision,'Обновите карточку',409)
    strict=bool(c.project_id) or settings.ENV in ('pilot','production')
    role = m.role
    seat=c.assignments.filter(role=role).first()
    principal=seat.member_id if seat else m.id
    require(role not in ('observer','admin','operator'))
    private=False
    action=clean(payload.get('action'),32)
    text=clean(payload.get('text'))
    details={}
    pending=c.questions.filter(answered__isnull=True)
    if action=='comment':
        require(c.stage!='draft')
        private=payload.get('internal') is True
        require(not private or role=='expert')
    elif action=='save':
        require(role=='expert' and c.stage=='review')
        private=True
        c.draft={'text':text,'checks':payload.get('checks',{})}
        require(isinstance(c.draft['checks'],dict) and set(c.draft['checks'])<=CHECKS and all(isinstance(v,dict) and all(type(z)==str for z in v.values()) for v in c.draft['checks'].values()))
        details=c.draft.copy()
    elif action=='publish':
        require(role in ('initiator','pm','expert') and c.stage=='review')
        f=c.files.filter(id=payload.get('file'),status='clean',public=False).first()
        require(f and (role=='expert' or f.owner==m))
        f.public=True
        f.save()
        details={'file':f.id,'version':f.version}
    elif action=='edit':
        require(role=='initiator' and c.stage=='draft')
        from bridge import money
        try:
            c.kopecks=money(payload['amount'])
            c.planned_on=date.fromisoformat(payload['planned_on'])
        except (ValueError,TypeError,KeyError):raise Error('Проверьте сумму и дату')
        details={'previous':snapshot(c)}
        c.purpose=clean(payload.get('purpose'))
        c.party=clean(payload.get('party'),255)
    elif action=='submit':
        require(role=='initiator' and c.stage=='draft')
        c.stage='review'
        for r in ('pm','expert','bank','director'):
            if not c.assignments.filter(role=r,member__active=True,member__user__is_active=True).exists(): c.stage='routing'
    elif action=='reconcile':
        require(role=='treasury' and c.stage=='hold')
        c.stage='review'
        require(c.payment!='cancelled','Сначала нужна подтверждённая корректировка отмены',409)
        c.publication={}
        c.draft={}
        c.tedo='review'
        c.decision=c.bank=c.risk='unknown'
        c.formal={}
        c.completed=None
        c.hold={}
    elif action == "ask":
        require((role=='expert' and c.stage=='review') or (role=='bank' and c.stage in ('bank','reconsider')))
        target=clean(payload.get('target'),32)
        require(target in ({"initiator","pm","expert"} if role=='bank' else {"initiator","pm"}))
        a=c.assignments.filter(role=target,member__active=True,member__role=target,member__user__is_active=True).first()
        require(a is not None,'Требуется назначить исполнителя',409)
        require(active(a.member))
        file=payload.get('file')
        direction=payload.get('direction','')
        require(not direction or direction in CHECKS)
        if file: require(c.files.filter(id=file,public=True,status='clean').exists())
        q = Question.objects.create(case=c, sender=m, target=a.member, body=text,due=deadline(),file_id=file or None,direction=direction)
        if role=='expert': c.tedo='waiting'
        else: c.bank='waiting' 
        details={'question':q.pk,'target':a.member_id}
    elif action=='answer':
        require(c.stage in ("review","bank","reconsider"))
        qid = payload.get('question')
        require(type(qid) is int and 0<qid<2**63,'Проверьте номер вопроса',422)
        q=pending.filter(pk=qid).first()
        require(q is not None,'Вопрос недоступен',404)
        require(q.target_id == principal or (role=='pm' and q.target.role=='initiator'))
        q.answer,q.respondent,q.answered=text,m,timezone.now()
        q.save()
        if not pending.exists():
            if c.stage=='review': c.tedo='answered'
            else: c.bank='answered' 
        details={'question':q.pk,'target':q.target_id}
    elif action in ("conclude","reuse"):
        if action=='reuse':
            old=c.events.filter(revision=payload.get('previous'),action='conclude').first()
            require(old and old.details.get('snapshot')==snapshot(c),'Изменились условия или документы',409)
            payload={**payload,'checks':old.details['checks']}
        require(role == "expert" and c.stage == "review")
        require(c.assignments.filter(role='bank',member__role='bank',member__active=True,member__user__is_active=True).exists(),'Требуется назначить представителя банка',409)
        require(not pending.exists(),'Есть открытые вопросы',409)
        checks=payload.get('checks')
        require(isinstance(checks,dict) and set(checks)==CHECKS,'Заполните семь проверок',422)
        results={}
        for name,val in checks.items():
            require(isinstance(val,dict) and val.get('result') in ('clear','risk','na'),'Проверьте результат',422)
            result=val['result']
            results[name]={'result':result,'basis':clean(val.get('basis')) if result!='clear' else ''}
            for k in ('note','severity','evidence','owner','recommend','mitigation','reason'):
                if val.get(k): results[name][k]=clean(val[k],1000)
            if result=='risk' and strict:
                require(results[name].get('reason'),'Укажите причину риска',422)
        require(any(x['result']!='na' for x in results.values()),'Нужна применимая проверка',422)
        c.risk = ('risk' if any(v['result']=='risk' for v in results.values()) else 'clear')
        c.stage='bank'
        risk=[v.get("mitigation") for v in results.values() if v["result"]=="risk"]
        if risk and all(v=="removed" for v in risk): c.risk="removed"
        elif "removed" in risk or "partial" in risk: c.risk="partial"
        elif "remains" in risk: c.risk="remains"
        c.tedo='previous' if action=='reuse' else 'final'
        details={"checks":results,"snapshot":snapshot(c),"text":text,"revision":c.revision+1}
        if action=='reuse': details.update(previous=old.revision,original=old.text)
        c.publication=details.copy()
        c.draft={}
    elif action=='decide':
        require(role=='bank' and c.stage in ('bank','reconsider','deferred','repeat_refusal'))
        require(not pending.exists(),'Есть открытые вопросы',409)
        decision=payload.get('decision')
        require(decision in ('approve','reject','defer'),'Укажите решение',422)
        if c.stage=='repeat_refusal':
            require(m.override or not strict)
            require(decision != 'reject','Решение уже принято',409)
        c.due_back=None
        if decision=='defer':
            try: c.due_back=date.fromisoformat(payload.get("return_on") or ("" if strict else str(timezone.localdate()+timedelta(days=1))))
            except (TypeError,ValueError): raise Error("Укажите дату возврата")
            require(c.due_back>timezone.localdate(),"Укажите будущую дату",422)
        c.bank=c.decision = decision
        c.completed=timezone.now() if decision!='defer' else None
        c.stage={'approve':'approved','reject':'repeat_refusal' if c.appealed else 'refused','defer':'deferred'}[decision]
        details = {"decision":decision,"return_on":str(c.due_back) if c.due_back else None,"revision":c.revision+1,"text":text,"author":m.user.get_full_name() or m.user.username,"amount":str(c.kopecks),"at":timezone.now().isoformat(),"publication":c.publication.get('revision')}
        c.formal=details.copy()
    elif action=='appeal':
        require(role=='initiator' and c.stage in ('refused','deferred') and not c.appealed)
        require(c.assignments.filter(role='director',member__role='director',member__active=True,member__user__is_active=True).exists(),'Нужен действующий руководитель',409)
        c.completed=c.due_back=None
        c.stage, c.appealed = "director", True
    elif action=='resolve':
        require(role=='director' and c.stage=='director')
        c.stage='reconsider'
    else:raise Error('Неизвестная операция',400)
    c.revision+=1
    c.save()
    record(c, m, action, text, details,private)
    return c

def snapshot(c):
    return dict(amount=str(c.kopecks),party=c.party,purpose=c.purpose,planned=str(c.planned_on),registry=str(c.registry_on),params=c.params,files=list(c.files.filter(status="clean",public=True).order_by("id").values_list("id",flat=True)))
