"""One-time product owner onboarding through a local management command."""
import json,os,sys,pyotp
from pathlib import Path
from getpass import getpass
from django.core.management.base import BaseCommand,CommandError
from django.contrib.auth.models import User
from django.db import transaction
from django.core.validators import validate_email
from control.models import Organization,Member,Profile,Audit
from control.security import seal
from control.exchange import validate,config
class Command(BaseCommand):
    def add_arguments(self, parser):
        parser.add_argument('--profiles',type=Path)
        parser.add_argument('--admin')
        parser.add_argument('--bind',nargs=3,metavar=('LOGIN','ORG','SUB'))
    @transaction.atomic
    def handle(self,admin=None,profiles=None,bind=None,**opts):
        if admin:
            validate_email(admin)
            if Member.objects.filter(role='admin',active=True).exists() or not sys.stdout.isatty():raise CommandError('Нужен личный терминал и база без администратора')
            pw=getpass('Новый пароль администратора (от 16 символов): ')
            if len(pw)<16 or pw!=getpass('Повторите пароль: '):raise CommandError('Проверьте пароль')
            secret=pyotp.random_base32()
            self.stdout.write('Введите ключ в личное приложение TOTP: '+secret)
            if not pyotp.TOTP(secret).verify(getpass('Одноразовый код: ')):raise CommandError('Код не принят')
            m=Member.objects.create(user=User.objects.create_user(admin,email=admin,password=pw,first_name='Администратор доступа'),active=True,role='admin',org='aq',otp=seal(secret))
            Audit.objects.create(actor='Установка',action='Первичный администратор № '+str(m.pk))
        if profiles:
            for entry in json.loads(profiles.read_text(encoding='utf-8')):
                if entry['system'] not in ('erp','uh','erp_uh','do','diadoc') or not Organization.objects.filter(pk=entry['org'],kind='aq',active=True).exists():raise CommandError('Система или организация недоступна')
                mode=entry.get('mode','off')
                if mode not in ('off','sim','live') or (mode=='sim' and not entry['scope'].startswith('pilot-')):raise CommandError('Режим недоступен')
                profile=Profile.objects.create(system=entry['system'],org=entry['org'],scope=entry['scope'],mapping=validate(entry.get('mapping',{})),mode=mode,status={'off':'Отключено','sim':'Симулятор','live':'Ожидает проверки'}[mode])
                if mode!='off':config(profile)
                Audit.objects.create(actor='Установка',action='Создан профиль '+profile.scope)
        if bind:
            login,org,sub=bind
            m=Member.objects.select_for_update().get(user__username=login,org=org,active=True)
            m.subject=os.environ['FC_ISSUER']+'|'+sub
            m.epoch+=1;m.save()
            Audit.objects.create(actor='Установка',action='Привязка OIDC № '+str(m.pk))
