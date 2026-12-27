import csv,io
from decimal import Decimal
from collections import defaultdict
from django.http import HttpResponse
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Font
from .models import Audit,Task,Event
from .registry import query,expand,row
from .service import require

labels=dict(review='В работе',waiting='Ожидаем ответ',answered='Ответ получен',final='Финальное заключение',previous='Направлялось ранее',unknown='Нет данных',clear='Нет рисков',risk='Выявлены',removed='Сняты',partial='Частично',remains='Не сняты',approve='Согласовано',reject='Отказ',defer='Отложено',unpaid='Не оплачено',paid='Оплачено',cancelled='Отменено',sent='Позиция направлена')
def safe(v):
    if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')):return "'"+v
    return v
def export(m,p,fmt):
    require(m.role=='treasury' and m.export)
    q,*_=query(m,p)
    require(fmt in ('csv','xlsx'))
    headers=['ЗРДС','Дата реестра','Контрагент','Сумма, ₽','Инициатор','План оплаты','ТеДо','Риск','Позиция банка','Последнее решение','Факт оплаты','Дата факта','Заключение','Комментарий банка']
    output=io.BytesIO()
    if fmt=='csv':
        text=io.StringIO()
        out=csv.writer(text,delimiter=';')
        append=out.writerow
        mime='text/csv; charset=utf-8'
    else:
        wb=Workbook()
        sheet=wb.active;sheet.title='Платежи';sheet.freeze_panes='B2'
        append=sheet.append;mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    append(headers)
    total=0;count=0
    for c in expand(q).iterator(chunk_size=250):
        amount=Decimal(c.kopecks)/100
        value=f'{amount:.2f}'.replace('.',',') if fmt=='csv' else amount if c.kopecks<10**15 else f'{amount:.2f}'
        append([safe(v) for v in [c.number,str(c.registry_on),c.party,value,row(c)['people'].get('initiator',''),str(c.planned_on),labels[c.tedo],labels[c.risk],labels[c.bank],labels[c.decision],labels[c.payment],str(c.paid_on or ''),c.publication.get('text',''),c.formal.get('text','')]])
        count+=1;total+=c.kopecks
    from .service import member
    current=member(m.user)
    require(current.export and current.role=='treasury')
    if fmt=='csv':output.write(text.getvalue().encode('utf-8-sig'))
    else:
        from openpyxl.utils import get_column_letter
        for i in range(len(headers)):
            sheet.column_dimensions[get_column_letter(i+1)].width=22
            sheet.cell(1,i+1).font=Font(bold=True,color='2158CE')
        for cell in sheet['D'][1:]:cell.number_format='#,##0.00'
        sheet.auto_filter.ref=sheet.dimensions
        wb.save(output)
    Audit.objects.create(actor=m.user.username,action=f'Выгрузка {fmt} · {count} строк · {total} коп.')
    r=HttpResponse(output.getvalue(),content_type=mime)
    r['Content-Disposition']='attachment; filename="register.'+fmt+'"'
    return r
def analytics(m,p):
    qs,*_=query(m,p)
    now=timezone.now()
    groups=defaultdict(dict)
    for k in ('risk','high','reject','defer','finished','pending','removed'):groups[k]={}
    ages=defaultdict(list)
    for c in qs.iterator():
        def add(group):groups[group][str(c.pk)]=c.kopecks
        if c.risk in ('risk','remains','partial'):add('risk')
        if c.risk in ('removed','partial'):add('removed')
        if c.stage in ('repeat_refusal','refused','deferred'):add(c.decision)
        t='finished' if c.completed else 'pending'
        add(t);ages[t].append(((c.completed or now)-c.created).total_seconds()/3600)
        for k,x in c.publication.get('checks',{}).items():
            if x['result']=='risk':
                if x.get('severity')=='high' and x.get('mitigation')!='removed':add('high')
                add('check:'+k);add('dept:'+c.params.get('department','Без подразделения'))
                if x.get('mitigation') in ('partial','removed'):add('month:'+timezone.localdate(c.created).strftime('%m.%Y'))
    for t in Task.objects.filter(case__in=qs,closed=None,due__lt=now).select_related('case','owner__user'):
        groups['late:'+t.owner.user.get_full_name()][str(t.case_id)]=t.case.kopecks
    return {'items':[dict(key=k,count=len(val),amount=str(sum(val.values())),ids=list(val),hours=round(sum(ages[k])/len(ages[k]),1) if ages[k] else None) for k,val in groups.items()]}
