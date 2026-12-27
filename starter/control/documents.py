import os,hashlib,socket,struct,uuid
from pathlib import Path
from io import BytesIO
from django.core.files.base import ContentFile
from django.http import FileResponse
from django.db import transaction
from django.utils import timezone
from .service import require,visible,clean,Error
from .security import who
from .workflow import log
from .registry import materials
from .models import Material,Audit,Case
MAX=10*1024*1024
def inspect(name,data):
    require(0<len(data)<=MAX,'Файл пуст или больше 10 МБ',413)
    require(Path(name).name==name and '\\' not in name and not any(ord(ch)<32 for ch in name),'Проверьте имя файла',422)
    ext=Path(name).suffix.lower()
    try:
        if ext=='.txt':
            text=data.decode('utf-8-sig')
            require('\x00' not in text,'Ожидается текст UTF-8',422)
        elif ext=='.xml':
            from defusedxml.ElementTree import fromstring
            import re
            require(not re.search(rb'<\?(?!xml(?:\s|\?>))',data,re.I),'Инструкции XML запрещены',422)
            root=fromstring(data,forbid_dtd=True,forbid_entities=True,forbid_external=True)
            require(all(x.tag.split('}')[-1].lower() not in ('script','svg','html','stylesheet','include','import') for x in root.iter()),'Допустим только XML с данными',422)
        elif ext=='.pdf':
            require(data.startswith(b'%PDF-') and b'%%EOF' in data[-2048:] and not any(x in data for x in [b'/JavaScript',b'/Launch',b'/EmbeddedFile',b'/OpenAction',b'/JS',b'/Encrypt']),'Недопустимый PDF',422)
        elif ext in ('.jpg','.jpeg','.png'):
            from PIL import Image
            with Image.open(BytesIO(data),formats=['JPEG','PNG']) as img:
                require(img.format==('PNG' if ext=='.png' else 'JPEG') and img.width*img.height<40000000,'Проверьте формат изображения',422)
                img.verify()
        else: raise Error('Допустимы PDF, PNG, JPEG и TXT')
    except (OSError,SyntaxError,ValueError):raise Error('Не удалось проверить формат файла')
def put(c,m,name,data):
    name=clean(name,180)
    inspect(name,data)
    f=Material.objects.create(case=c,owner=m,name=name,version=c.files.filter(name=name).count()+1,blob=ContentFile(data,name=uuid.uuid4().hex),size=len(data),digest=hashlib.sha256(data).hexdigest())
    c.revision+=1
    c.save()
    log(c,m,'file',name+' · версия '+str(f.version),{'file':f.id},True)
    return f
@transaction.atomic
def upload(r,pk):
    m=who(r)
    require(m.role in ('initiator','pm','expert'))
    c=visible(m).select_for_update(of=('self',)).filter(pk=pk,stage__in=['review','draft']).first()
    require(c,'Нет доступа к материалам',404)
    require(str(c.revision)==r.POST.get('revision'),'Обновите карточку',409)
    f=r.FILES.get('file')
    require(f and f.size<=MAX,'Максимальный размер 10 МБ',413)
    return {'id':put(c,m,f.name,f.read()).pk}
def download(r,pk):
    m=who(r)
    c=visible(m).filter(files__id=pk).first()
    require(c and m.role!='observer','Документ недоступен',404)
    f=materials(c,m).filter(pk=pk,status='clean').first()
    require(f,'Документ недоступен',404)
    with f.blob.open('rb') as file: data=file.read(MAX+1)
    require(hashlib.sha256(data).hexdigest()==f.digest,'Не пройдена проверка целостности',409)
    Audit.objects.create(actor=m.user.username,action='Скачивание документа № '+str(pk))
    return FileResponse(BytesIO(data),as_attachment=True,filename=f.name,content_type='application/octet-stream')
def scan(data):
    with socket.create_connection((os.getenv('FC_AV','127.0.0.1'),3310),timeout=10) as s:
        s.sendall(b'zINSTREAM\0')
        for i in range(0,len(data),65536):
            block=data[i:i+65536]
            s.sendall(struct.pack('!I',len(block))+block)
        s.sendall(b'\0'*4)
        res=s.recv(4096).strip(b'\x00\n')
        if res==b'stream: OK':return 'clean'
        if res.endswith(b'FOUND'):return 'blocked'
        return 'quarantine'
@transaction.atomic
def process(pk):
    f=Material.objects.select_for_update(skip_locked=True).filter(id=pk,status='quarantine').first()
    if not f:return
    with f.blob.open('rb') as src: data=src.read(MAX+1)
    f.status=scan(data) if hashlib.sha256(data).hexdigest()==f.digest else 'blocked'
    f.save(update_fields=['status'])
    if f.status!='quarantine':
        Audit.objects.create(actor='Антивирус',action=f'Файл № {pk} · '+('Проверен' if f.status=='clean' else 'Заблокирован'))
