import dayjs from 'dayjs'
import 'dayjs/locale/ru'
dayjs.locale('ru')
import {useState,useEffect,type ReactNode} from 'react'
import {Alert,Button,Input,Empty,Spin,DatePicker} from 'antd'
import {CircleCheck,Clock3,TriangleAlert,CircleX,Minus,MessageCircle,LoaderCircle,FileCheck2,ArrowRight} from 'lucide-react'
export type Obj=Record<string,any>
export interface User extends Obj {id:number;role:string;name:string;org:string;preferences:Obj;projects:Obj[];notices:Obj[]}
export type Open=(id:string,tab?:string)=>void
export const roles:Record<string,string>={initiator:'Инициатор',pm:'Руководитель проекта',expert:'Эксперт ТеДо',bank:'Представитель Сбера',director:'Руководитель',observer:'Наблюдатель',treasury:'Казначейство',admin:'Администратор доступа',operator:'Оператор обмена'}
export const orgs:Record<string,string>={aq:'Аквариус',tedo:'ТеДо',sber:'Сбер'}
export const stages:Record<string,string>={review:'Проверка ТеДо',bank:'Решение Сбера',approved:'Согласовано',deferred:'Отложено',refused:'Отказ',reconsider:'Пересмотр',repeat_refusal:'Повторный отказ',director:'У руководителя',draft:'Черновик',routing:'Назначение',hold:'На сверке'}
export const checks:Record<string,string>={documents:'Наличие документов',market:'Рыночность цены',party:'Контрагент',need:'Обоснованность закупки',order:'Статус заказа клиента',timing:'Своевременность закупки',coverage:'Укомплектованность заказа'}
export const actions:Record<string,string>={edit:'Уточнён черновик',ask:'Задан вопрос',answer:'Ответ на вопрос',register:'Регистрация заявки',decide:'Решение Сбера',conclude:'Заключение ТеДо',resolve:'Резолюция',appeal:'Обращение к руководителю',file:'Новая версия документа',comment:'Комментарий',save:'Черновик заключения',resume:'Возврат к рассмотрению',publish:'Публикация материала',reconcile:'Сверка',imported:'Обновление данных',payment:'Факт оплаты',draft:'Черновик',submit:'Передача на проверку',reuse:'Подтверждение заключения',assign:'Назначение',scan:'Проверка файла'}
const words:Record<string,string>={unknown:'Нет данных',review:'В работе',waiting:'Ждём ответ',answered:'Есть ответ',final:'Заключение',previous:'Повторно',risk:'Выявлены',clear:'Нет рисков',removed:'Сняты',partial:'Частично',remains:'Не сняты',approve:'Согласовано',reject:'Отказ',defer:'Отложено',sent:'Направлено',unpaid:'Не оплачено',paid:'Оплачено',cancelled:'Отменено',na:'Неприменимо',open:'Открыт',closed:'Закрыт',quarantine:'Карантин',blocked:'Заблокирован'}
export function State({v,kind=''}:{v:string;kind?:string}){
 const [color,Icon]=['approve','clear','paid','removed','closed'].includes(v)?['green',CircleCheck] as const:['reject','cancelled','blocked'].includes(v)?['red',CircleX] as const:['risk','partial','remains'].includes(v)?['orange',TriangleAlert] as const:['defer','waiting','open','quarantine'].includes(v)?['orange',Clock3] as const:v==='unknown'||v==='na'?['muted',Minus] as const:['blue',v==='answered'?MessageCircle:v==='review'?LoaderCircle:FileCheck2] as const
 return <span className={'state '+color}><Icon size={15}/>{v==='unknown'&&kind==='risk'?'Не отмечен':v==='unknown'&&kind==='bank'?'Нет позиции':kind==='payment'&&v==='partial'?'Часть оплачена':kind==='scan'&&v==='clean'?'Проверен':words[v]||'—'}</span>
}
export const money=(v:string|number=0)=>{const n=BigInt(v);return (n/100n).toLocaleString('ru-RU')+','+String(n%100n).padStart(2,'0')+' ₽'}
export const date=(v?:string,full=false)=>v?new Date(v).toLocaleString('ru-RU',{timeZone:'Europe/Moscow',day:'2-digit',month:'2-digit',year:'numeric',...(full?{hour:'2-digit',minute:'2-digit'}:{})}):'—'
export const initials=(n:string)=>n?.split(' ').slice(0,2).map(x=>x[0]).join('')
let csrf=''
export async function api(url:string,p?:Obj|FormData,key?:string):Promise<any>{
 if(p&&!csrf)await api('csrf')
 let r:Response
 try{r=await fetch('/api/'+url,p?{method:'POST',headers:{'X-CSRFToken':csrf,...(key?{'Idempotency-Key':key}:{}),...(p instanceof FormData?{}:{'Content-Type':'application/json'})},body:p instanceof FormData?p:JSON.stringify(p)}:{cache:'no-store'})}catch{throw Error('Нет связи с сервером. Проверьте подключение и повторите.')}
 const data=await r.json().catch(()=>({error:'Не удалось получить ответ сервера'}))
 if(!r.ok||data.error){if(r.status===401&&url!=='login'&&url!=='me')window.dispatchEvent(new Event('expired'));throw Error(data.error||'Действие недоступно')}
 if(data.csrf)csrf=data.csrf
 return data
}
export function useJob(){
 const [error,set]=useState(''),[busy,wait]=useState(false)
 const run=async(fn:()=>Promise<unknown>)=>{if(busy)return;wait(true);set('');try{await fn()}catch(e){set(e instanceof Error?e.message:'Повторите попытку')}finally{wait(false)}}
 return {busy,run,error,alert:error?<Alert type="error" showIcon message={error} closable onClose={()=>set('')}/>:null}
}
export const EmptyData=()=> <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="Нет записей"/>
export const Loading=()=> <div className="loading"><Spin/> Загрузка…</div>
export function Field({label,children}:{label:string,children:ReactNode}){return <label className="field">{label}{children}</label>}
export function Brand(){return <div className="brand"><svg width="32" height="32" viewBox="0 0 32 32" fill="none" aria-hidden><rect width="32" height="32" rx="8" fill="#2158CE"/><path d="M7 22L15.6 7.5L20 15H15.2L11 22Z" fill="white"/><path d="M15 22L18 17H22L25 22Z" fill="#9FE3FF"/></svg><strong>Финконтроль</strong></div>}
export function Login({enter}:{enter:()=>Promise<void>}){
 const [p,set]=useState<Obj>({}),[recover,toggle]=useState(false),[sent,done]=useState(false),job=useJob()
 const [oidc,sso]=useState(false),[enroll,access]=useState<Obj>(),token=location.hash.split('#activate/')[1]
 useEffect(()=>{job.run(async()=>{sso((await api('csrf')).oidc);if(token)access(await api('activate',{token}))})},[])
 if(token)return <div className="login"><form className="box stack" onSubmit={e=>{e.preventDefault();job.run(async()=>{await api('activate',{token,...p});location.replace('/')})}}><Brand/><h1>Настройка доступа</h1>{enroll&&<><b>{enroll.username}</b>{enroll.secret&&<Field label="Добавьте ключ в приложение TOTP"><Input readOnly value={enroll.secret}/></Field>}<Field label="Новый пароль · от 14 символов"><Input.Password required autoComplete="new-password" onChange={e=>set({...p,password:e.target.value})}/></Field>{(enroll.otp||enroll.secret)&&<Field label="Одноразовый код"><Input required onChange={e=>set({...p,code:e.target.value})}/></Field>}<Button htmlType="submit" type="primary" loading={job.busy}>Подтвердить</Button></>}{job.alert}<Button href="/">Вернуться</Button></form></div>
 return <div className="login"><form className="box stack" onSubmit={e=>{e.preventDefault();job.run(async()=>{if(recover){await api('recover',p);done(true)}else{await api('login',p);await enter()}})}}><Brand/><h1>{recover?'Восстановление доступа':'Вход в систему'}</h1>{oidc&&!recover&&<Button href="/api/oidc">Войти через организацию</Button>}{sent?<Alert type="success" message="Если адрес зарегистрирован, инструкция отправлена на почту."/>:<><Field label={recover?'Рабочая почта':'Логин'}><Input required autoComplete="username" value={p.username} onChange={e=>set({...p,username:e.target.value})}/></Field>{!recover&&<><Field label="Пароль"><Input.Password required autoComplete="current-password" onChange={e=>set({...p,password:e.target.value})}/></Field><Field label="Код приложения, если подключён"><Input autoComplete="one-time-code" inputMode="numeric" maxLength={6} placeholder="6 цифр" onChange={e=>set({...p,code:e.target.value})}/></Field></>}{job.alert}<Button type="primary" htmlType="submit" size="large" loading={job.busy}>{recover?'Отправить ссылку':'Войти'}<ArrowRight size={17}/></Button></>}<Button type="link" onClick={()=>{toggle(!recover);set({});done(false)}}>{recover?'Вернуться ко входу':'Не удаётся войти?'}</Button></form></div>
}

export function Day({value,onChange,label,placeholder='ДД.ММ.ГГГГ'}:{value?:string;onChange:(s:string)=>void;label:string;placeholder?:string}){
return <DatePicker aria-label={label} placeholder={placeholder} format="DD.MM.YYYY" value={value?dayjs(value):null} onChange={d=>onChange(d?.format('YYYY-MM-DD')||'')}/>
}
