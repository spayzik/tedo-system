from django.core.management.base import BaseCommand, CommandError
from django.contrib.auth.models import User
from django.db import transaction
from django.conf import settings
from django.utils import timezone
from control.models import Case,Assignment,Project,Member
import os,json,secrets
class Command(BaseCommand):
    @transaction.atomic
    def handle(self,**kwargs):
        if settings.ENV!='dev' or os.environ.get('PGDATABASE')!='fc_bench' or Case.objects.exists():raise CommandError('Нужна отдельная пустая база fc_bench')
        keys={}
        pr=Project.objects.create(name='Испытания')
        people=[]
        for i in range(20):
            k=f'bench{i}';pw=secrets.token_urlsafe(24);keys[k]=pw
            a=Member.objects.create(user=User.objects.create_user(k,password=pw,first_name='Испытатель '+str(i)),active=True,org='aq',role='initiator')
            people.append(a)
        pr.team.set(people)
        for start in range(0,10000,500):
            cs=Case.objects.bulk_create([Case(number=f'Н-{i:05}',party='Партнёр '+str(i%235),purpose='Тест',kopecks=i*73+1,planned_on=timezone.localdate(),registry_on=timezone.localdate(),project=pr) for i in range(start,start+500)])
            Assignment.objects.bulk_create([Assignment(member=people[j%20],role='initiator',case=c) for j,c in enumerate(cs)])
        with open(os.open(os.environ['FC_KEYS'],os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600),'w') as f:json.dump(keys,f)
