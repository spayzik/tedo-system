import os,secrets,json,pyotp
from datetime import timedelta
from pathlib import Path
from django.core.management.base import BaseCommand,CommandError
from django.db import transaction
from django.contrib.auth.models import User
from django.utils import timezone
from django.conf import settings
from control.models import ALL,Member,Project,Profile
from control.security import seal
from control.registry import create
from control.service import command,CHECKS

names=['Анна Белова','Денис Крылов','Мария Соколова','Илья Власов','Павел Орлов','Нина Лебедева','Ольга Морозова','Лев Волков','Олег Миронов']
parties=['Вектор Системы','Север Электро','Контур-Сервис','Технопарк','Альфа Компоненты','Логистика Плюс','Линия связи','Сфера Инжиниринг','Промресурс','Электронные модули','Меридиан','Спектр','Балтика Трейд','Микрон-Сервис','Регион Транс','Северо-Западный центр проектирования вычислительной техники и комплектующих','Полюс','Квант','Элемент','Орион']
class Command(BaseCommand):
    @transaction.atomic
    def handle(self,**kw):
        if settings.ENV=='production' or os.getenv('FC_ALLOW_SEED')!='1' or User.objects.exists():raise CommandError('Только для пустой учебной базы')
        creds={}
        today=timezone.localdate()
        for suffix,project in [('', 'Серверные платформы'),('_2','Системы хранения')]:
            team={}
            for i,(r,o) in enumerate(ALL.items()):
                if suffix and r in ['admin','operator','treasury']:
                    team[r]=Member.objects.get(role=r)
                    continue
                login=r+suffix
                otp=pyotp.random_base32() if r not in ['initiator','pm','observer'] else ''
                pw=secrets.token_urlsafe(18)
                creds[login]=dict(password=pw,otp=otp,role=r)
                u=User.objects.create_user(login,password=pw,first_name=names[i] if not suffix else names[i].split()[0]+' Зайцев',email=login+'@pilot.invalid')
                team[r]=Member.objects.create(user=u,org=o,role=r,active=True,otp=seal(otp) if otp else '',export=r=='treasury',override=r=='bank' and not suffix)
            pr=Project.objects.create(name=project,routes={r:m.id for r,m in team.items() if r not in ('operator','admin','initiator')})
            pr.team.set(team.values())
            for i,party in reversed(list(enumerate(parties if not suffix else ['Закрытый проект']))):
                x=create(team['initiator'],dict(party=party,amount=['1620000','950000.01','412500','7352000','198000','3600000','284520.45','907100','120000','2430000','1840000','620090','489000','1185000','38200','98500000000.09','81000','350000','127000','189100'][i],project=pr.pk,planned_on=str(today+timedelta(days=i%5+1)),registry_on=str(today-timedelta(days=i//9)),purpose='Поставка модулей памяти по заказу клиента',urgent=i in (0,3,7),department='Отдел закупок' if i%2==0 else 'Производство',category='Комплектующие',payer='Аквариус',order=f'ЗП-{710+i}',customer=f'ЗК-{925+i}',contract=f'Д-{601+i}/26',invoice=f'СЧ-{142+i}',lines=[dict(item='Модули памяти',volume='600',need='300' if i%2==0 else '600',reserve='40',unit='шт')]))
                def do(role,action,text,**rest):
                    nonlocal x
                    x=command(team[role].user,x.pk,dict(action=action,revision=x.revision,text=text,**rest))
                if i in (0,7,9,13):
                    do('expert','ask','Чем обоснована закупка дополнительных 300 модулей?' if i==0 else 'Уточните срок поставки и приложите спецификацию.',target='initiator',direction='need')
                    if i==9:do('pm','answer','Прилагаемое обоснование согласовано с производством.',question=x.questions.get().id)
                if i not in (0,3,7,9,11,13,15,17):
                    checks={k:dict(result='clear') for k in CHECKS}
                    if i%2==0: checks['need']=dict(result='risk',basis='600 шт. при потребности 300 шт.',reason='Закупка сверх потребности',severity='high',recommend='Уточнить объём второй партии')
                    do('expert','conclude','Есть превышение потребности. Рекомендуем разделить поставку.' if i%2==0 else 'Параметры соответствуют заказу. Риски не выявлены.',checks=checks)
                    if i in (2,8,12,16,18):
                        do('bank','decide','Требуется подтверждение объёма закупки.',decision='reject')
                        if i!=2:
                            do('initiator','appeal','Дополнительная партия требуется для резерва.')
                            if i!=8:do('director','resolve','Поддерживаю пересмотр с учётом резерва.')
                            if i==16:do('bank','decide','Нет спецификации на резерв.',decision='reject')
                            if i==18:do('bank','ask','Подтвердите остаточный риск.',target='expert')
                    elif i==6:do('bank','decide','Ожидаем акт сверки.',decision='defer',return_on=str(today+timedelta(days=3)))
                    elif i not in (1,10):do('bank','decide','Согласовано в рамках договора.',decision='approve')
        for s in ('erp','uh','erp_uh','do','diadoc'):
            Profile.objects.create(system=s,scope='pilot-'+s,mode='sim',status='Симулятор')
        with open(os.open(os.environ['FC_KEYS'],os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w') as f:json.dump(creds,f)
