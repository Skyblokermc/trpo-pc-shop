
const $=id=>document.getElementById(id),put=(id,val)=>$(id).textContent=val;
let user=null,inc=null,heroes=[],id=null;
const names={NEW:'Новое',IN_PROGRESS:'В работе',HERO_ON_SITE:'Герой на месте',RESOLVED:'Устранено',REJECTED:'Отклонено',LOW:'Низкий',HIGH:'Высокий',MEDIUM:'Средний',CRITICAL:'Критический'};
async function api(method,path,body,show=true){
 const headers=user?{'X-User-Id':user.id}:{};
 if(body)headers['Content-Type']='application/json';
 const r=await fetch('/api/v1'+path,{method,headers,body:JSON.stringify(body)}),j=await r.json();
 if(show||!r.ok){put('code',r.status);$('trace').classList.toggle('error',!r.ok);
 $('trace').open=!r.ok||path==='/operators'||method==='DELETE';
 put('note',r.ok?'':j.error.message);
 put('route',method+' /api/v1'+path);put('result',JSON.stringify(j,null,2));$('result').scrollTop=0}
 if(!r.ok)throw Error(j.error.message);
 return j.data
}
function draw(){
 const h=heroes.find(a=>a.id===$('hero').value),r=inc?.responses?.find(x=>x.hero.id===h?.id),s=inc?.status;
 put('current',inc?.title||'Выберите заявку');put('state',names[s]||'—');put('place',inc?.district||'');
 $('state').dataset.status=s||'';
 $('level').dataset.danger=inc?.dangerLevel||'';
 put('level',s?names[inc.dangerLevel]+' уровень опасности':'');
 $('metric').parentNode.style.setProperty('--rating',(h?.rating||0)+'%');
 put('role',({USER:'Пользователь',OPERATOR:'Оператор',ADMIN:'Администратор'})[user?.role]||'');
 put('metric',h?.rating==null?'—':h.rating+'%');put('spec',h?.specializations.map(x=>x.name).join(' · ')||'');
 put('resp',r?'Отклик · '+r.result:'Герой не назначен');
 const staff=['ADMIN','OPERATOR'].includes(user?.role);
 for(const [k,v] of Object.entries({create:user,start:staff&&s==='NEW',remove:s&&(user?.role==='ADMIN'||(user?.id===inc.createdBy&&s==='NEW')),assign:staff&&s&&!['RESOLVED','REJECTED'].includes(s)&&h?.isAvailable&&!r,arrive:staff&&s==='IN_PROGRESS'&&inc.responses.length,success:staff&&r?.result==='IN_PROGRESS',resolve:staff&&s==='HERO_ON_SITE'&&inc.responses.length}))$(k).disabled=!v;
 $('auth').hidden=!!user;$('tools').hidden=!user;put('who',user?user.fullName+' · '+user.role:'Гость')
}
async function load(show=false){
 const list=await api('GET','/incidents',undefined,show);
 heroes=await api('GET','/heroes',undefined,false);
 const sel=$('hero'),prior=sel.value;sel.replaceChildren();
 heroes.forEach(h=>sel.add(new Option(h.name+(h.isAvailable==null?'':h.isAvailable?' · свободен':' · занят'),h.id,false,prior?h.id===prior:h.name==='Найтвинг')));
 if(!list.some(a=>a.id===id))id=list[0]?.id;
 inc=id?await api('GET','/incidents/'+id,undefined,false):null;
 $('feed').replaceChildren();
 put('count',list.length);
 for(const x of list){
 const b=document.createElement('button'),sub=document.createElement('small');
 const title=document.createElement('span'), status=document.createElement('span');
 const icon=/пожар/i.test(x.title)?'fire':/освещ|электр/i.test(x.title)?'bolt':/порт/i.test(x.title)?'box':/химик/i.test(x.title)?'flask':'guard';
 b.innerHTML='<svg aria-hidden="true"><use href="#'+icon+'"/></svg>';
 title.textContent=x.title;title.className='item';
 sub.textContent=x.district+' · '+names[x.dangerLevel]+' уровень';
 status.textContent=names[x.status];status.className='status';status.dataset.status=x.status;
 title.append(sub);b.append(title,status);b.dataset.danger=x.dangerLevel;
 b.className=x.id===id?'active':'';
 b.setAttribute('aria-pressed',String(x.id===id));
 b.onclick=async()=>{id=x.id;await api('GET','/incidents/'+id);await load()};$('feed').append(b)}
 draw()
}
$('auth').onsubmit=async e=>{e.preventDefault();user=await api('POST','/auth/login',{email:$('email').value,password:$('pw').value});$('pw').value='';await load()};
$('exit').onclick=async()=>{await api('POST','/auth/logout');user=null;await load()};
$('ops').onclick=()=>api('GET','/operators');$('hero').onchange=draw;$('refresh').onclick=()=>load(true);
$('create').onclick=async()=>{id=(await api('POST','/incidents',{title:$('title').value,description:$('title').value,district:$('district').value,dangerLevel:$('danger').value})).id;await load();$('feed').scrollTop=0};
for(const [k,status] of Object.entries({start:'IN_PROGRESS',arrive:'HERO_ON_SITE',resolve:'RESOLVED'}))$(k).onclick=async()=>{await api('PATCH','/incidents/'+id+'/status',{status});await load()};
$('assign').onclick=async()=>{await api('POST','/incidents/'+id+'/responses',{heroId:$('hero').value});await load()};
$('success').onclick=async()=>{const r=inc.responses.find(x=>x.hero.id===$('hero').value);await api('PATCH','/incidents/'+id+'/responses/'+r.id,{result:'SUCCESS',report:'Работы выполнены'});await load()};
$('remove').onclick=async()=>{if(confirm('Удалить выбранное происшествие вместе с откликами?')){await api('DELETE','/incidents/'+id);await load()}};
window.onunhandledrejection=e=>{e.preventDefault();if(e.reason instanceof TypeError){put('result',e.reason.message);put('note','Сбой запроса');$('trace').open=true}};
load(true)
