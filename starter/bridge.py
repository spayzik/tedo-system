"""Validation for the read-only gateway. No network activity at import."""
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from urllib.parse import urlsplit

DIADOC = "https://diadoc-api.kontur.ru"
TYPES = {"erp":{"request","context","payment"}, "uh":{"request","payment"},
         "erp_uh":{"request","context","payment"}, "do":{"document"}}
class Rejected(ValueError):
    pass
class Upstream(Exception):
    def __init__(self,status,retry=False):
        self.status,self.retry=status,retry
        super().__init__(f"Источник недоступен ({status})")

@dataclass(frozen=True)
class ReadOnly:
    base:str
    def __post_init__(self):
        u=urlsplit(self.base)
        if (u.scheme!="https" or not u.hostname or u.username is not None or
            u.password is not None or u.query or u.fragment or "\\" in self.base
            or ".." in u.path or self.base.endswith("/")):
            raise Rejected("Проверьте базовый HTTPS-адрес")

def need(value,limit=200):
    if not isinstance(value,str) or not value.strip() or len(value)>limit or any(ord(c)<32 for c in value):
        raise Rejected('Проверьте текстовое поле')
    return value.strip()

def money(value):
    if not re.fullmatch(r"[0-9]{1,14}(?:[.][0-9]{1,2})?",need(value)) or Decimal(value)<=0:
        raise Rejected('Ожидается положительная сумма в рублях')
    return int(Decimal(value)*100)

def parse_event(item,source,scope):
    if not isinstance(item,dict) or item.get("kind") not in TYPES.get(source,set()) or set(item)!={"event_id","request_id","kind","revision","data"}:
        raise Rejected('Проверьте структуру события')
    kind,rev,data=item["kind"],item["revision"],item["data"]
    if type(rev) is not int or not 1<=rev<2**63 or not isinstance(data,dict):
        raise Rejected('Неверная версия или данные')
    required={"request":"number party_id party_name initiator_id purpose planned_on registry_on amount currency",
              "payment":"status","document":"doc_id version title","context":"item_id unit volume need as_of"}
    optional={"request":"contract invoice department category order customer payer priority","payment":"paid_on","document":"content approval contract","context":"reserve order item stock"}
    keys=set(required[kind].split())
    if not keys<=set(data)<=keys|set(optional[kind].split()):
        raise Rejected('Проверьте поля')
    result={k:need(v,4194304 if k=="content" else 2000 if k=="purpose" else 200) for k,v in data.items()}
    for key in ("planned_on","registry_on","as_of","paid_on"):
        if key in result and date.fromisoformat(result[key]).isoformat()!=result[key]:raise Rejected('Проверьте дату')
    if kind=='request':
        if result['currency']!='RUB':raise Rejected('Валюта не согласована')
        result['amount_kopecks']=money(result.pop('amount'))
    if kind=='payment' and result['status'] not in ('unknown','unpaid','partial','paid','cancelled'):
        raise Rejected('Неизвестный факт оплаты')
    if kind=='context':
        for k in ('volume','need','reserve','stock'):
            if k in result and not re.fullmatch(r"[0-9]{1,14}(?:[.][0-9]{1,6})?",result[k]):raise Rejected('Количество')
    return dict(scope=need(scope),source=source,event_id=need(item["event_id"]),request_id=need(item["request_id"]),revision=rev,kind=kind,data=result)

def classify(incoming,prior_by_id,latest):
    if prior_by_id is not None:return 'duplicate' if incoming==prior_by_id else 'conflict'
    if latest is None:return 'new'
    if incoming['revision']<latest['revision']:return 'stale'
    if incoming['revision']==latest['revision']:return 'duplicate' if incoming['data']==latest['data'] else 'conflict'
    return 'new'
