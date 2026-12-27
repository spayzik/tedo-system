import json
from pathlib import Path
root=Path(__file__).resolve().parents[1]
def write(name,obj): (root/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n')
def obj(props,required=()):
    return {'type':'object','properties':props,'required':list(required)}
string={'type':'string'}
number={'type':'integer','minimum':1}
uid={'type':'string','format':'uuid'}
def enum(s):return {'type':'string','enum':s.split()}
def fields(names,optional=''):
    x=obj({k:string for k in (names+' '+optional).split()},names.split())
    x['additionalProperties']=False
    return x
data={'request':fields('number party_id party_name initiator_id purpose planned_on registry_on amount currency','contract invoice department category order customer payer priority'),'payment':fields('status','paid_on'),'document':fields('doc_id version title','content approval contract'),'context':fields('item_id unit volume need as_of','reserve order item stock')}
data['payment']['properties']['status']=enum('unknown unpaid partial paid cancelled')
data['request']['properties']['currency']={'const':'RUB'}
data['request']['properties']['amount']={'type':'string','pattern':r'^[0-9]{1,14}(?:\.[0-9]{1,2})?$'}
event={'oneOf':[]}
for k,v in data.items():
    props=dict(event_id=string,request_id=string,kind={'const':k},revision=number,data=v)
    event['oneOf'].append({**obj(props,props),'additionalProperties':False})
page=obj({'items':{'type':'array','maxItems':100,'items':event},'next_cursor':{'type':['string','null']}},['items','next_cursor'])
write('contracts/page.schema.json',{'$schema':'https://json-schema.org/draft/2020-12/schema',**page})
def response(schema):
    return {'description':'Успешно','content':{'application/json':{'schema':schema}}}
def param(n,s=string,where='query',required=False):return {'name':n,'in':where,'schema':s,'required':required}
def body(schema,kind='application/json'):return {'required':True,'content':{kind:{'schema':schema}}}
def base(name):return {'openapi':'3.1.0','info':dict(title=name,version='1.0.0'),'paths':{}}
doc=base('Проект шлюза обмена · 1С')
doc['components']={'securitySchemes':{'token':{'type':'http','scheme':'bearer'}}}
doc['paths']['/events']={'get':{'security':[{'token':[]}],'summary':'Прочитать страницу событий','parameters':[param('limit',{'type':'integer','minimum':1,'maximum':100}),param('cursor')],'responses':{'200':{**response(page),'content':{'application/json':{'schema':page,'example':json.loads((root/'contracts/erp.json').read_text())}}},'401':{'description':'Нет полномочий'},'429':{'description':'Лимит, учитывать Retry-After'}}}}
doc['paths']['/results']={'post':{'summary':'Подтверждение на симуляторе','requestBody':body(obj(dict(event_id=string,request_id=uid,revision=number,decision=enum('approve reject defer')),['event_id','request_id','revision','decision'])),'responses':{'200':response(obj(dict(ack=string),['ack']))}}}
write('contracts/gateway.openapi.json',doc)
doc=base('Финконтроль · интерфейс приложения')
doc['components']={'securitySchemes':{'session':{'type':'apiKey','name':'fc_session','in':'cookie'}}}
doc['security']=[{'session':[]}]
cmd=obj(dict(action=enum('ask answer save conclude reuse decide appeal resolve publish comment submit reconcile'),revision=number,text=string,target=enum('initiator pm expert'),question=number,direction=string,file=number,previous=number,internal={'type':'boolean'},checks={'type':'object','additionalProperties':obj(dict(result=enum('clear risk na'),basis=string,reason=string,note=string,severity=string,recommend=string,evidence=string,owner=string,mitigation=string))},decision=enum('approve reject defer'),confirmed_amount=string,return_on=string),['action','revision','text'])
post={'login':obj(dict(username=string,password=string,code=string),['username','password']),'logout':obj(dict(all={'type':'boolean'})),'register':obj(dict(project=number,owner=number,party=string,amount=string,planned_on=string,registry_on=string,purpose=string,lines={'type':'array','items':{'type':'object'}},draft={'type':'boolean'}),['project','party','amount','planned_on','purpose']),'cases/{id}/commands':cmd,'cases/{id}/upload':obj(dict(file={'type':'string','format':'binary'},revision=number),['file','revision']),'admin':obj(dict(op=enum('invite revoke resend delegate join route leave rights org project policy'))),'operator':obj(dict(op=enum('save test pull retry'))),'reconcile':obj(dict(op=enum('confirm assign'))),'preferences':obj(dict(digest=enum('daily weekly off'))),'activate':obj(dict(token=string,code=string,password=string),['token']),'recover':obj(dict(username=string),['username'])}
for path in ['csrf','me','cases','cases/{id}','reports','files/{file}','export/{format}','oidc','oidc/callback',*post]:
    verb='post' if path in post else 'get'
    pp=[param(n,t,'path',True) for n,t in [('id',uid),('file',number),('format',enum('csv xlsx'))] if '{'+n+'}' in path]
    if path in ('cases','reports','export/{format}'):pp.extend(param(x) for x in 'view q sort group stage date from until page project'.split())
    op={'parameters':pp,'responses':{'200':response({'type':'object'}),'401':{'description':'Вход обязателен'},'403':{'description':'Действие запрещено'},'404':{'description':'Нет записи в доступной области'},'409':{'description':'Конфликт версии'},'422':{'description':'Проверьте поля'}}}
    if verb=='post':
        pp.append(param('X-CSRFToken',string,'header',True))
        op['requestBody']=body(post[path],'multipart/form-data' if path.endswith('upload') else 'application/json')
        if path in ('register','cases/{id}/commands'):pp.append(param('Idempotency-Key',string,'header'))
    if path.startswith(('files','export')):op['responses']['200']={'description':'Содержимое файла','content':{'application/octet-stream':{'schema':{'type':'string','format':'binary'}}}}
    if path.startswith('oidc'):op['responses']['302']={'description':'Переход по OIDC'}
    if path.startswith(('oidc','csrf','login','recover','activate')):op['security']=[]
    doc['paths']['/api/'+path]={verb:op}
for path in ('/live','/ready'):doc['paths'][path]={'get':{'security':[],'responses':{'200':response(obj(dict(ok={'type':'boolean'})))}}}
write('docs/openapi.json',doc)
