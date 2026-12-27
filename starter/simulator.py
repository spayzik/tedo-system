"""Isolated test HTTP service. Never deploy behind a public proxy."""
import os,json,time,sys,secrets,base64,hashlib
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlparse,parse_qs,urlencode
from pathlib import Path
from threading import Lock
from cryptography.hazmat.primitives.asymmetric import rsa
import jwt
base=Path(__file__).resolve().parents[1]/'contracts'
codes={}
key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
acks=set()
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def emit(self,value,status=200,extra=None):
        data=value if isinstance(value,bytes) else json.dumps(value).encode()
        self.send_response(status)
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Content-Type','application/octet-stream' if isinstance(value,bytes) else 'application/json')
        for k,v in (extra or {}).items():self.send_header(k,v)
        self.end_headers()
        try:self.wfile.write(data)
        except OSError:pass
    def do_GET(self):
        u=urlparse(self.path);q=dict((k,v[0]) for k,v in parse_qs(u.query).items())
        s=u.path.strip('/').split('/')[0]
        if s in ['401','403','429','500','503']:return self.emit({},int(s),{'Retry-After':'1'})
        if s=='slow':time.sleep(3);return self.emit({})
        if s=='cut':self.send_response(200);self.send_header('Content-Length','999');self.end_headers();self.wfile.write(b'{');return
        if s=='large':return self.emit(b'0'*5000000)
        if s=='redirect':return self.emit({},302,{'Location':'/erp/events'})
        if s=='jwks':return self.emit({'keys':[{**json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key())),'kid':'test'}]})
        if s=='authorize':
            if q.get('redirect_uri')!=os.getenv('TEST_REDIRECT','http://127.0.0.1:3101/api/oidc/callback'):return self.emit({},400)
            code=secrets.token_urlsafe(24);codes[code]=q
            return self.emit({},302,{'Location':q['redirect_uri']+'?'+urlencode({'code':code,'state':q['state']})})
        if not self.headers.get('Authorization','').startswith('Bearer '):return self.emit({},401)
        if u.path.endswith('/$metadata'):return self.emit(b'<Schema><EntityType Name="Sample"><Property Name="Payload" Type="Edm.String"/></EntityType><EntityContainer><EntitySet Name="SampleSet" EntityType="Demo.Sample"/></EntityContainer></Schema>')
        if u.path.endswith('/SampleSet'):
            rows=json.loads((base/'erp.json').read_text())['items']
            return self.emit({'value':[{'Payload':json.dumps(r)} for r in rows[int(q.get('$skip',0)):]]})
        if s=='empty' or (s!='broken' and q.get('cursor')=='page-2'):return self.emit({'items':[],'next_cursor':None})
        if s=='broken':
            if q.get('cursor'):return self.emit({},503)
            s='erp'
        if s in ['erp','uh','do','erp_uh']:return self.emit(json.loads((base/(('erp' if s=='erp_uh' else s)+'.json')).read_text()))
        if u.path.endswith('GetMyOrganizations'):return self.emit({'Organizations':[{'OrgId':'org-aq','Boxes':[{'BoxId':'box-aq'}]}]})
        if u.path.endswith('GetDocuments'):return self.emit({'Documents':[{'MessageId':'msg1','EntityId':'doc1','FileName':'УПД.txt','DocflowStatus':{'PrimaryStatus':{'StatusText':'Ожидает обработки'}},'IndexKey':'1'}]})
        if u.path.endswith('GetEntityContent') and q==dict(boxId='box-aq',messageId='msg1',entityId='doc1'):return self.emit('Тестовый УПД без подписи'.encode())
        return self.emit({},404)
    def do_POST(self):
        data=self.rfile.read(int(self.headers['Content-Length']))
        if self.path.endswith('/results'):
            eid=json.loads(data)['event_id'];acks.add(eid);return self.emit({'ack':eid})
        q={k:v[0] for k,v in parse_qs(data.decode()).items()}
        if self.path.endswith('/connect/token') and q.get('refresh_token')=='simulated':
            return self.emit(dict(access_token='sim',expires_in=3600,token_type='Bearer',refresh_token='simulated'))
        if self.path=='/token':
            x=codes.pop(q.get('code'),None)
            if x and x['code_challenge']==base64.urlsafe_b64encode(hashlib.sha256(q['code_verifier'].encode()).digest()).decode().strip('='):
                claims=dict(sub='synthetic',org='aq',nonce=x['nonce'],iss=os.getenv('TEST_ISSUER','http://127.0.0.1:3190'),aud=x['client_id'],iat=int(time.time()),exp=int(time.time()+60),amr=['pwd','otp'])
                return self.emit(dict(id_token=jwt.encode(claims,key,algorithm='RS256',headers={'kid':'test'})))
        self.emit({},401)
if __name__=='__main__':ThreadingHTTPServer((os.getenv('SIM_BIND','127.0.0.1'),3190),Handler).serve_forever()
