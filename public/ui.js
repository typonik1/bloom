'use strict';
const $ = s=>document.querySelector(s);
const root=$('#root'), dialog=$('#dialog'), web=window.WebApp;
const role=new URLSearchParams(location.search).get('role') || 'client';
const esc = s=>String(s??'').replace(/[<>"'&]/g,c=>'&#'+c.charCodeAt(0)+';');
const paths={
 arrow:'M9 5l7 7-7 7',
 calendar:'M5 5h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V7q0-2 2-2M7 3v4m10-4v4M3 10h18M8 14h1m3 0h1m3 0h1M8 17h1m3 0h1',
 search:'M18 10.5A7.5 7.5 0 1 1 3 10.5a7.5 7.5 0 1 1 15 0Zm-2.2 5.3L21 21',
 phone:'M6 3H4a2 2 0 0 0-2 2c1 9 8 16 17 17a2 2 0 0 0 2-2v-3a2 2 0 0 0-1.6-2l-3.5-.8-2 2a16 16 0 0 1-6-6l2-2L9 4.6A2 2 0 0 0 7 3Z',
 check:'M4 13l5 5L20 6',
 studio:'M4 21V10m16 0v11M2 21h20M3 4h18l1 5a3 3 0 0 1-5 2 3.2 3.2 0 0 1-5 0 3.2 3.2 0 0 1-5 0 3 3 0 0 1-5-2ZM9 21v-6h6v6',
 0:'M8 3h7v7H8zM7 10h9a3 3 0 0 1 3 3v6a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-6a3 3 0 0 1 3-3ZM8 14v4m11-14v4m-2-2h4',
 1:'M9 8c-3-1-6 2-5 5s3 3 3 6c0 3 5 4 6 0 1-3-1-4-1-7 0-2-1-3-3-4ZM13 5a2 2.5 0 1 0 4 0 2 2.5 0 1 0-4 0ZM9.5 4a1 1.5 0 1 0 2 0 1 1.5 0 1 0-2 0ZM6 5a1 1.3 0 1 0 2 0 1 1.3 0 1 0-2 0ZM3.2 7a.8 1 0 1 0 1.6 0 .8 1 0 1 0-1.6 0Z',
 2:'M12 20C4 19 2 15 2 9c5 0 9 4 10 11Zm0 0c8-1 10-5 10-11-5 0-9 4-10 11ZM7 10c0-3 3-6 5-8 2 2 5 5 5 8M4 21h16',
 3:'M4 20l-1-4L15 4q3-3 5 0t-1 5L7 21zM12 7l5 5M6 4v5M3.5 6.5h5m8.5 10V21m-2.3-2.2h4.6',
 4:'M10 4q0 9 8 10-8 1-8 8-1-7-8-8 7-1 8-10ZM18 2v7m-3.5-3.5h7M4 4v3M2.5 5.5h3',
 5:'M2 9q10 10 20 0M5 12l-3 3m7-1-2 4m5-4v5m4-5 2 4m1-6 3 3M5 6q6-3 14 0',
 6:'M2 8q9-8 20-1Q10 5 2 10Zm1 7q9-9 18 0-9 9-18 0Zm6 0a3 3 0 1 0 6 0 3 3 0 1 0-6 0Z'
};
const icon=k=>`<svg aria-hidden="true" class="icon-${k}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="${Number.isInteger(k)?1.45:1.75}" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[k]}"/></svg>`;
const btn=(action,text,cls='plain',extra='')=>`<button type="button" class="${cls}" data-go="${action}" ${extra}>${text}</button>`;
const money=x=>x.toLocaleString('ru-RU')+' ₽';
const pad=n=>String(n).padStart(2,'0');
const time=m=>pad(Math.floor(m/60))+':'+pad(m%60);
const date=d=>new Date(d+'T12:00:00');
const full=d=>date(d).toLocaleDateString('ru-RU',{day:'numeric',month:'long',weekday:'long'});
const days=['Пн','Вт','Ср','Чт','Пт','Сб','Вс'];
const upper=t=>t[0].toUpperCase()+t.slice(1);
let state, group=0, query='', selection, calendar, day, month, start, moving, manual=false, page, tab='schedule', pending=false, timeout;
const service=id=>state.services.find(x=>x.id===id);
const visit=id=>state.visits.find(x=>x.id===id);
async function api(action,fields={}){
 const response=await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json'},
 body:JSON.stringify({...fields,action,initData:web?.initData||'',role})});
 const data=await response.json();
 if(!response.ok) throw Object.assign(new Error(data.error),{status:response.status});
 return data;
}
function notify(text){
 if(dialog.open){ $('#problem').textContent=text; return; }
 const n=$('#notice');n.textContent=text;n.hidden=false;
 clearTimeout(timeout);timeout=setTimeout(()=>n.hidden=true,4500);
}
function frame(screen,step=0){
 page=screen;
 $('#nav').innerHTML=state.preview?'':btn('mine',icon('calendar')+'Мои записи','','aria-label="Мои записи"');
 const count=state.visits.filter(v=>!v.block).length;
 $('#management').innerHTML=state.admin&&screen!=='admin'
  ?btn('admin',icon('studio')+'Админ-панель <span>Заявки: '+count+'</span>'+icon('arrow'),'manage')
  :'';
 $('#steps').innerHTML=!step?'':['Услуга','Дата и время','Подтверждение'].map((s,i)=>
 btn(i?'when':'services',`<span>${i+1<step?icon('check'):i+1}</span>${s}`,'step '+(i+1<step?'done':i+1===step?'current':''),i+1>=step?'disabled':'')).join('<i></i>');
 if(web?.BackButton){if(screen==='services'&&!manual)web.BackButton.hide?.();else web.BackButton.show?.()}
 window.scrollTo(0,0);
}
function thumbnail(s){
 // Сохранённые визиты могут содержать старый индекс photo. ID услуги при переносе тот же.
 const index=Number(s.id)-1;
 if(!Number.isInteger(index)||index<0||index>=32){
  return `<span class="thumb" aria-hidden="true">${icon(s.group??4)}</span>`;
 }
 const x=(index%4)*100/3, y=Math.floor(index/4)*100/7;
 return `<span class="thumb treatment" aria-hidden="true" style="background-position:${x}% ${y}%"></span>`;
}
function card(s,choose=false){
 const html=`${thumbnail(s)}
 <span class="info"><strong>${esc(s.name)}</strong></span>
 <span class="price">${money(s.price)}</span>`;
 return choose?btn('pick:'+s.id,html+'<span class="next">'+icon('arrow')+'</span>','service'):`<div class="service">${html}</div>`;
}
const back=(where,label='Назад')=>btn(where,icon('arrow')+label,'back');
function services(){
 moving=null;
 frame('services',1);
 const categories=state.groups.map((g,i)=>state.services.some(s=>s.group===i&&s.active)?
 btn('group:'+i,icon(i)+esc(g)+icon('arrow'),'category'+(!query&&group===i?' active':'')):'').join('');
 root.innerHTML=`${manual?back('admin','К расписанию'):''}<div class="heading"><h1>${manual?'Записать клиента':'Выберите услугу'}</h1>
 <label class="search">${icon('search')}<input type="search" placeholder="Поиск услуги" value="${esc(query)}" aria-label="Поиск услуги"></label></div>
 <div class="layout"><div class="categories">${categories}</div><div class="list" id="list"></div></div>`;
 const search=$('.search input');
 search.oninput=()=>{query=search.value; results()};
 results();
 if($('.category.active')) $('.categories').scrollLeft=$('.category.active').offsetLeft-16;
 if(state.openBot) root.insertAdjacentHTML('afterbegin',openMax());
 else if(state.preview) root.insertAdjacentHTML('afterbegin','<p class="muted" style="margin-bottom:16px">Предпросмотр BLOOM. Онлайн-запись пока закрыта.</p>');
}
function openMax(){
 return '<a class="manage" href="https://max.ru/'+encodeURIComponent(state.openBot)+'">Открыть запись в MAX '+icon('arrow')+'</a>';
}
function results(){
 const q=query.toLowerCase().trim().replaceAll('ё','е');
 const visible=state.services.filter(s=>s.active&&(q?(s.name+' '+state.groups[s.group]).toLowerCase().replaceAll('ё','е').includes(q):s.group===group));
 document.querySelectorAll('.category').forEach(b=>b.classList.toggle('active',!q&&b.dataset.go==='group:'+group));
 $('#list').innerHTML=visible.map(s=>card(s,true)).join('')||'<p class="empty">Услуг не найдено. Выберите другую категорию.</p>';
}
async function loadSlots(keep=false){
 const data=await api('slots',{service:selection.id,move:moving?.id});
 calendar=data.calendar;
 Object.assign(selection,{name:data.name,price:data.price});
 if(!keep||!calendar[day])day=Object.keys(calendar).find(d=>calendar[d].some(x=>x[1]))||state.today;
 month=day.slice(0,7); start=null;
 when();
}
function when(){
 frame('when',2);
 root.innerHTML=`<section class="narrow">${back(moving?(manual?'admin':'mine'):'services',moving?'К записям':'К услугам')}
 <h1>${moving?'Перенести запись':'Выберите дату и время'}</h1>
 <div class="stack">${card(selection)}
 <div class="panel" id="calendar"></div>
 <div class="panel stack" id="time"></div></div></section>`;
 drawCalendar();
}
function drawCalendar(){
 const first=date(month+'-01'),n=new Date(first.getFullYear(),first.getMonth()+1,0).getDate();
 const title=upper(first.toLocaleDateString('ru-RU',{month:'long',year:'numeric'}).replace(' г.',''));
 $('#calendar').innerHTML=`<div class="between month">${btn('prev',icon('arrow'),'','aria-label="Предыдущий месяц" '+(month<=state.today.slice(0,7)?'disabled':''))}${title}${btn('next',icon('arrow'),'','aria-label="Следующий месяц" '+(month>=state.last.slice(0,7)?'disabled':''))}</div>
 <div class="week">${days.map(d=>'<span>'+d+'</span>').join('')}</div>
 <div class="dates">${'<i></i>'.repeat((first.getDay()+6)%7)}${Array.from({length:n},(_,i)=>{
 const d=month+'-'+pad(i+1),slots=calendar[d],busy=slots?.length&&!slots.some(x=>x[1]);
 return btn('date:'+d,i+1,'date'+(busy?' busy':'')+(day===d?' selected':''),`aria-label="${full(d)}${busy?', занято':''}" ${slots?.length?'':'disabled'}`);
 }).join('')}</div>
 <p class="inline muted" style="margin-top:16px"><i class="dot"></i>Свободно　<i class="dot red"></i>Занято</p>`;
 drawSlots();
}
function drawSlots(){
 const zone=state.zone==='Europe/Moscow'?'Московское время':'Время студии: '+esc(state.zone);
 $('#time').innerHTML=`<h3>${upper(full(day))}</h3><div class="muted">${zone}</div>
 <div class="slots">${(calendar[day]||[]).map(([m,ok])=>btn('slot:'+m,time(m)+(ok?'':'<small>занято</small>'),'slot '+(!ok?'busy':start===m?'chosen':''),ok?'':'disabled')).join('')}</div>
 ${calendar[day]?.some(x=>x[1])?'':'<p class="muted">Свободного времени нет. Выберите другую дату.</p>'}
 ${state.openBot?openMax():btn('continue','Продолжить'+(start!=null?' · '+time(start):''),'primary full',start==null?'disabled':'')}`;
}
const field=(label,key,value='',type='text',extra='')=>`<label class="field">${label}<input type="${type}" name="${key}" value="${esc(value)}" required ${extra}></label>`;
const address=()=>state.address?`<p>${esc(state.address)}</p>`:'';
function phoneNumber(raw){
 const digits=raw.replace(/[\s().-]/g,'');
 return /^(?:\+?7|8)?[3489][0-9]{9}$/.test(digits)?'+7'+digits.slice(-10):'';
}
function phoneText(value){
 return value.replace(/^\+7(\d{3})(\d{3})(\d{2})(\d{2})$/,'+7 ($1) $2-$3-$4');
}
function phoneField(){
 if(moving||manual&&!state.owner)return '';
 return `<div class="phone-field"><label class="field">Телефон для связи${manual?' · необязательно':''}
 <input type="tel" inputmode="tel" name="phone" autocomplete="${manual?'off':'tel'}" maxlength="32" ${manual?'':'required'}
 placeholder="+7 (999) 123-45-67" aria-describedby="phoneHelp phoneError" value="${esc(selection.phone||'')}"></label>
 <small id="phoneHelp">${manual?'Укажите номер клиента, если он известен.':'Студия сможет позвонить вам по поводу записи, даже если номер скрыт в MAX.'}</small>
 <small id="phoneError" role="alert"></small></div>`;
}
function confirmPage(){
 frame('confirm',3);
 root.innerHTML=`<section class="narrow">${back('when','К выбору времени')}<h1>Проверьте запись</h1>
 <form id="book">${card(selection)}
 <div class="panel stack summary"><strong>${upper(full(day))} · ${time(start)}</strong>
 ${address()}${manual&&!moving?field('Имя клиента','client','','text','maxlength="80"'):'<p>Клиент: '+esc(moving?.client||state.name)+'</p>'}
 ${phoneField()}
 ${moving?'<p>Прежнее время: '+full(moving.day)+', '+time(moving.start)+'</p>':''}
 <p class="muted">${state.demo?'Тестовый режим. Запись видна только в этой демонстрации.':manual?'Проверьте имя и время перед сохранением.':'Подтверждение придёт в чат BLOOM в MAX. Мы напомним о визите за два дня, накануне и в день записи.'}</p>
 <button class="primary">${moving?'Подтвердить перенос':'Подтвердить запись'}</button></div></form></section>`;
 const input=$('#book [name=phone]');
 if(input)input.oninput=()=>{
  selection.phone=input.value;
  input.removeAttribute('aria-invalid');$('#phoneError').textContent='';
 };
}
async function saveVisit(f){
 if('phone' in f){
  const phone=phoneNumber(f.phone);
  if(!phone&&(!manual||f.phone.trim())){
   const input=$('#book [name=phone]');
   input.setAttribute('aria-invalid','true');
   $('#phoneError').textContent='Проверьте номер. Например, +7 (999) 123-45-67.';
   input.focus();return
  }
  f.phone=phone;
 }
 try{
 state=await api(moving?'move':'book',{...f,manual,service:selection.id,move:moving?.id,
 fromStart:moving?.start,fromDay:moving?.day,day,start,name:selection.name,price:selection.price});
 }catch(e){if(e.status===409){try{await loadSlots(true)}catch{await home()}}throw e}
 frame('success');
 root.innerHTML=`<section class="narrow success">${icon('check')}<h1>${moving?'Запись перенесена':'Запись подтверждена'}</h1>
 <div class="item summary"><strong>${upper(full(day))} · ${time(start)}</strong><p>${esc(selection.name)} · ${money(selection.price)}</p>${address()}</div>
 ${!state.demo&&!manual?'<p class="muted">Отправим детали в чат BLOOM. Если планы изменятся, откройте «Мои записи».</p>':''}
 ${btn(manual?'admin':'mine',manual?'К расписанию':'Мои записи','primary full')}${btn('home','К услугам','plain full')}</section>`;
}
function record(v,admin){
 const phone=phoneNumber(v.phone||'');
 return `<article class="item"><h3 class="visit-heading">${upper(full(v.day))} <span>${time(v.start)}${v.block?'–'+time(v.end):''}</span></h3>
 <div>${esc(v.name)}${v.block?'':' · '+money(v.price)}</div>
 ${admin&&!v.block?'<div class="client"><strong>'+esc(v.client)+'</strong> · '+(v.uid?'MAX ID '+esc(v.uid):'вручную')+'</div><small>Запись подтверждена</small>':''}
 ${phone&&admin&&state.owner?`<a class="call-client" href="tel:${phone}">${icon('phone')} Позвонить · ${phoneText(phone)}</a>`:phone&&!admin?'<p>Телефон: '+phoneText(phone)+'</p>':''}
 ${admin&&state.owner&&v.uid&&!v.block?`<div class="actions contact-actions">${btn('write:'+v.id,'Написать','primary')}${btn('contact:'+v.id,'Получить контакт')}</div>`:''}
 <div class="actions">${v.block?'':btn('move:'+v.id,'Перенести')}${btn('cancel:'+v.id,v.block?'Открыть время':'Отменить запись','danger')}</div></article>`;
}
function mine(){
 manual=false; frame('mine');
 const visits=state.visits.filter(v=>v.uid===state.uid);
 root.innerHTML=`<section class="narrow">${back('home','К услугам')}<h1>Мои записи</h1><div class="stack">
 ${visits.map(v=>record(v,false)).join('')||'<p class="empty">Предстоящих записей пока нет.</p>'}
 ${address()}${btn('home','Записаться','primary')}${newsPanel()}<small>Ваш ID в MAX: ${esc(state.uid)}</small></div></section>`;
}

let mailbox,draft;
function newsPanel(){
 if(!('subscribed' in state))return '';
 return `<section class="panel stack" id="news"><h3>Новости и акции BLOOM</h3>
 <p>${state.subscribed?'Вы получаете новости студии в MAX.':'Хотите получать в MAX новости студии, акции и свободные окошки?'}</p>
 ${state.subscribed?btn('news:off','Отписаться'):btn('news:on','Подписаться на новости')}
 <small>Подписка не влияет на напоминания о визитах. Отписаться можно здесь или командой /stop в чате.</small></section>`;
}
const mailTime=t=>t.slice(0,10).split('-').reverse().join('.')+' в '+t.slice(11,16)+' МСК';
function mailPanel(){
 const {audience,campaigns,now}=mailbox;
 return `<div class="panel stack"><div class="between"><h3>Подписчики: ${audience}</h3>${btn('tab:mail','Обновить')}</div>
 <p class="muted">Новости приходят только тем, кто подписался в «Моих записях» или через кнопку «Новости и акции» в чате.</p>
 ${btn('compose','+ Создать рассылку','primary')}</div>
 ${campaigns.length?'<h3>План и история</h3>':''}
 ${campaigns.map(c=>{
 const n=c.counts,active=n.waiting||n.sending;
 const status=c.stopped?'Остановлена':active?(c.due>now?'Запланирована':'В очереди'):'Завершена';
 return `<article class="item stack mail-item"><strong>${status} · ${mailTime(c.due)}</strong>
 <p class="mail-body">${esc(c.body)}</p>
 <small>${c.photo?'С картинкой · ':''}Принято MAX: ${n.sent||0} · В очереди: ${(n.waiting||0)+(n.sending||0)}
 ${n.failed?' · Ошибок: '+n.failed:''}${n.unknown?' · Без подтверждения: '+n.unknown:''}${n.skipped?' · Пропущено: '+n.skipped:''}</small>
 ${n.waiting?btn('stopMail:'+c.id,c.due>now?'Отменить рассылку':'Остановить','danger'):''}</article>`;
 }).join('')}`;
}
async function encodePhoto(file){
 if(!file||file.size>20*1024*1024||!/^image\/(jpeg|png|webp)$/i.test(file.type))throw Error();
 const reader=new FileReader();
 const img=new Image();
 img.src=await new Promise((ok,fail)=>{
  reader.onload=()=>ok(reader.result);reader.onerror=fail;reader.readAsDataURL(file);
 });
 await img.decode();
 const canvas=document.createElement('canvas'),ctx=canvas.getContext('2d');
 for(const edge of [1440,1080,800,540]){
  const scale=Math.min(1,edge/Math.max(img.naturalWidth,img.naturalHeight));
  canvas.width=Math.max(1,Math.round(img.naturalWidth*scale));
  canvas.height=Math.max(1,Math.round(img.naturalHeight*scale));
  ctx.fillStyle='#fff';ctx.fillRect(0,0,canvas.width,canvas.height);
  ctx.drawImage(img,0,0,canvas.width,canvas.height);
  const url=canvas.toDataURL('image/jpeg',.85);
  if(url.startsWith('data:image/jpeg;')&&url.length<675000)return url;
 }
 throw Error();
}
function compose(){
 draft=null;
 frame('compose');
 root.innerHTML=`<section class="narrow">${back('tab:mail','К рассылкам')}<h1>Новая рассылка</h1>
 <form id="compose" class="panel">
 <label class="field">Сообщение<textarea name="message" rows="5" maxlength="3000" required placeholder="Например: завтра в 15:00 освободилось время на маникюр."></textarea></label>
 <div class="stack"><label class="field">Картинка · необязательно
 <span class="photo-pick"><span id="photoLabel">+ Выбрать картинку</span><input id="photo" type="file" aria-label="Выбрать картинку" accept="image/jpeg,image/png,image/webp"></span></label>
 <small>JPG, PNG или WebP до 20 МБ</small>
 <img class="mail-cover" id="cover" hidden alt="Выбранная картинка">
 <button id="removePhoto" hidden type="button" class="plain" data-go="removeImage">Убрать картинку</button></div>
 <fieldset class="mail-when"><legend>Когда отправить?</legend>
 <label><input type="radio" name="timing" value="now" checked> Сейчас</label>
 <label><input type="radio" name="timing" value="later"> Запланировать</label></fieldset>
 <div id="later" hidden><label class="field">Дата и время по Москве<input name="when" type="datetime-local" min="${mailbox.now.slice(0,16)}" disabled></label>
 <small>До 90 дней вперёд. Если сервер спит, отправка начнётся при пробуждении. Плановые запуски: 08:00, 09:00, 13:00 и 17:00 МСК.</small></div>
 <button class="primary">Предпросмотр</button></form></section>`;
 const form=$('#compose'),input=$('#photo'),image=$('#cover'),remove=$('#removePhoto'),preview=form.querySelector('.primary');
 form.onchange=()=>{
  const later=form.elements.timing.value==='later';
  $('#later').hidden=!later;form.elements.when.disabled=!later;form.elements.when.required=later;
 };
 input.onchange=async()=>{
  image.hidden=remove.hidden=preview.disabled=true;
  $('#photoLabel').textContent='Подготовка фото…';
  image.removeAttribute('src');input.disabled=true;
  try{
   if(input.files[0]){image.src=await encodePhoto(input.files[0]);image.hidden=remove.hidden=false}
  }catch{input.value='';notify('Не удалось открыть фото. Выберите JPG, PNG или WebP до 20 МБ.')}
  finally{preview.disabled=input.disabled=false;$('#photoLabel').textContent=image.hidden?'+ Выбрать картинку':'Заменить картинку'}
 };
}
async function previewMail(form){
 if($('#photo').disabled)return;
 const message=form.elements.message.value.trim();
 if(!message){notify('Введите сообщение.');return}
 const when=form.elements.timing.value==='now'?'now':form.elements.when.value;
 mailbox=await api('mailList');
 if(when!=='now'&&when<=mailbox.now.slice(0,16)){notify('Укажите будущее время по Москве.');return}
 const photo=$('#cover').getAttribute('src')||'';
 const id=Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('');
 draft={id,message,when,photo,audience:mailbox.audience,confirmed:true};
 const live=when==='now';
 popup('mailCreate','Предпросмотр',`<div class="mail-preview stack">
 ${photo?'<img class="mail-cover" alt="Фото рассылки" src="'+photo+'">':''}
 <p class="mail-body">${esc(message)}</p>
 <span>Записаться</span><span>Настроить подписку</span></div>
 <strong>Подписчиков: ${mailbox.audience}<br>${live?'Отправка сразу после подтверждения':mailTime(when)}</strong>
 ${mailbox.audience?'':'<p>Пока нет подписчиков. Отправка недоступна.</p>'}
 ${state.demo?'<small>Демо: сообщения не отправляются.</small>':''}`,live?'Отправить сейчас':'Запланировать');
 $('#mailCreate .primary').disabled=!mailbox.audience;
}

function admin(){
 if(!state.admin){mine();return}
 manual=true; frame('admin');
 const count=state.visits.filter(v=>!v.block).length;
 const tabs={schedule:'Заявки ('+count+')',catalog:'Услуги',hours:'График'};
 if(state.owner&&'subscribed' in state)tabs.mail='Рассылки';
 if(state.owner&&state.allowStaff)tabs.access='Доступ';
 if(!tabs[tab])tab='schedule';
 let html='';
 if(tab==='schedule'){
 html=`<div class="actions">${btn('manual','+ Записать клиента','primary')}${btn('block','Закрыть время')}${btn('admin','Обновить')}</div>
 ${count?'':'<p class="empty">Предстоящих заявок пока нет.</p>'}
 ${state.visits.map(v=>record(v,true)).join('')}`;
 }else if(tab==='mail'){
 html=mailPanel();
 }else if(tab==='catalog'){
 html=btn('edit','+ Добавить услугу','primary')+state.services.map(s=>`<article class="item"><b>${esc(s.name)}</b>
 <p class="muted">${money(s.price)} · ${s.active?'В каталоге':'Скрыта'}</p>
 <div class="actions">${btn('edit:'+s.id,'Изменить')}${btn('activate:'+s.id,s.active?'Скрыть':'Вернуть',s.active?'danger':'plain')}</div></article>`).join('');
 }else if(tab==='hours'){
 html=`<form class="panel" id="hours"><h3>Рабочие дни</h3><div class="checks">${days.map((d,i)=>`<label><input type="checkbox" name="days" value="${i}" ${state.days.includes(i)?'checked':''}>${d}</label>`).join('')}</div>
 <div class="pair">${selectTime('Начало','opening',state.opening,30)}${selectTime('Конец','closing',state.closing,30)}</div>
 <small>Часовой пояс: ${esc(state.zone)}. Уже созданные записи сохранятся. Чтобы закрыть конкретную дату, нажмите «Закрыть время» в разделе «Заявки».</small>
 <button class="primary">Сохранить график</button></form>`;
 }else{
 html=`<form class="panel" id="access"><h3>Назначить администратора</h3>
 <p>Попросите сотрудника открыть «Мои записи» и сообщить свой ID из MAX. Администратор увидит все записи и сможет менять прайс и расписание.</p>
 ${field('ID сотрудника','uid','','text','inputmode="numeric" pattern="[0-9]{1,19}"')}<button class="primary">Дать доступ</button></form>
 ${state.staff.map(id=>`<div class="item between">ID ${esc(id)}${btn('remove:'+id,'Забрать доступ','danger')}</div>`).join('')}`;
 }
 root.innerHTML=`<section class="narrow">${back('home','К услугам')}<h1>Админ-панель</h1><div class="stack">
 <div class="actions">${Object.keys(tabs).map(t=>btn('tab:'+t,tabs[t],'tab'+(tab===t?' on':''))).join('')}</div>${html}</div></section>`;
}
function selectTime(label,name,selected,step){
 return `<label class="field">${label}<select name="${name}">${Array.from({length:1440/step+1},(_,i)=>`<option value="${i*step}" ${selected===i*step?'selected':''}>${time(i*step)}</option>`).join('')}</select></label>`;
}
function popup(action,title,content,label='Сохранить'){
 dialog.innerHTML=`<h2>${title}</h2><form id="${action}">${content}<p role="alert" class="error" id="problem"></p>
 <div class="actions"><button class="primary">${label}</button>${btn('close','Назад')}</div></form>`;
 dialog.showModal();
}
function edit(id){
 const s=service(id)||{group};
 popup('service',id?'Изменить услугу':'Новая услуга',`<input type="hidden" name="id" value="${id||''}">
 ${field('Название','name',s.name,'text','maxlength="100"')}
 <label class="field">Категория<select name="group">${state.groups.map((g,i)=>`<option value="${i}" ${s.group===i?'selected':''}>${esc(g)}</option>`).join('')}</select></label>
 ${field('Цена, ₽','price',s.price,'number','min="0" max="999999"')}`);
}
async function home(){
 state=await api('state');manual=false;query='';group=state.services.find(s=>s.active)?.group??0;services();
}
async function click(action,id){
 switch(action){
 case 'close':dialog.close();break;
 case 'home':await home();break;
 case 'services':services();break;
 case 'manual':manual=true;query='';services();break;
 case 'group':group=+id;query='';services();break;
 case 'pick':selection={...service(id)};moving=null;await loadSlots();break;
 case 'when':when();break;
 case 'prev':case 'next':{
  const d=date(month+'-01');d.setMonth(d.getMonth()+(action==='next'?1:-1));month=d.getFullYear()+'-'+pad(d.getMonth()+1);
  const items=Object.keys(calendar).filter(x=>x.startsWith(month));
  day=items.find(x=>calendar[x].some(t=>t[1]))||items[0];start=null;drawCalendar();break;
 }
 case 'date':day=id;start=null;drawCalendar();$('#time').scrollIntoView({block:'nearest'});break;
 case 'slot':start=+id;drawSlots();$('[data-go="continue"]').scrollIntoView({block:'nearest'});break;
 case 'continue':if(state.preview)notify('Онлайн-запись пока закрыта.');else if(start!==null)confirmPage();break;
 case 'mine':state=await api('state');mine();break;
 case 'admin':state=await api('state');tab='schedule';admin();break;
 case 'tab':
  if(id==='schedule')state=await api('state');
  if(id==='mail')mailbox=await api('mailList');
  tab=id;admin();break;
 case 'news':
  Object.assign(state,await api('news',{enabled:id==='on'}));
  $('#news').outerHTML=newsPanel();
  notify(state.subscribed?'Вы подписались на новости BLOOM.':'Новости отключены. Напоминания о визитах останутся.');break;
 case 'compose':compose();break;
 case 'removeImage':$('#photo').value='';$('#photoLabel').textContent='+ Выбрать картинку';$('#cover').hidden=true;$('#cover').removeAttribute('src');$('#removePhoto').hidden=true;break;
 case 'stopMail':
  popup('mailCancel','Остановить рассылку?',`<input type="hidden" name="id" value="${esc(id)}"><p>Бот отменит оставшиеся отправки. Уже отправленные сообщения останутся в чатах.</p>`,'Остановить');break;
 case 'activate':state=await api('activate',{id,active:!service(id).active});admin();break;
 case 'edit':edit(id);break;
 case 'remove':state=await api('access',{uid:id,grant:false});admin();break;
 case 'contact':{
  const sent=await api('contact',{id});
  if(sent.demo){notify('Демо: сообщение не отправлялось.');break}
  popup('openchat','Ссылка в чате BLOOM','<p>Нажмите на имя клиента в сообщении от бота, чтобы открыть профиль MAX.</p>',web?.close?'Перейти в чат':'Понятно');
  break;
 }
 case 'write':{
  const v=visit(id);
  popup('write','Написать клиенту',`<input type="hidden" name="id" value="${esc(id)}"><strong>${esc(v.client)}</strong>
  <p>${upper(full(v.day))} · ${time(v.start)}</p>
  <label class="field">Сообщение<textarea rows="4" name="message" maxlength="1000" required placeholder="Здравствуйте!"></textarea></label>
  <small>Сообщение придёт клиенту от бота BLOOM. Для личной переписки нажмите «Получить контакт» в заявке.</small>`,'Отправить в MAX');
  break;
 }
 case 'move':moving=visit(id);selection={...moving,id:moving.service};await loadSlots();break;
 case 'cancel':{
 const v=visit(id);
 popup('cancel',v.block?'Открыть время?':'Отменить запись?',`<input name="id" type="hidden" value="${id}"><p>${esc(v.name)}<br>${upper(full(v.day))} · ${time(v.start)}</p>`,v.block?'Открыть':'Да, отменить');break;
 }
 case 'block':popup('block','Закрыть время',field('Дата','day',state.today,'date',`min="${state.today}" max="${state.last}"`)+
 `<div class="pair">${selectTime('С','start',state.opening,15)}${selectTime('До','end',state.closing,15)}</div><small>Для выходного оставьте интервал на весь рабочий день.</small>`,'Закрыть время');break;
 }
}
async function submit(form){
 const action=form.getAttribute("id"), data=new FormData(form), p=Object.fromEntries(data);
 if(action==='compose'){await previewMail(form);return}
 if(action==='mailCreate'||action==='mailCancel'){
  mailbox=await api(action,action==='mailCreate'?draft:p);
  dialog.close();tab='mail';admin();
  notify(action==='mailCancel'?'Рассылка остановлена.':state.demo?'Демо: реальной отправки нет.':draft.when==='now'?'Рассылка в очереди.':'Рассылка запланирована.');
  draft=null;return
 }
 if(action==='book'){await saveVisit(p);return}
 if(action==='openchat'){dialog.close();web?.close?.();return}
 if(action==='write'){
  if(!p.message.trim()){notify('Введите сообщение.');return}
  const sent=await api('write',p);dialog.close();
  notify(sent.demo?'Демо: сообщение не отправлялось.':'Сообщение отправлено в MAX.');return
 }
 for(const k of ['opening','closing','price','group','start','end'])if(k in p)p[k]=Number(p[k]);
 if(action==='access')p.grant=true;
 if(action==='hours')p.days=data.getAll('days').map(Number);
 state=await api(action,p);dialog.close();
 if(page==='mine')mine();else admin();
 notify(action==='cancel'?'Расписание обновлено':'Сохранено');
}
async function run(fn){
 if(pending)return;
 pending=true;root.setAttribute('aria-busy','true');
 try{await fn()}catch(err){
 const message=err.status?err.message:'Нет связи с сервером. Проверьте подключение и повторите попытку.';
 if(!state||err.status===401)root.innerHTML=`<div class="empty stack"><p>${esc(message)}</p>${btn('home','Обновить')}</div>`;
 else notify(message);
 }finally{pending=false;root.removeAttribute('aria-busy')}
}
document.addEventListener('click',e=>{
 const button=e.target.closest('[data-go]');
 if(button&&!button.disabled)run(()=>click(...button.dataset.go.split(':')));
});
document.addEventListener('submit',e=>{e.preventDefault();run(()=>submit(e.target))});
web?.ready?.();
web?.BackButton?.onClick?.(()=>run(async()=>{
 if(dialog.open)dialog.close();
 else if(page==='confirm')when();
 else if(page==='when'&&!moving)services();
 else if(manual&&page!=='admin')admin();
 else await home();
}));
run(async()=>{
 state=await api('state');
 group=state.services.find(s=>s.active)?.group??0;
 const entry=web?.initDataUnsafe?.start_param||'';
 if(entry==='mail'&&state.owner&&'subscribed' in state)await click('tab','mail');
 else if(entry==='news'&&'subscribed' in state){mine();$('#news').scrollIntoView({block:'center'})}
 else if(!state.preview&&entry.startsWith('move_')){
  const item=visit(entry.slice(5));
  if(item&&item.uid===state.uid&&!item.block){
   try{await click('move',item.id)}catch(err){mine();notify(err.message)}
  }else{mine();notify('Запись уже недоступна. Проверьте список визитов.')}
 }
 else if(!state.preview&&entry==='mine')mine();
 else if(state.admin&&entry!=='new')admin();
 else services();
});
