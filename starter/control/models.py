import uuid
from django.conf import settings
from django.db import models as m
ROLES={'initiator':'aq','pm':'aq','expert':'tedo','bank':'sber','director':'aq','observer':'aq'}
USER=settings.AUTH_USER_MODEL
class Member(m.Model):
    export=m.BooleanField(default=False)
    override=m.BooleanField(default=False)
    otp=m.TextField(blank=True)
    last_otp=m.BigIntegerField(default=0)
    epoch=m.PositiveIntegerField(default=0)
    preferences=m.JSONField(default=dict)
    subject=m.CharField(max_length=255,unique=True,null=True)
    last_digest=m.DateTimeField(null=True)
    user=m.OneToOneField(USER,on_delete=m.PROTECT)
    org=m.CharField(max_length=32)
    role=m.CharField(max_length=24)
    active=m.BooleanField(default=False)

class Case(m.Model):
    project=m.ForeignKey("Project",null=True,on_delete=m.PROTECT)
    registry_on=m.DateField(null=True,db_index=True)
    source=m.CharField(max_length=100,default="Ручной ввод")
    params=m.JSONField(default=dict)
    priority=m.CharField(max_length=32,default='Обычный')
    draft=m.JSONField(default=dict)
    publication=m.JSONField(default=dict)
    formal=m.JSONField(default=dict)
    tedo=m.CharField(max_length=24,default="review")
    bank=m.CharField(max_length=24,default="unknown")
    due_back=m.DateField(null=True)
    paid_on=m.DateField(null=True)
    completed=m.DateTimeField(null=True)
    hold=m.JSONField(default=dict)
    id=m.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    number=m.CharField(max_length=64,unique=True)
    party=m.CharField(max_length=255)
    kopecks=m.PositiveBigIntegerField()
    purpose=m.TextField()
    planned_on=m.DateField()
    created=m.DateTimeField(auto_now_add=True)
    revision=m.PositiveIntegerField(default=1)
    stage=m.CharField(max_length=24,default='review')
    risk=m.CharField(max_length=24,default='unknown')
    decision=m.CharField(max_length=24,default='unknown')
    payment=m.CharField(max_length=24,default='unknown')
    appealed=m.BooleanField(default=False)
    class Meta:
        constraints=[m.CheckConstraint(condition=m.Q(kopecks__gt=0),name='positive_amount')]

class Assignment(m.Model):
    case=m.ForeignKey(Case,on_delete=m.PROTECT,related_name='assignments')
    member=m.ForeignKey(Member,on_delete=m.PROTECT)
    role=m.CharField(max_length=24)
    class Meta:
        unique_together=(('case','role'),('case','member'))

class Question(m.Model):
    direction=m.CharField(max_length=32,blank=True)
    file=m.ForeignKey("Material",null=True,on_delete=m.PROTECT)
    due=m.DateTimeField(null=True)
    case=m.ForeignKey(Case,on_delete=m.PROTECT,related_name='questions')
    sender=m.ForeignKey(Member,on_delete=m.PROTECT,related_name='+')
    target=m.ForeignKey(Member,on_delete=m.PROTECT,related_name='+')
    body=m.TextField()
    answer=m.TextField(blank=True)
    respondent=m.ForeignKey(Member,on_delete=m.PROTECT,null=True,related_name='+')
    opened=m.DateTimeField(auto_now_add=True)
    answered=m.DateTimeField(null=True)

class Event(m.Model):
    author=m.CharField(max_length=180,default="")
    private=m.BooleanField(default=False)
    case=m.ForeignKey(Case,on_delete=m.PROTECT,related_name='events')
    actor=m.ForeignKey(Member,on_delete=m.PROTECT)
    role=m.CharField(max_length=24)
    org=m.CharField(max_length=32)
    revision=m.PositiveIntegerField()
    action=m.CharField(max_length=32)
    text=m.TextField()
    details=m.JSONField(default=dict)
    created=m.DateTimeField(auto_now_add=True)
    class Meta:
        unique_together=(('case','revision'),)
        ordering=['revision']


ALL = {**ROLES, 'treasury':'aq','admin':'aq','operator':'aq'}
class Organization(m.Model):
    code=m.CharField(primary_key=True,max_length=32)
    title=m.CharField(max_length=180)
    kind=m.CharField(max_length=32)
    active=m.BooleanField(default=True)

class Project(m.Model):
    name=m.CharField(max_length=128,unique=True)
    org=m.CharField(max_length=32,default='aq')
    team=m.ManyToManyField(Member,related_name='projects')
    routes=m.JSONField(default=dict)
    active=m.BooleanField(default=True)

class Delegation(m.Model):
    project=m.ForeignKey(Project,on_delete=m.PROTECT)
    principal=m.ForeignKey(Member,on_delete=m.PROTECT,related_name='replacements')
    deputy=m.ForeignKey(Member,on_delete=m.PROTECT)
    start=m.DateField()
    end=m.DateField()

class Sequence(m.Model):
    name=m.CharField(max_length=64,primary_key=True)
    value=m.IntegerField(default=0)

class Task(m.Model):
    case=m.ForeignKey(Case,on_delete=m.PROTECT,related_name='tasks')
    owner=m.ForeignKey(Member,on_delete=m.PROTECT)
    reason=m.CharField(max_length=128)
    assigned=m.DateTimeField(auto_now_add=True)
    due=m.DateTimeField()
    closed=m.DateTimeField(null=True)
    reminder=m.IntegerField(default=0)
    question=m.ForeignKey(Question,null=True,on_delete=m.PROTECT)

class Notice(m.Model):
    owner=m.ForeignKey(Member,on_delete=m.PROTECT)
    case=m.ForeignKey(Case,on_delete=m.PROTECT)
    reason=m.CharField(max_length=200)
    created=m.DateTimeField(auto_now_add=True)
    seen=m.BooleanField(default=False)
    sent=m.BooleanField(default=False)
    digest=m.BooleanField(default=False)
    attempts=m.IntegerField(default=0)
    retry=m.DateTimeField(null=True)

class Material(m.Model):
    case=m.ForeignKey(Case,on_delete=m.PROTECT,related_name='files')
    owner=m.ForeignKey(Member,on_delete=m.PROTECT)
    name=m.CharField(max_length=180)
    version=m.PositiveIntegerField()
    blob=m.FileField(upload_to='blobs/')
    size=m.PositiveIntegerField()
    digest=m.CharField(max_length=64)
    status=m.CharField(max_length=24,default='quarantine')
    public=m.BooleanField(default=False)
    created=m.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[m.UniqueConstraint(fields=['case','name','version'],name='file_sequence')]

class Appeal(m.Model):
    case=m.OneToOneField(Case,on_delete=m.PROTECT)
    event=m.OneToOneField(Event,on_delete=m.PROTECT)

class Receipt(m.Model):
    owner=m.ForeignKey(Member,on_delete=m.PROTECT)
    key=m.CharField(max_length=80)
    fingerprint=m.CharField(max_length=64)
    result=m.JSONField()
    class Meta:
        constraints=[m.UniqueConstraint(fields=['owner','key'],name='once_request')]

class Audit(m.Model):
    created=m.DateTimeField(auto_now_add=True)
    actor=m.CharField(max_length=160)
    action=m.CharField(max_length=250)

class Invite(m.Model):
    member=m.ForeignKey(Member,on_delete=m.PROTECT)
    digest=m.CharField(max_length=64,unique=True)
    expires=m.DateTimeField()
    kind=m.CharField(max_length=20)

class Attempt(m.Model):
    key=m.CharField(max_length=64,primary_key=True)
    count=m.PositiveIntegerField(default=0)
    start=m.DateTimeField()

class Policy(m.Model):
    days=m.PositiveSmallIntegerField(default=2)
    holidays=m.JSONField(default=list)
    zone=m.CharField(max_length=64,default='Europe/Moscow')
    weekend=m.JSONField(default=list)

class Profile(m.Model):
    system=m.CharField(max_length=32)
    scope=m.CharField(max_length=64,unique=True)
    org=m.CharField(max_length=32,default='aq')
    mode=m.CharField(max_length=20,default='off')
    status=m.CharField(max_length=100,default='Отключено')
    mapping=m.JSONField(default=dict)
    cursor=m.CharField(max_length=512,null=True)
    metadata=m.JSONField(default=dict)
    scheduled=m.BooleanField(default=False)
    last=m.DateTimeField(null=True)

class Incoming(m.Model):
    profile=m.ForeignKey(Profile,on_delete=m.PROTECT)
    eid=m.CharField(max_length=200)
    stream=m.CharField(max_length=640)
    version=m.BigIntegerField()
    payload=m.JSONField()
    checksum=m.CharField(max_length=64)
    status=m.CharField(max_length=80)
    created=m.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[m.UniqueConstraint(fields=['profile','eid'],name='inbound_once')]

class Mapping(m.Model):
    profile=m.ForeignKey(Profile,related_name='links',on_delete=m.PROTECT)
    external=m.CharField(max_length=200)
    case=m.ForeignKey(Case,on_delete=m.PROTECT)
    author=m.ForeignKey(Member,on_delete=m.PROTECT)
    class Meta:
        constraints=[m.UniqueConstraint(fields=['profile','external'],name='link_once')]

class Outgoing(m.Model):
    event=m.OneToOneField(Event,on_delete=m.PROTECT)
    status=m.CharField(max_length=100,default='Отключено')
    attempts=m.PositiveSmallIntegerField(default=0)
    retry=m.DateTimeField(null=True)
