import os,secrets,base64,hashlib,time
from urllib.parse import urlencode
import jwt
from django.contrib.auth import login
from django.conf import settings
from django.http import HttpResponseRedirect,HttpResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from .exchange import request
from .security import bind
from .models import Member
from .workflow import active
from .service import require

def config():
    issuer=os.getenv('FC_ISSUER','')
    if not issuer.startswith('https://') and not (settings.ENV in ('dev','test') and issuer=='http://127.0.0.1:3190'):return None
    return (issuer,os.environ['FC_CLIENT'],settings.PUBLIC+'/api/oidc/callback')
@never_cache
@require_GET
def start(r):
    if not config():return HttpResponse('Корпоративный вход не настроен',status=404)
    issuer,client,redirect=config()
    random=lambda:secrets.token_urlsafe(40)
    v=random()
    r.session['oidc']=s=dict(nonce=random(),state=random(),verifier=v,expires=time.time()+300)
    challenge=base64.urlsafe_b64encode(hashlib.sha256(v.encode()).digest()).decode().strip('=')
    return HttpResponseRedirect(issuer+os.getenv('FC_AUTHORIZE_PATH','/authorize')+'?'+urlencode(dict(response_type='code',scope='openid',client_id=client,redirect_uri=redirect,nonce=s['nonce'],state=s['state'],code_challenge=challenge,code_challenge_method='S256')))
@never_cache
@require_GET
def callback(r):
    try:
        s=r.session.pop('oidc')
        require(s['expires']>=time.time() and secrets.compare_digest(r.GET['state'],s['state']))
        issuer,client,redirect=config()
        result=request(issuer+os.getenv('FC_TOKEN_PATH','/token'),data=dict(client_id=client,client_secret=os.getenv('FC_CLIENT_SECRET',''),code_verifier=s['verifier'],grant_type='authorization_code',code=r.GET['code'],redirect_uri=redirect))
        raw=result['id_token']
        kid=jwt.get_unverified_header(raw)['kid']
        keys=request(issuer+os.getenv('FC_JWKS_PATH','/jwks'))['keys']
        public=jwt.PyJWK.from_dict(next(x for x in keys if x['kid']==kid and x['kty']=='RSA'))
        claims=jwt.decode(raw,public.key,algorithms=['RS256'],issuer=issuer,audience=client,options={'require':['exp','iat','sub','aud','iss','nonce']})
        require(secrets.compare_digest(s['nonce'],claims['nonce']) and claims.get('azp',client)==client)
        m=Member.objects.get(subject=issuer+'|'+claims['sub'],org=claims['org'])
        require(active(m) and (m.role in ('initiator','pm','observer') or set(claims.get('amr',[]))&{'mfa','otp','hwk'}))
        login(r,m.user);bind(r,m)
        return HttpResponseRedirect('/')
    except Exception:return HttpResponse('Не удалось подтвердить организацию или вход. Повторите вход с главной страницы.',status=403)
