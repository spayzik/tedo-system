import React,{useEffect,useState} from 'react'
import {createRoot} from 'react-dom/client'
import {ConfigProvider,Button,Input,Popover,Select,Pagination,Checkbox,Dropdown,Badge,Modal,Switch,Tooltip,Alert} from 'antd'
import ru from 'antd/es/locale/ru_RU'
import {ListChecks,Layers3,MessagesSquare,CheckCheck,ChartNoAxesCombined,History,PanelLeftClose,PanelLeftOpen,Bell,ChevronDown,ChevronRight,CalendarDays,Search,SlidersHorizontal,ArrowDownUp,ArrowDown,ArrowUp,Plus,Download,Clock3,ListFilter,Files,CircleCheck,Hourglass,MessageCircleMore,RefreshCw,ShieldCheck,Cable,Bookmark,Menu,Columns3,BriefcaseBusiness,LogOut} from 'lucide-react'
import {Day,api,useJob,type Obj,type User,type Open,roles,orgs,actions,stages,money,date,initials,State,Brand,Login,Loading,EmptyData} from './kit'
import {Card,Register} from './card'
import {Additional} from './more'
import '@fontsource/inter/cyrillic-400.css'
import '@fontsource/inter/cyrillic-500.css'
import '@fontsource/inter/cyrillic-600.css'
import '@fontsource/inter/latin-400.css'
import '@fontsource/inter/latin-500.css'
import '@fontsource/inter/latin-600.css'
import './style.css'

const nav=[['tasks','Мои задачи',ListChecks],['registry','Реестр платежей',Layers3],['questions','Открытые вопросы',MessagesSquare],['approved','Согласованные',CheckCheck],['analytics','Аналитика',ChartNoAxesCombined],['log','Журнал событий',History],['admin','Управление доступом',ShieldCheck],['operator','Обмен данными',Cable],['reconcile','Сверка данных',RefreshCw]] as const
const tiles=[['all','Всего заявок',Files,'blue'],['waiting','Ждём ответа',MessageCircleMore,'orange'],['unknown','Без решения',Hourglass,'violet'],['approved','Согласовано',CircleCheck,'green']] as const
const columns:Record<string,string>={party:'Заявка / Контрагент',kopecks:'Сумма',initiator:'Инициатор',owner:'Исполнитель / Срок',tedo:'ТеДо',risk:'Риск',bank:'Сбер',payment:'Оплата',planned_on:'План оплаты',registry_on:'В реестре',project:'Проект'}
function Workspace({u,refresh,exit}:{u:User;refresh:()=>Promise<void>;exit:()=>void}){
 const tech=['admin','operator'].includes(u.role)
 const [view,setView]=useState(tech?u.role:'registry'),[collapsed,collapse]=useState(!!u.preferences.collapse),[mobile,menu]=useState(false),[profile,setProfile]=useState(false),[notes,showNotes]=useState(false),[register,create]=useState(false)
 const focus=React.useRef<HTMLElement|null>(null)
 const [params,filter]=useState<Obj>({}),[q,search]=useState(''),[data,load]=useState<Obj>(),[count,inc]=useState(0),[err,error]=useState(''),[drawer,card]=useState<Obj>(),[pending,wait]=useState(false),job=useJob()
 const prefs=u.preferences,compact=!!prefs.compact,cols:string[]=prefs.columns||Object.keys(columns).filter(k=>!['project','registry_on','initiator'].includes(k))
 const save=(o:Obj)=>job.run(async()=>{await api('preferences',o);await refresh()})
 const update=(o:Obj)=>filter(prev=>({...prev,page:1,...o}))
 const go=(v:string,o:Obj={})=>{menu(false);filter(o);search('');setView(v);load(undefined);inc(x=>x+1)}
 const open:Open=(id,tab='overview')=>{focus.current=document.activeElement as HTMLElement;history.replaceState(null,'','#case/'+id);card({id,tab});showNotes(false)}
 const reload=()=>{inc(x=>x+1);refresh().catch(()=>error('Обновите страницу'))}
 useEffect(()=>{const hash=()=>{if(location.hash.startsWith('#case/'))open(location.hash.slice(6))};hash();window.addEventListener('hashchange',hash);return()=>window.removeEventListener('hashchange',hash)},[])
 useEffect(()=>{const key=(e:KeyboardEvent)=>{if(e.key==='Escape')menu(false);if(e.key==='/'&&!drawer&&!(e.target as HTMLElement).matches('input, textarea')){e.preventDefault();document.getElementById('search')?.focus()}};window.addEventListener('keydown',key);return()=>window.removeEventListener('keydown',key)},[drawer])
 useEffect(()=>{const t=setTimeout(()=>{if(q!==(params.q||''))update({q})},270);return()=>clearTimeout(t)},[q])
 const list=['registry','approved','questions'].includes(view),group=view==='approved'?'approved':view==='questions'?'waiting':params.group||'all'
 const query=new URLSearchParams({...params,view,group}).toString()
 useEffect(()=>{if(!list&&!['tasks','log'].includes(view))return;let valid=true;error('');wait(true);api('cases?'+query).then(x=>valid&&load(x)).catch(e=>{if(valid){load(undefined);error(e.message)}}).finally(()=>valid&&wait(false));return()=>{valid=false}},[query,count])
 const sections=nav.filter(([k])=>tech?k===u.role:!['admin','operator','reconcile'].includes(k)||k==='reconcile'&&u.role==='treasury')
 const title=sections.find(([k])=>k===view)?.[1]
 const sort=(k:string)=>update({sort:params.sort===k?'-'+k:k})
 const sortIcon=(k:string)=>params.sort===k?<ArrowUp/>:params.sort==='-'+k?<ArrowDown/>:<ArrowDownUp/>
 const logout=(all=false)=>job.run(async()=>{await api('logout',{all});history.replaceState(null,'','/');exit()})
 return <div className={'shell '+(collapsed?'collapsed ':'')+(mobile?'mobile':'')}>
 {mobile&&<div className="shade" onClick={()=>menu(false)}/>}
 <aside><Brand/><nav>{sections.map(([key,label,Icon],i)=><React.Fragment key={key}>{(i===0||i===4||i===6)&&<small>{tech?'Настройки':i===0?'Рабочая область':i===4?'Контроль':'Интеграции'}</small>}<button aria-label={label} title={label} className={view===key?'current':''} onClick={()=>go(key)}><Icon/><span>{label}</span>{key==='tasks'&&u.tasks>0&&<b>{u.tasks}</b>}</button></React.Fragment>)}</nav><button className="collapse" onClick={()=>{collapse(!collapsed);save({collapse:!collapsed})}} aria-label="Свернуть меню">{collapsed?<PanelLeftOpen/>:<PanelLeftClose/>}<span>Свернуть меню</span></button></aside>
 <div className="main"><header><button aria-label="Меню" className="mobileOnly" onClick={()=>menu(!mobile)}><Menu/></button><span className="crumb"><BriefcaseBusiness size={17}/> {orgs[u.org]||u.organization}<ChevronRight size={14}/></span><strong>{title}</strong><div className="push"/>
 <Popover trigger="click" placement="bottomRight" open={notes} onOpenChange={showNotes} content={<div className="notices"><div className="row"><h3>Уведомления</h3><Button type="link" onClick={()=>save({read:true})}>Прочитано</Button></div>{u.notices.map((n,i)=><button key={i} onClick={()=>open(n.id)}><b>{n.number}</b> · {n.reason}<small>{date(n.created,true)} МСК</small></button>)}{!u.notices.length&&<EmptyData/>}</div>}><button className="bell" aria-label="Уведомления"><Badge dot={!!u.unread}><Bell size={20}/></Badge></button></Popover>
 <button className="person" onClick={()=>setProfile(true)} aria-label="Профиль"><span className="avatar">{initials(u.name)}</span><span>{u.name}<small>{roles[u.role]}</small></span><ChevronDown size={16}/></button></header>
 <main><div className="heading"><h1>{title}</h1><div className="push"/>{list&&u.export&&<Dropdown menu={{items:['csv','xlsx'].map(k=>({key:k,label:<a href={'/api/export/'+k+'?'+query}>{k.toUpperCase()}</a>}))}}><Button icon={<Download size={16}/>}>Выгрузить<ChevronDown size={14}/></Button></Dropdown>}{view==='registry'&&['initiator','treasury'].includes(u.role)&&<Button type="primary" icon={<Plus size={17}/>} onClick={()=>create(true)}>Новая заявка</Button>}</div>
 {job.alert}{err&&<Alert type="error" message={err} action={<Button onClick={reload}>Повторить</Button>}/>}
 {list&&<>
 {view==='registry'&&<section className="metrics" aria-label="Доступные заявки за выбранный период">{tiles.map(([k,label,Icon,color])=><button key={k} className={'box metric '+(group===k?'selected':'')} onClick={()=>{filter({date:params.date||'',group:k});search('')}}><span className={'symbol '+color}><Icon size={19}/></span><span>{label}</span><div><b>{data?.stats?.[k]??'—'}</b><span>{money(data?.stats?.[k+'Sum'])}</span></div></button>)}</section>}
 <div className={'box registry '+(compact?'compact':'')} aria-busy={pending}>
 <div className="toolbar"><Input id="search" aria-label="Поиск" allowClear prefix={<Search size={16}/>} value={q} placeholder="Номер, контрагент или инициатор" onChange={e=>search(e.target.value)}/>
 <Day label="Дата реестра" placeholder="Дата реестра" value={params.date} onChange={v=>update({date:v})}/>
 <Popover trigger="click" content={<div className="stack filters"><b>Этап рассмотрения</b><Select value={params.stage||''} options={Object.entries({'':'Все этапы',...stages}).map(([value,label])=>({value,label}))} onChange={stage=>update({stage})}/><b>Сортировка</b><Select value={params.sort||'-created'} options={Object.entries({'-created':'Новые сверху',party:'Контрагент А–Я',kopecks:'Сумма ↑','-kopecks':'Сумма ↓',planned_on:'План оплаты ↑','-planned_on':'План оплаты ↓'}).map(([value,label])=>({value,label}))} onChange={sort=>update({sort})}/><Button onClick={()=>{filter({});search('')}}>Сбросить всё</Button><Button onClick={()=>save({filter:params})}>Запомнить отбор</Button>{prefs.filter&&<Button onClick={()=>{filter(prefs.filter);search(prefs.filter.q||'')}}>Мой отбор</Button>}</div>}><Button icon={<SlidersHorizontal size={16}/>}>{stages[params.stage]||'Фильтры'}</Button></Popover>
 {(params.date||params.stage||params.metric)&&<Button type="link" onClick={()=>{filter({});search('')}}>Сбросить</Button>}<div className="push"/>
 <Popover placement="bottomRight" trigger="click" content={<div className="stack"><b>Вид реестра</b>{Object.entries(columns).slice(2).map(([k,v])=><Checkbox checked={cols.includes(k)} key={k} onChange={e=>save({columns:e.target.checked?[...cols,k]:cols.filter(x=>x!==k)})}>{v}</Checkbox>)}<Checkbox checked={compact} onChange={e=>save({compact:e.target.checked})}>Компактные строки</Checkbox></div>}><Button aria-label="Столбцы" icon={<Columns3 size={16}/>}>Вид</Button></Popover></div>
 {view==='registry'&&<div className="tabs">{Object.entries({all:'Все',review:'На рассмотрении',approved:'Согласовано',negative:'Отказ или перенос',...(group==='unknown'?{unknown:'Без решения'}:group==='waiting'?{waiting:'Ждём ответа'}:{})}).map(([k,v])=><button key={k} onClick={()=>update({group:k})} className={group===k?'active':''}>{v}</button>)}</div>}
 {!data&&!err&&<Loading/>}{data&&<><div className="scroll"><table><thead><tr>{Object.entries(columns).filter(([k])=>cols.includes(k)).map(([k,v])=><th key={k} className={'col-'+k}>{['party','kopecks','planned_on','registry_on'].includes(k)?<button onClick={()=>sort(k)}>{v}{sortIcon(k)}</button>:v}</th>)}</tr></thead>
 <tbody>{data.items.map((c:Obj)=><tr key={c.id} tabIndex={0} className={drawer?.id===c.id?'chosen':''} onKeyDown={e=>e.key==='Enter'&&open(c.id)} onClick={()=>open(c.id,view==='questions'?'discussion':'overview')}>{Object.keys(columns).filter(k=>cols.includes(k)).map(k=><td key={k} className={'col-'+k}>{k==='party'?<><b title={c.party}>{c.party}</b><small>{c.number}{c.priority==='Высокий'&&<span className="urgent">↑ Высокий</span>}</small><span className="mobileOnly">{stages[c.stage]} · {c.tasks[0]?.owner||date(c.planned_on)}</span></>:k==='kopecks'?<strong>{money(c.kopecks)}</strong>:k==='owner'?c.tasks.length?<>{c.tasks[0].owner}{c.tasks.length>1?' +'+(c.tasks.length-1):''}<small className={c.tasks[0].late?'red':''}>{c.tasks[0].late?'Просрочено ':'до '}{date(c.tasks[0].due)}</small></>:<span className="muted">{stages[c.stage]}</span>:k==='initiator'?c.people.initiator:k==='project'?c.project:k.endsWith('_on')?date(c[k]):<State v={c[k]} kind={k}/>}</td>)}</tr>)}</tbody></table></div>
 {!data.items.length&&<EmptyData/>}<footer><span>Итого · {data.total} <b>{money(data.sum)}</b></span><Pagination current={Number(params.page||1)} pageSize={25} total={data.total} showSizeChanger={false} onChange={page=>update({page})} size="small"/></footer></>}</div></>}
 {['log','tasks'].includes(view)&&<section className="box feed">{data?.items.map((c:Obj,i:number)=>{const a=c.task,e=c.event;return <button key={i} onClick={()=>open(c.id,e?'history':a.reason.includes('Ответить')?'discussion':'overview')}><span className={'symbol '+(a?.late?'red':e?'violet':'blue')}>{e?<History/>:<Clock3/>}</span><div><b>{e?actions[e.action]:a.reason}</b><small>{c.number} · {c.party}</small></div><div>{e?e.author:a.owner}<small>{e?roles[e.role]:'Назначено '+date(a.assigned,true)}</small></div><div>{e?date(e.created,true):<span className={a.late?'red':''}>{a.late?'Просрочено':'До'} {date(a.due,true)}</span>}<small>{e?e.text:c.priority+' приоритет'}</small></div><strong>{money(c.kopecks)}</strong><ChevronRight/></button>})}{data&&!data.items.length&&<EmptyData/>}{!data&&!err&&<Loading/>}</section>}
 {!list&&!['log','tasks'].includes(view)&&<Additional key={view} {...{u,view,go,open,count,reload}}/>}
 <small className="zone">Время указано по Москве · МСК</small>
 </main></div>
 {drawer&&<Card key={drawer.id} u={u} id={drawer.id} initial={drawer.tab} changed={reload} close={()=>{card(undefined);setTimeout(()=>focus.current?.focus({preventScroll:true}),50);history.replaceState(null,'','/')}}/>}
 {register&&<Register u={u} close={()=>create(false)} created={id=>{create(false);reload();open(id)}}/>}
 <Modal title="Профиль" open={profile} footer={null} onCancel={()=>setProfile(false)}><div className="stack"><h3>{u.name} · {roles[u.role]}</h3><label>Сводка изменений</label><Select value={prefs.digest||'daily'} options={[{value:'daily',label:'Ежедневно'},{value:'weekly',label:'Раз в неделю'},{value:'off',label:'Отключена'}]} onChange={digest=>save({digest})}/><small>Уведомления о задачах остаются включёнными.</small><Button onClick={()=>logout()} icon={<LogOut size={15}/>}>Выйти</Button><Button onClick={()=>logout(true)}>Завершить все сеансы</Button></div></Modal>
 </div>
}
function App(){
 const [u,set]=useState<User|null>(),[error,fail]=useState('')
 const refresh=async()=>set(await api('me'))
 useEffect(()=>{refresh().catch(()=>set(null));const end=()=>set(null);window.addEventListener('expired',end);return()=>window.removeEventListener('expired',end)},[])
 return <ConfigProvider locale={ru} theme={{token:{colorPrimary:'#2158CE',colorText:'#182439',colorBorder:'#DFE5ED',borderRadius:7,controlHeight:36,fontFamily:'Inter, Arial, sans-serif'},components:{Button:{primaryShadow:'none',defaultShadow:'none'}}}}>{u===undefined?<Loading/>:u?<Workspace u={u} refresh={refresh} exit={()=>set(null)}/>:<Login enter={refresh}/>}</ConfigProvider>
}
createRoot(document.getElementById('root')!).render(<App/>)
