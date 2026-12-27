"""Private, local console. Never redirect output to a shared log."""
import argparse,json,os,base64,time,hmac,hashlib,struct,sys
from pathlib import Path
p=argparse.ArgumentParser()
p.add_argument('login',help='Например initiator, expert или bank')
p.add_argument('--otp',action='store_true',help='Показать только одноразовый код')
p.add_argument('--keys',default=os.getenv('FC_KEYS','/app/keys/accounts.json'))
a=p.parse_args()
if not sys.stdout.isatty():sys.exit('Используйте личный интерактивный терминал')
path=Path(a.keys)
if path.stat().st_mode & 0o077:sys.exit('Ограничьте доступ к файлу ключей до 0600')
items=json.loads(path.read_text())
if a.login not in items:sys.exit('Логины: '+', '.join(items))
item=items[a.login]
if not a.otp:print('Логин',a.login,'\nПароль',item['password'])
if item['otp']:
    now=int(time.time())
    b=hmac.new(base64.b32decode(item['otp']),struct.pack('>Q',now//30),hashlib.sha1).digest()
    o=b[-1]&15
    print('Код %06d · осталось %d с'%((int.from_bytes(b[o:o+4],'big')&0x7fffffff)%1000000,30-now%30))
