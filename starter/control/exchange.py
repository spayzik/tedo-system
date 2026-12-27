"""Network configuration comes only from the deployment secret store."""
import json,os,ssl,hashlib,time,re,uuid
from datetime import timedelta
from pathlib import Path
from email.utils import parsedate_to_datetime
from defusedxml.ElementTree import fromstring
import httpx
from django.conf import settings
from django.utils import timezone
from django.db import transaction
from django.db.models import Q
from bridge import ReadOnly,parse_event,classify,Rejected,Upstream,need,DIADOC
from .models import Profile,Incoming,Mapping,Outgoing,Audit,Case,Member,Assignment,Project
from .service import require,Error,visible
from .registry import create
from .workflow import log
from .documents import put
from .security import seal,unseal

SIM=os.getenv('FC_SIM','http://127.0.0.1:3190')
def config(p):
    if p.mode=='sim' and settings.ENV!='production':
        return dict(base=SIM+'/'+p.system,token='sim',issuer=SIM,refresh_token='simulated',client_id='sim',client_secret='sim',box='box-aq',organization='org-aq')
    if p.mode!='live':raise Rejected('Профиль отключён')
    cfg=json.loads(Path(os.environ['FC_PROFILES']).read_text())[p.scope]
    ReadOnly(cfg['base'])
    if cfg['base'] not in cfg['allow'] or cfg['system']!=p.system or cfg['org']!=p.org:raise Rejected('Нет разрешения')
    if p.system=='diadoc':
        if cfg['base']!=DIADOC:raise Rejected('Проверьте адрес')
        cfg['issuer']='https://identity.kontur.ru'
    return cfg
def request(url,token=None,params=None,data=None,body=None,limit=4194304,timeout=8,binary=False):
    for attempt in range(3):
        wait=2**attempt
        try:
            ctx=ssl.create_default_context(cafile=os.environ.get('FC_CA'))
            with httpx.Client(timeout=timeout,verify=ctx,trust_env=False,follow_redirects=False) as client:
                headers={'Accept-Encoding':'identity','Accept':'application/octet-stream' if binary else 'application/json'}
                if token:headers['Authorization']='Bearer '+need(token,16384)
                with client.stream('POST' if data or body else 'GET',url,params=params,headers=headers,data=data,json=body) as r:
                    status=r.status_code
                    if status==200:
                        if r.headers.get('content-encoding','identity')!='identity':raise Rejected('Нужны несжатые данные')
                        buf=bytearray()
                        for chunk in r.iter_bytes(65536):
                            if len(buf)+len(chunk)>limit:raise Rejected('Превышен лимит')
                            buf.extend(chunk)
                        return bytes(buf) if binary else json.loads(buf)
                    if status not in (408,429,500,502,503,504):raise Upstream(status)
                    if 'Retry-After' in r.headers:
                        value=r.headers['Retry-After']
                        wait=int(value) if value.isdigit() else max(0,(parsedate_to_datetime(value)-timezone.now()).total_seconds())
        except httpx.TransportError:status='сеть'
        if attempt==2 or wait>15:raise Upstream(status,True)
        time.sleep(wait)
def diadoc(cfg):
    vault=Path(cfg['vault']) if cfg.get('vault') else None
    if not vault and cfg['issuer']!=SIM:raise Rejected('Не настроено хранилище')
    rt=unseal(vault.read_text()) if vault and vault.exists() else cfg['refresh_token']
    token=request(cfg['issuer']+'/connect/token',data=dict(grant_type='refresh_token',client_id=cfg['client_id'],client_secret=cfg['client_secret'],refresh_token=rt))
    if vault and token.get('refresh_token'):
        temp=vault.with_suffix('.tmp')
        with open(os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600),'w') as f:f.write(seal(token['refresh_token']))
        temp.replace(vault)
    access=need(token['access_token'],16384)
    orgs=request(cfg['base']+'/GetMyOrganizations',access)
    if not any(o.get('OrgId')==cfg['organization'] and any(b['BoxId']==cfg['box'] for b in o['Boxes']) for o in orgs['Organizations']):raise Upstream(403)
    return access
def validate(mapping):
    if not isinstance(mapping,dict) or not set(mapping)<={'protocol','entity','fields','values','kind','payload','category'}:raise Rejected('Состав сопоставления')
    if mapping.get('protocol','gateway') not in ('gateway','odata'):raise Rejected('Протокол')
    for s in [mapping.get('entity','_'),mapping.get('payload','_'),*mapping.get('fields',{}).values()]:
        if not isinstance(s,str) or not re.fullmatch(r'[^\W\d]\w{0,149}',s):raise Rejected('Имя свойства')
    if not isinstance(mapping.get('values',{}),dict):raise Rejected('Справочники')
    if mapping.get('protocol')=='odata' and (not mapping.get('entity') or not (mapping.get('payload') or mapping.get('fields'))):raise Rejected('Укажите сущность и поля')
    return mapping
def odata(x,m):
    if m.get('payload'):return json.loads(x[m['payload']])
    out={'kind':m['kind'],'data':{}}
    for target,source in m['fields'].items():
        value=str(x[source])
        val=m.get('values',{}).get(target,{}).get(value,value)
        if target in ('request_id','revision','event_id'):out[target]=int(val) if target=='revision' else val
        else:out['data'][target]=val
    return out
def metadata(cfg):
    xml=fromstring(request(cfg['base']+'/$metadata',cfg['token'],binary=True,limit=16777216))
    return {k:[x.attrib['Name'] for x in xml.iter() if x.tag.split('}')[-1]==k][:1000] for k in ('EntitySet','Property','NavigationProperty')}
def fetch(p,cfg,cursor):
    m=validate(p.mapping)
    if p.system=='diadoc':
        token=diadoc(cfg)
        params={'boxId':cfg['box'],'filterCategory':m.get('category','Any.Inbound')}
        if cursor:params['afterIndexKey']=cursor
        docs=request(cfg['base']+'/V3/GetDocuments',token,params)['Documents']
        items=[]
        for d in docs:
            mid,eid=need(d['MessageId']),need(d['EntityId'])
            state=d.get('DocflowStatus',{}).get('PrimaryStatus',{}).get('StatusText','Нет данных')
            items.append(dict(event_id=mid+':'+eid,request_id=mid+':'+eid,revision=1,kind='document',data={'doc_id':eid,'title':need(d['FileName'],180),'version':'1','message':mid,'state':need(state),'box':cfg['box']}))
        return items,docs[-1]['IndexKey'] if len(docs)==100 else None
    if m.get('protocol')=='odata':
        if m['entity'] not in p.metadata.get('EntitySet',[]):raise Rejected('Сверьте метаданные')
        offset=int(cursor or 0)
        data=request(cfg['base']+'/'+m['entity'],cfg['token'],{'$top':100,'$skip':offset,'$format':'json'})
        rows=data.get('value',data.get('d',{}).get('results'))
        return [odata(x,m) for x in rows],str(offset+len(rows)) if len(rows)==100 or rows and (data.get('odata.nextLink') or data.get('@odata.nextLink')) else None
    data=request(cfg['base']+'/events',cfg['token'],{'limit':100,**({'cursor':cursor} if cursor else {})})
    return data['items'],data['next_cursor']
def checksum(obj):return hashlib.sha256(json.dumps(obj,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
@transaction.atomic
def persist(profile,cursor,items,nxt):
    p=Profile.objects.select_for_update().get(pk=profile.pk)
    if p.mode=='off' or p.cursor!=cursor or p.mapping!=profile.mapping:raise Rejected('Изменились настройки')
    if not isinstance(items,list) or len(items)>100 or nxt is not None and (need(nxt,512)==cursor):raise Rejected('Страница')
    result=[]
    for raw in items:
        digest=checksum(raw)
        try:
            if p.system=='diadoc':
                ev={**raw,'source':p.system,'scope':p.scope}
                need(raw['event_id']);need(raw['request_id'])
            else:ev=parse_event(raw,p.system,p.scope)
        except (ValueError,TypeError):
            Incoming.objects.get_or_create(profile=p,eid='error-'+digest,defaults=dict(payload={},version=0,stream='—',checksum=digest,status='Карантин'))
            result.append('invalid');continue
        d=ev['data']
        stream=json.dumps([ev['request_id'],ev['kind'],d.get('doc_id') or d.get('item_id')],ensure_ascii=False)
        prev=Incoming.objects.filter(profile=p,eid=ev['event_id']).first()
        last=Incoming.objects.filter(profile=p,stream=stream,status__in=['Ожидает сверки','Сверено']).order_by('-version').first()
        status=classify(ev,prev.payload if prev else None,last.payload if last else None)
        result.append(status)
        if status=='duplicate':continue
        eid=ev['event_id'] if not prev else 'conflict-'+digest
        Incoming.objects.get_or_create(profile=p,eid=eid,defaults=dict(payload=ev,version=ev['revision'],stream=stream,checksum=digest,status={'new':'Ожидает сверки','stale':'Устарело','conflict':'Конфликт'}[status]))
    p.cursor=nxt
    p.last=timezone.now()
    p.status='Симулятор' if p.mode=='sim' else 'Доступ проверен'
    p.save(update_fields=['cursor','status','last'])
    return result
def pull(p,probe=False):
    cfg=config(p)
    if p.mapping.get('protocol')=='odata':
        p.metadata=metadata(cfg);p.save(update_fields=['metadata'])
    elif probe and p.system!='diadoc' and p.mode=='sim':
        p.metadata=metadata(cfg);p.save(update_fields=['metadata'])
    if probe:
        if p.system=='diadoc':diadoc(cfg)
        elif p.mapping.get('protocol')!='odata':fetch(p,cfg,p.cursor)
        p.status='Симулятор' if p.mode=='sim' else 'Доступ проверен'
        p.save(update_fields=['status'])
        return []
    out=[]
    visited=set()
    for _ in range(100):
        if p.cursor in visited:raise Rejected('Цикл страниц')
        visited.add(p.cursor)
        items,nxt=fetch(p,cfg,p.cursor)
        out+=persist(p,p.cursor,items,nxt)
        p.refresh_from_db()
        if nxt is None:return out
    raise Rejected('Лимит страниц')
def run(p,probe=False):
    try:return pull(p,probe)
    except Exception as exc:
        code=uuid.uuid4().hex[:12]
        reason='Нет полномочий, повторите авторизацию' if isinstance(exc,Upstream) and exc.status in (401,403) else 'Проверьте соединение и формат'
        p.status='Ошибка · '+reason+' · '+code
        p.save(update_fields=['status'])
        print(json.dumps(dict(id=code,system=p.system,error=type(exc).__name__)),flush=True)
        return None

@transaction.atomic
def confirm(m,p):
    require(m.role=='treasury')
    item=Incoming.objects.select_for_update().filter(id=p['id'],status='Ожидает сверки',profile__org=m.org).first()
    require(item,'Событие недоступно',409)
    profile=Profile.objects.select_for_update().get(pk=item.profile_id)
    require(profile.mode!='off')
    ev=item.payload;data=ev['data'];kind=ev['kind']
    require(not Incoming.objects.filter(profile=profile,stream=item.stream,status='Сверено',version__gte=item.version).exists(),'Есть более новая версия',409)
    link=Mapping.objects.filter(profile=profile,external=ev['request_id']).first()
    if link:require(str(link.case_id)==p.get('case'),'Нельзя изменить подтверждённую связь',409)
    if p.get('case'):
        c=visible(m).select_for_update(of=('self',)).filter(id=p['case']).first()
        require(c and c.stage!='draft')
        require(c.revision==p.get('revision'),'Сначала обновите данные',409)
    else:
        require(kind=='request' and not link and not Mapping.objects.filter(profile__org=m.org,external=ev['request_id'],profile__system__in=['erp','erp_uh','uh']).exists(),'Сначала выберите существующую заявку',409)
        amt=data['amount_kopecks']
        c=create(m,dict(project=p['project'],owner=p['owner'],amount=f'{amt//100}.{amt%100:02}',party=data['party_name'],planned_on=data['planned_on'],registry_on=data['registry_on'],purpose=data['purpose']))
        c.source=profile.scope
    if not link:Mapping.objects.create(case=c,profile=profile,author=m,external=ev['request_id'])
    before={'party':c.party,'amount':str(c.kopecks),'params':c.params.copy(),'purpose':c.purpose,'planned':str(c.planned_on),'registry':str(c.registry_on),'decision':c.formal,'payment':c.payment,'publication':c.publication}
    action='imported'
    if kind=='payment':
        allowed=os.getenv('FC_PAYMENT_SOURCE','uh')
        require(profile.system==allowed,'Не назначен источником факта',403)
        if c.payment!='unknown' and c.payment!=data['status']:need(p.get('reason'))
        c.payment=data['status'];action='payment'
        c.paid_on=data.get('paid_on')
        if c.payment=='cancelled':c.stage='hold';c.hold={'reason':'Отмена в источнике'}
    elif kind=='request':
        if (c.party,c.kopecks,c.purpose,str(c.planned_on))!=(data['party_name'],data['amount_kopecks'],data['purpose'],data['planned_on']):
            c.stage='hold';c.hold={'reason':'Изменились параметры','previous':before}
        c.party=data['party_name'];c.kopecks=data['amount_kopecks'];c.purpose=data['purpose'];c.planned_on=data['planned_on'];c.registry_on=data['registry_on'];c.source=profile.scope
        c.params.update({k:v for k,v in data.items() if k not in ('party_name','amount_kopecks','purpose','planned_on','registry_on')})
    elif kind=='context':
        c.params['lines']=[x for x in c.params.get('lines',[]) if x.get('item_id')!=data['item_id']]+[data]
        if c.publication:c.stage='hold';c.hold={'reason':'Изменилась потребность'}
    elif kind=='document':
        if profile.system=='diadoc':
            cfg=config(profile)
            require(data['box']==cfg['box'])
            token=diadoc(cfg)
            blob=request(cfg['base']+'/V4/GetEntityContent',token,dict(boxId=cfg['box'],messageId=data['message'],entityId=data['doc_id']),binary=True,limit=10485760)
            put(c,m,data['title'],blob)
        elif data.get('content'):
            import base64
            put(c,m,data['title'],base64.b64decode(data['content'],validate=True))
        action='imported'
    c.revision+=1;c.save()
    log(c,m,action,'Сверено · '+profile.scope+' · '+(p.get('reason') or 'Подтверждена связь'),dict(incoming=item.id,before=before,kind=kind,status=c.payment),private=kind=='document')
    item.status='Сверено';item.save()
    profile.status='Данные сверены' if profile.mode=='live' and not Incoming.objects.filter(profile=profile,status='Ожидает сверки').exists() else profile.status
    profile.save()
    Audit.objects.create(actor=m.user.username,action='Сверка события № '+str(item.id))
    return {'id':c.id}
def cycle():
    for p in Profile.objects.filter(scheduled=True).exclude(mode='off'):
        if not p.last or p.last<timezone.now()-timedelta(minutes=15):run(p)
    if os.getenv('FC_ACK_SIM')!='1' or settings.ENV=='production':return
    for o in Outgoing.objects.filter(event__action='decide',attempts__lt=4).exclude(status='Подтверждено').filter(Q(retry=None)|Q(retry__lte=timezone.now()))[:30]:
        with transaction.atomic():
            o=Outgoing.objects.select_for_update(skip_locked=True).filter(id=o.id).exclude(status='Подтверждено').first()
            if not o:continue
            ev=o.event
            payload=dict(event_id=str(ev.pk),request_id=str(ev.case_id),revision=ev.revision,decision=ev.details['decision'])
            try:
                ack=request(SIM+'/results',body=payload)
                if ack.get('ack')!=str(ev.pk):raise Rejected('Нет подтверждения')
                o.status='Подтверждено'
            except Exception:
                o.status='Ошибка';o.retry=timezone.now()+timedelta(minutes=2**o.attempts)
            o.attempts+=1;o.save()
