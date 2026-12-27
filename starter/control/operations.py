import secrets,os,json
from datetime import date,timedelta
from zoneinfo import ZoneInfo
from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone
import pyotp
from .models import Member,Invite,Audit,Organization,ALL,Assignment,Task,Case,Project,Delegation,Profile,Incoming,Mapping,Outgoing,Policy,Notice
from .security import who,sha,seal,rate
from .service import require,clean,Error,visible
from .workflow import active,log,name,sync
from . import exchange

def ticket(a,kind):
    token=secrets.token_urlsafe(36)
    Invite.objects.filter(member=a,kind=kind).delete()
    Invite.objects.create(member=a,digest=sha(token),kind=kind,expires=timezone.now()+timedelta(hours=24 if kind=='invite' else 1))
    transaction.on_commit(lambda:send_mail('Финконтроль · подтверждение доступа',settings.PUBLIC+'/#activate/'+token,None,[a.user.email]))
def recover(r,p):
    addr=clean(p['username'],254).lower()
    rate('recover:'+addr,4)
    a=Member.objects.filter(user__email__iexact=addr,active=True,user__is_active=True).first()
    if a:ticket(a,'recover')
    return {'ok':True}
@transaction.atomic
def activate(r,p):
    token=sha(clean(p['token'],100))
    invite=Invite.objects.select_for_update().filter(digest=token,expires__gt=timezone.now()).first()
    require(invite,'Ссылка недействительна или истекла',410)
    a=invite.member
    if invite.kind=='recover':require(active(a))
    if invite.kind=='invite' and not r.session.get('enroll_'+token):r.session['enroll_'+token]=pyotp.random_base32()
    if not p.get('password'):return dict(secret=r.session.get('enroll_'+token,''),username=a.user.username,otp=bool(a.otp))
    pw=clean(p['password'],256)
    require(len(pw)>=14 and not pw.isdigit() and pw.lower()!=a.user.username.lower(),'Минимум 14 символов, используйте буквы',422)
    if a.otp or invite.kind=='invite':
        from .security import unseal
        seed=r.session.get('enroll_'+token) if invite.kind=='invite' else unseal(a.otp)
        require(pyotp.TOTP(seed).verify(str(p.get('code',''))),'Проверьте код приложения',422)
        a.otp=seal(seed)
    a.user.set_password(pw);a.user.is_active=True;a.user.save()
    a.epoch+=1;a.active=True;a.save()
    Invite.objects.filter(member=a).delete()
    r.session.flush()
    Audit.objects.create(actor=a.user.username,action='Подтверждён доступ')
    return {'ok':True}

@transaction.atomic
def admin(r,p):
    m=who(r);require(m.role=='admin')
    op=p.get('op')
    if op:
        if op=='org':
            code=clean(p['code'],32)
            require(p['kind'] in ('sber','tedo','aq') and not Organization.objects.filter(pk=code).exists())
            Organization.objects.create(code=code,title=clean(p['title'],128),kind=p['kind'])
        elif op=='policy':
            days=int(p['days'])
            require(1<=days<=60)
            holidays=[date.fromisoformat(x.strip()).isoformat() for x in p.get('holidays','').split(',') if x.strip()]
            zone=clean(p['zone'],64)
            ZoneInfo(zone)
            Policy.objects.update_or_create(id=1,defaults={'days':days,'zone':zone,'holidays':holidays})
        elif op=='invite':
            role=p['role'];addr=clean(p['email'],150).lower()
            try:validate_email(addr)
            except ValidationError:raise Error('Проверьте адрес')
            require(role in ALL and role!='admin' and not User.objects.filter(email__iexact=addr).exists() and not User.objects.filter(username__iexact=addr).exists(),'Роль или адрес недоступны',422)
            org=Organization.objects.filter(code=p['org'],kind=ALL[role],active=True).first()
            require(org,'Выберите подходящую организацию',422)
            user=User.objects.create_user(addr,email=addr,first_name=clean(p['name'],130),is_active=False)
            a=Member.objects.create(user=user,role=role,org=org.code)
            ticket(a,'invite')
        elif op=='project':
            Project.objects.create(name=clean(p['name'],128),org=m.org)
        else:
            a=Member.objects.select_for_update().filter(pk=p['member']).exclude(pk=m.pk).exclude(role='admin').first()
            require(a)
            if op in ('revoke','resend'):
                a.active=False;a.user.is_active=False;a.user.save();a.epoch+=1;a.save()
                Invite.objects.filter(member=a).delete()
                if op=='resend':ticket(a,'invite')
            elif op=='rights':
                require(a.role in ('treasury','bank'))
                if a.role=='bank':a.override=not a.override
                else:a.export=not a.export
                a.epoch+=1;a.save()
            else:
                pr=Project.objects.select_for_update().get(pk=p['project'],org=m.org)
                require(a.org==pr.org or a.role in ('bank','expert'))
                require(a.role!='operator')
                if op in ('join','route'):
                    pr.team.add(a)
                    if op=='route':
                        require(active(a) and a.role!='initiator')
                        pr.routes[a.role]=a.id;pr.save()
                elif op=='leave':
                    pr.team.remove(a)
                    if pr.routes.get(a.role)==a.id:pr.routes.pop(a.role);pr.save()
                    Delegation.objects.filter(project=pr,principal=a).delete()
                    Delegation.objects.filter(project=pr,deputy=a).delete()
                    for c in Case.objects.filter(project=pr,assignments__member=a).select_for_update(of=('self',)):
                        c.assignments.filter(member=a).delete();c.revision+=1;c.save();log(c,m,'assign','Назначение отозвано',{})
                elif op=='delegate':
                    deputy=pr.team.filter(pk=p['deputy'],active=True,role=a.role,org=a.org).exclude(pk=a.id).first()
                    require(deputy and pr.team.filter(pk=a.pk).exists() and a.role not in ('initiator','observer','treasury'))
                    start,end=date.fromisoformat(p['start']),date.fromisoformat(p['end'])
                    require(start<=end and not Delegation.objects.filter(project=pr,principal=a,end__gte=start,start__lte=end).exists(),'Проверьте период замещения',422)
                    Delegation.objects.create(project=pr,principal=a,deputy=deputy,start=start,end=end)
                else:raise Error('Неизвестная операция')
        desc={'org':'Новая организация','policy':'Рабочий календарь','invite':'Приглашение','project':'Новый проект','revoke':'Блокировка','resend':'Повторное приглашение','rights':'Специальное право','join':'Включение в проект','route':'Маршрут проекта','leave':'Исключение из проекта','delegate':'Замещение'}
        Audit.objects.create(actor=name(m),action=desc[op]+' · '+str(p.get('member',''))+' '+str(p.get('project','')))
    cal=Policy.objects.filter(id=1).first() or Policy()
    return dict(members=[dict(id=a.id,name=name(a),role=a.role,org=a.org,active=a.active,projects=list(a.projects.values_list('id',flat=True)),rights=a.override or a.export) for a in Member.objects.exclude(role='admin').select_related('user')],projects=list(Project.objects.filter(org=m.org).values('name','id','routes')),orgs=list(Organization.objects.values()),log=list(Audit.objects.order_by('-id').values()[:100]),days=cal.days,zone=cal.zone,holidays=', '.join(cal.holidays),delegations=list(Delegation.objects.values()))

def operator(r,p):
    m=who(r);require(m.role=='operator')
    qs=Profile.objects.filter(org=m.org)
    result=[]
    op=p.get('op')
    if op:
        prof=qs.get(pk=p['profile'])
        if op=='save':
            mapping=exchange.validate(p['mapping'])
            require(p['mode'] in ('off','sim','live'))
            if p['mode']!='off':
                require(prof.mode in ('off',p['mode']))
                require((prof.scope.startswith('pilot-'))==(p['mode']=='sim'))
                require(settings.ENV!='production' or p['mode']=='live')
            prof.mode=p['mode'];prof.mapping=mapping;prof.scheduled=p.get('scheduled') is True
            prof.status={'off':'Отключено','sim':'Симулятор','live':'Ожидает проверки'}[prof.mode]
            prof.save()
        elif op in ('test','pull'):
            require(prof.mode!='off')
            result=exchange.run(prof,op=='test')
        elif op=='retry':
            Outgoing.objects.filter(status='Ошибка').update(attempts=0,retry=None)
        else:raise Error('Неизвестная операция')
        Audit.objects.create(actor=name(m),action='Обмен · '+prof.scope+' · '+{'save':'Настройка','test':'Проверка','pull':'Приём','retry':'Повтор'}[op])
    return dict(result=result,profiles=list(qs.order_by('id').values()),items=list(Incoming.objects.filter(profile__in=qs).order_by('-id').values('id','profile__scope','eid','status','created','version')[:100]),out=list(Outgoing.objects.filter(event__action='decide',event__case__project__org=m.org).order_by('-id').values('id','status','attempts')[:100]),errors=qs.filter(status__startswith='Ошибка').count(),queue=Notice.objects.filter(sent=False).count(),quarantine=Incoming.objects.filter(profile__in=qs,status__in=['Конфликт','Карантин']).count())
@transaction.atomic
def reconcile(r,p):
    m=who(r);require(m.role=='treasury')
    if p.get('op')=='confirm':
        try:return exchange.confirm(m,p)
        except (exchange.Upstream,exchange.Rejected,OSError):raise Error('Проверьте доступ и соответствие источника',409)
    if p.get('op')=='assign':
        from .registry import seats
        c=visible(m).select_for_update(of=('self',)).filter(id=p['case']).first()
        require(c and c.stage not in ('draft','approved'))
        require(c.revision==p.get('revision'),'Обновите данные',409)
        x=c.project.team.filter(pk=p.get('member'),active=True,user__is_active=True).first()
        require(active(x) and x.role in ('expert','bank','director','pm','observer','initiator') and (x.role in ('expert','bank') or x.org==m.org))
        old=c.assignments.filter(role=x.role).first()
        if old:
            require(old.member!=x and x.role!='initiator')
            c.questions.filter(target=old.member,answered=None).update(target=x)
            old.member=x;old.save()
        else:Assignment.objects.create(case=c,member=x,role=x.role)
        if c.stage=='routing' and set(c.assignments.values_list('role',flat=True))>={'initiator','pm','expert','bank','director'}:c.stage='review'
        c.revision+=1;c.save();log(c,m,'assign','Назначен сотрудник · '+name(x),{})
        return {'id':c.id}
    q=Incoming.objects.filter(profile__org=m.org,status='Ожидает сверки').exclude(profile__mode='off').order_by('id')
    entries=[]
    for it in q[:200]:
        d=it.payload;data=d['data'].copy();data.pop('content',None)
        link=Mapping.objects.filter(profile=it.profile,external=d['request_id']).first()
        entries.append(dict(id=it.pk,profile=it.profile.scope,kind=d['kind'],data=data,external=d['request_id'],linked=link.case_id if link else None))
    return dict(items=entries,cases=list(visible(m).exclude(stage='draft').order_by('-created').values('id','number','party','kopecks','revision','project_id','stage')[:1000]),people=[dict(id=a.id,name=name(a),role=a.role,projects=list(a.projects.values_list('id',flat=True))) for a in Member.objects.filter(active=True,projects__org=m.org).distinct() if a.role in ('initiator','expert','director','pm','bank','observer')])
