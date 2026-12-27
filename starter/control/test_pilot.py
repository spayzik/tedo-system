import os,json,io,csv,tempfile,secrets,pyotp,hashlib
from unittest.mock import patch
from datetime import timedelta
from django.test import TestCase,Client,override_settings
from django.db import transaction,DatabaseError
from django.utils import timezone
from django.core.files.uploadedfile import SimpleUploadedFile
from django.contrib.auth.models import User
from openpyxl import load_workbook
from .models import ALL,Member,Project,Case,Task,Event,Notice,Material,Profile,Incoming,Delegation,Audit,Outgoing
from .registry import create,metrics
from .service import command,Error,visible
from .security import seal
def results():
    from .service import CHECKS
    return {k:dict(result='risk',basis='Превышение') if k=='need' else dict(result='clear') for k in CHECKS}
from . import exchange as ex,worker
from .documents import scan,process
from bridge import Upstream,Rejected

def member(role,tag=''):
    u=User.objects.create_user(role+tag,first_name='Сотрудник '+role,email=role+tag+'@pilot.invalid')
    return Member.objects.create(user=u,role=role,org=ALL[role],active=True,export=role=='treasury')
class Pilot(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.s={r:member(r) for r in ALL}
        cls.pr=Project.objects.create(name='А',routes={k:v.pk for k,v in cls.s.items()})
        cls.pr.team.set(cls.s.values())
        cls.data=dict(project=cls.pr.id,amount='999.99',party='Партнёр',purpose='Поставка',planned_on='2027-01-21',lines=[dict(need='300',volume='600')])
        cls.c=create(cls.s['initiator'],cls.data)
    def client_as(self,role):
        c=Client()
        c.force_login(self.s[role].user if isinstance(role,str) else role.user)
        return c
    def post(self,c,path,p,**kw):
        return c.post('/api/'+path,p,content_type='application/json',**kw)
    def act(self,role,action,**kw):
        self.c=command(self.s[role].user,self.c.id,dict(action=action,revision=self.c.revision,text='Комментарий',**kw))
    def conclude(self):
        x=results();x['need'].update(reason='Лишние модули',severity='high')
        self.act('expert','conclude',checks=x)
    def test_create_idempotent(self):
        cl=self.client_as('initiator')
        for k in ('party','amount','planned_on','purpose'):
            self.assertEqual(self.post(cl,'register',{**self.data,k:''}).status_code,422)
        for v in ['0','0.001','Nan','-10']:
            self.assertEqual(self.post(cl,'register',{**self.data,'amount':v}).status_code,422)
        a,b=[self.post(cl,'register',self.data,HTTP_IDEMPOTENCY_KEY='abc') for _ in range(2)]
        self.assertEqual(a.json(),b.json());self.assertEqual(Case.objects.count(),2)
        self.assertEqual(Task.objects.filter(closed=None,owner=self.s['expert']).count(),2)
        self.assertEqual(self.c.payment,'unknown');self.assertEqual(self.c.risk,'unknown')
    def test_math(self):
        self.assertEqual(metrics(self.data['lines'][0])['percent'],'50.00')
        self.assertIsNone(metrics(dict(volume='0',need='0'))['percent'])
        self.assertNotIn('extra',metrics(dict(volume='600')))
    def test_draft_private_and_followup(self):
        self.act('expert','save',checks={})
        self.assertFalse(visible(self.s['bank']).exists())
        self.assertEqual(self.client_as('pm').get('/api/cases/'+str(self.c.pk)).json()['draft'],{})
        with self.assertRaises(Error):self.act('expert','conclude',checks={k:dict(result='na',basis='Нет') for k in results()})
        self.conclude()
        self.assertEqual(self.client_as('bank').get('/api/cases/'+str(self.c.pk)).json()['events'][1]['action'],'conclude')
        self.act('bank','decide',decision='reject');self.act('initiator','appeal');self.act('director','resolve')
        self.act('bank','ask',target='expert')
        self.assertEqual(self.c.formal['decision'],'reject')
        self.act('expert','answer',question=self.c.questions.get().id)
        self.act('bank','decide',decision='reject')
        with self.assertRaises(Error):self.act('initiator','appeal')
        with self.assertRaises(Error):self.act('bank','decide',decision='approve')
        Member.objects.filter(pk=self.s['bank'].pk).update(override=True)
        self.act('bank','decide',decision='approve')
        self.assertEqual(self.c.events.filter(action='decide').count(),3)
    def test_return_and_late(self):
        self.conclude()
        with self.assertRaises(Error):self.act('bank','decide',decision='defer')
        self.act('bank','decide',decision='defer',return_on=str(timezone.localdate()+timedelta(days=1)))
        Case.objects.update(due_back=timezone.localdate())
        worker.resume(self.c.id);worker.resume(self.c.id)
        t=Task.objects.get(closed=None);self.assertEqual(t.owner,self.s['bank'])
        t.due=timezone.now()-timedelta(days=1);t.save()
        worker.reminder(t.pk);worker.reminder(t.pk)
        self.assertEqual(Notice.objects.filter(reason__startswith='Просрочено').count(),1)
        self.assertFalse(Case.objects.get().appealed)
    def test_scope_and_sessions(self):
        foreign=member('expert','2')
        c=self.client_as(foreign)
        self.assertEqual(c.get('/api/cases?q=Партнёр').json()['stats']['all'],'0')
        self.assertFalse(c.get('/api/cases?view=log').json()['items'])
        self.assertFalse(c.get('/api/cases?view=tasks').json()['items'])
        self.assertFalse(c.get('/api/me').json()['notices'])
        self.assertFalse(sum(i['count'] for i in c.get('/api/reports').json()['items']))
        self.assertEqual(c.get('/api/cases/'+str(self.c.pk)).status_code,404)
        for role in ('operator','admin','observer','initiator','expert'):self.assertEqual(self.client_as(role).get('/api/export/csv').status_code,403)
        cl=self.client_as('expert')
        self.c.assignments.filter(role='expert').delete()
        self.assertEqual(cl.get('/api/cases/'+str(self.c.pk)).status_code,404)
        u=self.s['expert'].user;u.is_active=False;u.save()
        self.assertEqual(cl.get('/api/me').status_code,401)
    def test_audit_database(self):
        cl=self.client_as('observer')
        self.assertEqual(self.post(cl,f'cases/{self.c.id}/commands',dict(action='comment',text='x',revision=1)).status_code,403)
        for fn in (lambda:Event.objects.update(text='x'),lambda:Event.objects.all().delete()):
            with self.assertRaises(DatabaseError),transaction.atomic():fn()
    def test_files(self):
        with tempfile.TemporaryDirectory() as d,override_settings(MEDIA_ROOT=d):
            c=self.client_as('initiator')
            def send(name,data):
                self.c.refresh_from_db()
                return c.post(f'/api/cases/{self.c.id}/upload',dict(revision=self.c.revision,file=SimpleUploadedFile(name,data)))
            self.assertEqual(send('x.pdf',b'wrong').status_code,422)
            self.assertEqual(send('x.exe',b'bad').status_code,422)
            for i in range(2):
                content=('Проверка '+str(i)).encode()
                fid=send('sample.txt',content).json()['id'];url='/api/files/'+str(fid)
                self.assertEqual(c.get(url).status_code,404)
                preview=self.client_as('observer').get('/api/cases/'+str(self.c.id))
                if i==0:self.assertNotIn('sample.txt',preview.content.decode())
                self.assertEqual(len(preview.json()['files']),i)
                self.assertNotIn(fid,[v['id'] for v in preview.json()['files']])
                process(fid)
                self.assertEqual(b''.join(c.get(url).streaming_content),content)
                self.c.refresh_from_db();self.act('initiator','publish',file=fid)
            self.conclude()
            self.assertEqual(len(self.c.publication['snapshot']['files']),2)
            self.assertEqual(self.client_as('observer').get(url).status_code,404)
            self.assertEqual(self.client_as(member('expert','other')).get(url).status_code,404)
            self.assertEqual(self.client_as('bank').get(url).status_code,200)
            self.assertEqual(Material.objects.get(id=fid).version,2)
    def test_csv_xlsx(self):
        for i in range(26):create(self.s['initiator'],{**self.data,'party':'=1+1','amount':str(50+i)})
        cl=self.client_as('treasury')
        q='?sort=-kopecks&q=%3D1'
        data=cl.get('/api/cases'+q).json()
        self.assertEqual(data['total'],26);self.assertEqual(len(data['items']),25)
        rows=list(csv.reader(io.StringIO(cl.get('/api/export/csv'+q).content.decode('utf-8-sig')),delimiter=';'))[1:]
        xl=list(load_workbook(io.BytesIO(cl.get('/api/export/xlsx'+q).content)).active.values)[1:]
        self.assertEqual(len(rows),26)
        self.assertEqual([x[0] for x in rows],[x[0] for x in xl])
        self.assertEqual(sum(x[3] for x in xl)*100,int(data['sum']))
        self.assertEqual([float(x[3].replace(',','.')) for x in rows],[x[3] for x in xl])
        self.assertEqual(xl[0][2],"'=1+1")
    def test_delegate_and_revocation(self):
        a=member('expert','3');pr=self.pr;pr.team.add(a)
        today=timezone.localdate()
        de=Delegation.objects.create(principal=self.s['expert'],deputy=a,project=pr,start=today,end=today)
        command(a.user,self.c.id,dict(action='ask',text='Кому?',revision=1,target='pm'))
        self.assertEqual(self.c.events.last().actor,a)
        self.assertIn('represented',self.c.events.last().details)
        de.end=today-timedelta(days=1);de.save()
        self.assertFalse(visible(a).exists())
        self.s['pm'].active=False;self.s['pm'].save()
        with patch('control.worker.send_mail') as mail:
            while worker.deliver():pass
            self.assertNotIn('pm@pilot.invalid',str(mail.call_args_list))
    def test_mfa(self):
        m=self.s['expert'];secret=pyotp.random_base32();m.otp=seal(secret);m.save()
        pw=secrets.token_urlsafe(20);m.user.set_password(pw);m.user.save()
        p=dict(username=m.user.username,password=pw)
        self.assertEqual(self.post(self.client,'login',p).status_code,401)
        p['code']=pyotp.TOTP(secret).now()
        self.assertEqual(self.post(self.client,'login',p).status_code,200)
        self.assertEqual(self.post(Client(),'login',p).status_code,401)
        Member.objects.filter(id=m.id).update(role='observer')
        self.assertEqual(self.client.get('/api/me').status_code,401)
    def test_invite(self):
        from django.core import mail
        a=self.client_as('admin')
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.post(a,'admin',dict(op='invite',email='new@pilot.invalid',role='bank',org='sber',name='Сотрудник')).status_code,200)
        token=mail.outbox[-1].body.split('/')[-1]
        secret=self.post(self.client,'activate',dict(token=token)).json()['secret']
        p=dict(token=token,password=secrets.token_urlsafe(24),code=pyotp.TOTP(secret).now())
        self.assertEqual(self.post(self.client,'activate',p).status_code,200)
        self.assertEqual(self.post(self.client,'activate',p).status_code,410)
    def test_transport(self):
        for code in (401,403,429,500,503,'cut','slow','redirect'):
            with self.assertRaises(Upstream) as err:ex.request(ex.SIM+'/'+str(code),timeout=.3)
            if isinstance(code,int):self.assertEqual(err.exception.status,code)
        with self.assertRaises(Rejected):ex.request(ex.SIM+'/large')
        self.assertFalse(ex.request(ex.SIM+'/empty/events','sim')['items'])
    def test_gateway(self):
        p=Profile.objects.create(system='erp',mode='sim',scope='pilot-erp')
        self.assertEqual(ex.pull(p),['new','new'])
        self.assertEqual(ex.pull(p),['duplicate','duplicate'])
        raw=ex.fetch(p,ex.config(p),None)[0][0]
        changed={**raw,'data':{**raw['data'],'purpose':'Другое'}}
        self.assertEqual(ex.persist(p,None,[changed,{}],None),['conflict','invalid'])
        self.assertEqual(ex.persist(p,None,[{**raw,'revision':3,'event_id':'e4'},{**raw,'revision':2,'event_id':'e5'}],None),['new','stale'])
        self.assertEqual(ex.persist(p,None,[{**changed,'revision':3,'event_id':'e6'}],None),['conflict'])
        with self.assertRaises(Rejected):ex.persist(p,None,[raw]*101,None)
        self.assertTrue(Incoming.objects.filter(status='Карантин').exists())
        self.assertFalse(Case.objects.exclude(id=self.c.id).exists())
    def test_restart_after_failed_page(self):
        p=Profile.objects.create(system='erp',mode='sim',scope='pilot-erp')
        cfg=ex.config(p)
        with patch('control.exchange.config',return_value={**cfg,'base':ex.SIM+'/broken'}),self.assertRaises(Upstream):ex.pull(p)
        p.refresh_from_db();self.assertEqual(p.cursor,'page-2')
        self.assertEqual(ex.pull(p),[]);self.assertIsNone(p.cursor)
        self.assertEqual(Incoming.objects.count(),2)
    def test_odata(self):
        p=Profile.objects.create(system='erp',mode='sim',scope='pilot-erp',mapping=dict(protocol='odata',entity='SampleSet',payload='Payload'))
        self.assertEqual(ex.pull(p),['new','new'])
    def test_payment_and_diadoc(self):
        with tempfile.TemporaryDirectory() as d,override_settings(MEDIA_ROOT=d):
            for system in ('uh','diadoc','do'):
                p=Profile.objects.create(system=system,mode='sim',scope='pilot-'+system)
                self.assertEqual(ex.pull(p),['new'])
                ex.confirm(self.s['treasury'],dict(id=Incoming.objects.get(profile=p).id,case=str(self.c.id),revision=self.c.revision))
                self.c.refresh_from_db()
            self.assertEqual(self.c.payment,'partial')
            process(self.c.files.get().pk)
            self.assertEqual(self.c.files.get().status,'clean')
    def test_outbox(self):
        self.conclude();self.act('bank','decide',decision='approve')
        with patch.dict(os.environ,FC_ACK_SIM='1'):ex.cycle();ex.cycle()
        self.assertEqual(Outgoing.objects.filter(status='Подтверждено').count(),1)
    def test_digest(self):
        a=self.s['expert'];c=self.client_as('expert')
        self.post(c,'preferences',{'digest':'off'})
        worker.digest(a.id)
        self.assertFalse(Notice.objects.filter(owner=a,digest=True).exists())
        self.assertTrue(Notice.objects.filter(owner=a,digest=False).exists())
        self.post(c,'preferences',{'digest':'weekly'})
        worker.digest(a.id);worker.digest(a.id)
        self.assertEqual(Notice.objects.filter(owner=a,digest=True).count(),1)
    def test_recovery(self):
        from django.core import mail
        with self.captureOnCommitCallbacks(execute=True):
            self.post(self.client,'recover',{'username':self.s['initiator'].user.email})
        token=mail.outbox[-1].body.split('/')[-1]
        p=dict(token=token,password=secrets.token_urlsafe(24))
        self.assertEqual(self.post(self.client,'activate',p).status_code,200)
        self.assertEqual(self.post(self.client,'activate',p).status_code,410)
    @override_settings(PUBLIC='http://127.0.0.1:3101')
    def test_oidc(self):
        from urllib.parse import urlparse
        import httpx
        with patch.dict(os.environ,FC_ISSUER='http://127.0.0.1:3190',FC_CLIENT='fincontrol'):
            self.s['initiator'].subject=ex.SIM+'|synthetic'
            self.s['initiator'].save()
            redirect=self.client.get('/api/oidc')
            response=httpx.get(redirect.url,trust_env=False)
            path='/api/oidc/callback?'+urlparse(response.headers['location']).query
            self.assertEqual(self.client.get(path).status_code,302)
            self.assertEqual(self.client.get('/api/me').json()['role'],'initiator')
            self.assertEqual(self.client.get(path).status_code,403)
            self.client.logout()
            self.s['initiator'].subject=None;self.s['initiator'].save()
            self.s['bank'].subject=ex.SIM+'|synthetic';self.s['bank'].save()
            redirect=self.client.get('/api/oidc')
            response=httpx.get(redirect.url,trust_env=False)
            self.assertEqual(self.client.get('/api/oidc/callback?'+urlparse(response.headers['location']).query).status_code,403)
    def test_hold(self):
        self.conclude()
        self.act('bank','decide',decision='approve')
        p=Profile.objects.create(system='erp',mode='sim',scope='pilot-erp')
        ex.pull(p)
        item=Incoming.objects.filter(profile=p).first()
        ex.confirm(self.s['treasury'],dict(id=item.id,case=str(self.c.id),revision=self.c.revision))
        self.c.refresh_from_db()
        self.assertEqual(self.c.stage,'hold')
        self.assertFalse(visible(self.s['bank']).exists())
        self.assertEqual(self.c.hold['previous']['decision']['decision'],'approve')
        self.act('treasury','reconcile')
        self.assertEqual(self.c.decision,'unknown')
        self.assertEqual(self.c.stage,'review')
    def test_filters(self):
        self.conclude()
        self.act('bank','decide',decision='approve')
        cl=self.client_as('treasury')
        target='/api/cases?group=approved&sort=party&date='+str(self.c.registry_on)
        self.assertEqual(cl.get(target).json()['total'],1)
        self.assertEqual(cl.get(target+'&stage=review').json()['total'],0)
        self.assertEqual(cl.get('/api/cases?q=инициатор').json()['total'],0)
        self.assertEqual(cl.get('/api/cases?q=Сотрудник').json()['total'],1)
        count=cl.get('/api/reports').json()['items']
        self.assertEqual([x['amount'] for x in count if x['key']=='high'],['99999'])
    def test_admin_assign(self):
        new=member('expert','more');self.pr.team.add(new)
        a=self.client_as('admin')
        self.assertEqual(self.post(a,'admin',dict(op='join',project=self.pr.pk,member=self.s['admin'].pk)).status_code,403)
        t=self.client_as('treasury')
        self.assertEqual(self.post(t,'reconcile',dict(op='assign',member=new.id,case=str(self.c.id),revision=self.c.revision)).status_code,200)
        self.assertFalse(visible(self.s['expert']).exists())
        self.assertTrue(Task.objects.filter(closed=None,owner=new).exists())
        self.assertEqual(self.post(a,'admin',dict(op='leave',project=self.pr.pk,member=new.id)).status_code,200)
        self.assertFalse(visible(new).exists())

    def test_operator_to_treasury(self):
        p=Profile.objects.create(system='erp',mode='sim',scope='pilot-erp')
        operator=self.client_as('operator')
        payload=dict(op='pull',profile=p.id)
        res=self.post(operator,'operator',payload)
        self.assertEqual(res.status_code,200)
        self.assertNotIn('Учебные компоненты',res.content.decode())
        self.assertEqual(self.post(operator,'reconcile',{}).status_code,403)
        self.assertEqual(self.post(self.client_as('bank'),'operator',{}).status_code,403)
        treasury=self.client_as('treasury')
        response=self.post(treasury,'reconcile',{})
        self.assertEqual(response.status_code,200)
        self.assertEqual(len(response.json()['items']),2)
        item=response.json()['items'][0]
        self.assertEqual(self.post(treasury,'reconcile',dict(op='confirm',id=item['id'],project=self.pr.pk,owner=self.s['initiator'].id)).status_code,200)
        self.assertEqual(Case.objects.get(source='pilot-erp').kopecks,95000001)
        self.assertEqual(self.post(operator,'operator',payload).json()['result'],['duplicate','duplicate'])
        self.assertEqual(Case.objects.count(),2)

    def test_draft_and_no_route(self):
        c=create(self.s['initiator'],{**self.data,'draft':True})
        self.assertFalse(visible(self.s['expert']).filter(pk=c.id).exists())
        self.c=c
        self.act('initiator','edit',amount='360.12',party='Новый',purpose='Поставка',planned_on='2027-01-21')
        self.assertEqual(self.c.kopecks,36012)
        self.act('initiator','submit')
        self.assertEqual(self.c.stage,'review')
        self.pr.routes.pop('bank')
        self.pr.save()
        c=create(self.s['initiator'],self.data)
        self.assertEqual(c.stage,'routing')
        self.assertFalse(visible(self.s['expert']).filter(pk=c.id).exists())
        self.assertEqual(c.tasks.get().owner,self.s['treasury'])

    def test_lost_update_and_receipt(self):
        c=self.client_as('expert')
        path=f'cases/{self.c.id}/commands'
        p=dict(action='ask',text='Уточните',target='pm',revision=1)
        res=self.post(c,path,p,HTTP_IDEMPOTENCY_KEY='one')
        self.assertEqual(res.status_code,200)
        self.assertEqual(res.json(),self.post(c,path,p,HTTP_IDEMPOTENCY_KEY='one').json())
        self.assertEqual(self.post(c,path,{**p,'text':'Иначе'},HTTP_IDEMPOTENCY_KEY='one').status_code,409)
        self.assertEqual(self.post(c,path,p,HTTP_IDEMPOTENCY_KEY='two').status_code,409)
        self.assertEqual(self.c.questions.count(),1)

    def test_malware_and_unavailable(self):
        with tempfile.TemporaryDirectory() as d,override_settings(MEDIA_ROOT=d):
            c=self.client_as('initiator')
            path=f'/api/cases/{self.c.id}/upload'
            res=c.post(path,dict(revision=1,file=SimpleUploadedFile('file.txt',b'hello')))
            pk=res.json()['id']
            with patch('control.documents.scan',side_effect=OSError()),self.assertRaises(OSError):process(pk)
            self.assertEqual(Material.objects.get(id=pk).status,'quarantine')
            with patch('control.documents.scan',return_value='blocked'):process(pk)
            self.assertEqual(c.get('/api/files/'+str(pk)).status_code,404)
            large=SimpleUploadedFile('large.txt',b'0'*(10*1024*1024+1))
            self.assertEqual(c.post(path,dict(revision=2,file=large)).status_code,413)
    def test_login_limit_and_all(self):
        from .security import rate
        for i in range(8):rate('key')
        with self.assertRaises(Error):rate('key')
        first,second=self.client_as('initiator'),self.client_as('initiator')
        self.post(first,'logout',{'all':True})
        self.assertEqual(second.get('/api/me').status_code,401)

    def test_xml_version(self):
        from .documents import inspect
        inspect('УПД.xml','<Файл/>'.encode())
        for data in (b'<!DOCTYPE test><test/>',b'<svg/>',b'<html/>',b'<x>'):
            with self.assertRaises(Error):inspect('УПД.xml',data)
