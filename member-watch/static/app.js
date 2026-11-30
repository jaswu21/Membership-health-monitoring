const STATUSES=['Active','Renewal due','At risk','Pending cancellation','On hold','Cancelled'];
const STAT_CLS={'Active':'ok','Renewal due':'warn','At risk':'bad','Pending cancellation':'bad','On hold':'na','Cancelled':'na'};
const RISK={'High':0,'Elevated':1,'Watch':2,'Stable':3,'Not assessed':4};
const SECS=[['big_moves','Big moves'],['news','In the news'],['china','China activity'],['challenges','Challenges and risks'],['budget','Budget and financials'],['people','People and HR']];
const SECNAME=Object.fromEntries(SECS);
const riskCls=v=>({'High':'p-bad','Elevated':'p-warn','Watch':'p-slate','Stable':'p-ok'}[v]||'p-na');
const impCls=v=>({'Retention risk':'p-bad','Opportunity':'p-ok'}[v]||'p-na');
const $=id=>document.getElementById(id);
const el=(tag,cls,text)=>{const e=document.createElement(tag);if(cls)e.className=cls;if(text!=null)e.textContent=text;return e};
const MON=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
const dLong=s=>{const m=/^(\d{4})-(\d{2})-(\d{2})/.exec(String(s||''));return m?MON[+m[2]-1]+' '+(+m[3])+', '+m[1]:String(s||'')};
const today=()=>{const d=new Date();return d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0')};
const qOf=s=>{const m=/^(\d{4})-(\d{2})/.exec(String(s||''));return m?m[1]+'-Q'+Math.ceil(+m[2]/3):''};
const items=(m,k)=>Array.isArray(m.intel&&m.intel[k])?m.intel[k]:[];
const total=m=>SECS.reduce((n,[k])=>n+items(m,k).length,0);
const added=it=>String(it.added||it.date||'');
const hostOf=u=>{try{return new URL(u).hostname.replace(/^www\./,'')}catch(e){return ''}};

let members=[],ready=false,seen={},sweepInfo=null,sweepRunning=false,sweepTime='06:30',sweepTz='America/New_York';
const archive={};
const ui={view:'m',status:'',unreadOnly:false,q:'',risk:'',sort:'new',limit:25,open:new Set(),sec:new Map(),archOpen:new Set(),pending:false,quarter:'',qData:null,readShown:new Set()};
const pendingRead=new Set();
STATUSES.forEach(s=>{$('a-status').appendChild(el('option',null,s))});

/* ---------- server calls ---------- */
const who=()=>{try{return localStorage.getItem('mw_name')||''}catch(e){return ''}};
async function api(path,opts){
  opts=opts||{};
  const h={'X-Requested-With':'fetch','X-Editor':who()||'Staff'};
  if(opts.body){h['Content-Type']='application/json'}
  const r=await fetch(path,{method:opts.method||'GET',headers:h,body:opts.body?JSON.stringify(opts.body):undefined,credentials:'same-origin'});
  let data=null;try{data=await r.json()}catch(e){}
  if(!r.ok){const err=new Error((data&&data.error)||('Request failed ('+r.status+')'));err.status=r.status;throw err}
  return data;
}
async function load(){
  try{
    const d=await api('/api/state');
    members=d.members;seen=d.seen||{};sweepInfo=d.sweep;sweepRunning=!!d.running;sweepTime=d.sweep_time;sweepTz=d.sweep_tz;
    ready=true;showNote('');renderAll();
  }catch(e){showNote('Could not reach the server. What is shown may be out of date.');ready=true;renderAll()}
}
function showNote(t){const n=$('loadnote');n.textContent=t;n.hidden=!t}

const newCount=m=>{const s=seen[m.id]||'';let n=0;SECS.forEach(([k])=>items(m,k).forEach(it=>{if(added(it)>s)n++}));return n};
const isNewItem=(m,it)=>added(it)>(seen[m.id]||'');
const latestAdded=m=>{let x='';SECS.forEach(([k])=>items(m,k).forEach(it=>{if(added(it)>x)x=added(it)}));return x};

let seenTimer=null,seenQueue={};
function markSeen(map){
  Object.assign(seen,map);Object.assign(seenQueue,map);
  clearTimeout(seenTimer);
  seenTimer=setTimeout(async()=>{const q=seenQueue;seenQueue={};try{await api('/api/seen',{method:'POST',body:{updates:q}})}catch(e){}},600);
}
function flushRead(){if(!pendingRead.size)return;const t=today(),o={};pendingRead.forEach(id=>{o[id]=t});pendingRead.clear();markSeen(o);renderTop()}

/* ---------- header / digest ---------- */
function nextRunText(){return 'Updates run every morning at '+sweepTime+' ('+sweepTz.replace('_',' ')+')'}
function renderHeader(){
  const s=sweepInfo;
  $('asof').textContent=s&&s.run_date?dLong(s.run_date):'No update yet';
  const d=$('sweepline');d.replaceChildren();
  if(sweepRunning){d.textContent='Update running now…';return}
  if(s){
    const bits=[s.members_checked+' members checked',s.items_added+' new items'];
    if(s.rejected)bits.push(s.rejected+' dropped (source could not be confirmed)');
    if(s.status==='failed'||s.status==='partial')bits.push('some members failed');
    d.textContent=bits.join(' · ')+'. '+nextRunText()+'.';
    if(s.errors){d.title=s.errors}
  }else d.textContent=nextRunText()+'.';
}
function renderTop(){
  renderHeader();
  const unread=members.filter(m=>newCount(m)>0);
  const box=$('tiles');box.replaceChildren();
  const mk=(label,n,cls,on,fn)=>{const t=el('button','tile');t.type='button';t.setAttribute('aria-pressed',on?'true':'false');t.append(el('span','n '+(cls||''),String(n)),el('span','l',label));t.onclick=fn;return t};
  box.appendChild(mk('New updates',unread.length,unread.length?'gold':'',ui.unreadOnly,()=>{ui.unreadOnly=!ui.unreadOnly;ui.status='';ui.limit=25;renderTop();renderRoster()}));
  box.appendChild(mk('All members',members.length,'',!ui.unreadOnly&&!ui.status,()=>{ui.status='';ui.unreadOnly=false;ui.limit=25;renderTop();renderRoster()}));
  STATUSES.forEach(s=>{const n=members.filter(m=>m.status===s).length;box.appendChild(mk(s,n,STAT_CLS[s]==='na'?'':STAT_CLS[s],ui.status===s,()=>{ui.status=ui.status===s?'':s;ui.unreadOnly=false;ui.limit=25;renderTop();renderRoster()}))});
  const dg=$('digest');dg.replaceChildren();
  if(!ready||!unread.length)return;
  const flat=[];unread.forEach(m=>SECS.forEach(([k,l])=>items(m,k).forEach(it=>{if(isNewItem(m,it))flat.push({m,k,l,it})})));
  flat.sort((a,b)=>added(b.it).localeCompare(added(a.it))||(RISK[a.m.risk_level]??4)-(RISK[b.m.risk_level]??4));
  const w=el('div','digest');
  const h=el('div','row');h.style.justifyContent='space-between';
  const ht=el('div');ht.append(el('b',null,'New since you last looked: '),document.createTextNode(flat.length+(flat.length===1?' item':' items')+' across '+unread.length+(unread.length===1?' member':' members')));
  const mr=el('button','btn ghost sm','Mark all as read');mr.type='button';mr.onclick=()=>{const t=today(),o={};members.forEach(m=>{o[m.id]=t});markSeen(o);renderAll()};
  h.append(ht,mr);w.appendChild(h);
  flat.slice(0,8).forEach(({m,l,it})=>{
    const r=el('div','drow');r.appendChild(el('span','who',m.company));
    const wh=el('span','what');if(it.impact)wh.appendChild(el('span','pill '+impCls(it.impact),it.impact));
    wh.append(document.createTextNode(' '+l+': '+(it.title||'')+' '));r.appendChild(wh);
    const ob=el('button','btn ghost sm','Open card');ob.type='button';ob.onclick=()=>openCard(m.id);r.appendChild(ob);w.appendChild(r);
  });
  if(flat.length>8)w.appendChild(el('span','rep','And '+(flat.length-8)+' more, shown on the member cards below.'));
  dg.appendChild(w);
}
function openCard(id){
  ui.view='m';setView();ui.unreadOnly=false;ui.status='';ui.q='';$('f-q').value='';ui.open.add(id);
  const m=members.find(x=>x.id===id);
  if(m&&newCount(m)>0){ui.readShown.add(id);pendingRead.add(id);setTimeout(flushRead,400)}
  renderTop();renderRoster();
  setTimeout(()=>{const n=document.getElementById('m-'+id);if(n)n.scrollIntoView({behavior:'smooth',block:'start'})},60);
}
function renderAll(){renderTop();renderRoster();if(ui.view==='q')renderQuarter()}

/* ---------- items and source badges ---------- */
function sourceBadge(it){
  if(it.verified==='page')return el('span','pill p-ok','✓ Source checked');
  if(it.verified==='search')return el('span','pill p-warn','Link from search');
  if(it.verified==='broken')return el('span','pill p-bad','Link no longer opens');
  return el('span','pill p-na','Not yet checked');
}
function itemNode(m,k,it,opts){
  const isnew=!opts.archived&&isNewItem(m,it)&&!ui.readShown.has(m.id);
  const d=el('div','item'+(isnew?' isnew':''));
  const t=el('div','itop');
  if(isnew)t.appendChild(el('span','newpill','New'));
  if(it.impact)t.appendChild(el('span','pill '+impCls(it.impact),it.impact));
  if(opts.archived)t.appendChild(el('span','pill p-na',SECNAME[it.category]||it.category||''));
  if(it.date)t.appendChild(el('span','d',dLong(it.date)));
  d.appendChild(t);
  d.appendChild(el('h4','it',it.title||''));
  if(it.summary)d.appendChild(el('p','is',it.summary));
  if(it.why){const w=el('p','why');w.append(el('b',null,'Why it matters: '),document.createTextNode(it.why));d.appendChild(w)}
  const r=el('div','irow');
  const u=String(it.url||'');
  if(/^https:\/\//.test(u)){
    const a=el('a','src',(it.source?it.source+' · ':'')+hostOf(u)+' ↗');a.href=u;a.target='_blank';a.rel='noopener noreferrer';r.appendChild(a);
  }
  const b=sourceBadge(it);if(it.verify_note)b.title=it.verify_note+(it.verified_at?' (checked '+dLong(it.verified_at)+')':'');r.appendChild(b);
  if(opts.archived)r.appendChild(el('span','rep','Archived '+dLong(it.archived_on)));
  else{const ab=el('button','btn ghost sm','Move to archive');ab.type='button';ab.onclick=()=>archiveItem(m,it,ab);r.appendChild(ab)}
  d.appendChild(r);return d;
}
async function archiveItem(m,it,btn){
  btn.disabled=true;btn.textContent='Archiving…';
  try{await api('/api/items/'+encodeURIComponent(it.id)+'/archive',{method:'POST',body:{}});delete archive[m.id];await load()}
  catch(e){btn.disabled=false;btn.textContent='Could not archive'}
}
async function loadArchive(m){
  if(archive[m.id]&&archive[m.id].state!=='error')return;
  archive[m.id]={state:'loading',items:[]};renderRoster();
  try{const d=await api('/api/members/'+encodeURIComponent(m.id)+'/archive');archive[m.id]={state:'ok',items:d.items}}
  catch(e){archive[m.id]={state:'error',items:[]}}
  renderRoster();
}

/* ---------- roster ---------- */
function field(label,node,wide){const l=el('label',wide?'wide':'');l.append(document.createTextNode(label),node);return l}
function renderRoster(){
  const root=$('roster');
  if(root.contains(document.activeElement)&&document.activeElement.matches('input,textarea,select')){ui.pending=true;return}
  ui.pending=false;root.replaceChildren();
  if(!ready){root.appendChild(el('p','empty','Loading members…'));return}
  const q=ui.q.trim().toLowerCase();
  let rows=members.filter(m=>(!ui.status||m.status===ui.status)&&(!ui.unreadOnly||newCount(m)>0)&&(!ui.risk||(m.risk_level||'Not assessed')===ui.risk)&&(!q||((m.company||'')+' '+(m.owner||'')+' '+(m.board_rep||'')).toLowerCase().includes(q)));
  const rk=m=>RISK[m.risk_level]??4;
  rows.sort((a,b)=>{
    if(ui.sort==='name')return String(a.company).localeCompare(String(b.company));
    if(ui.sort==='renewal')return String(a.renewal_date||'9999').localeCompare(String(b.renewal_date||'9999'))||String(a.company).localeCompare(String(b.company));
    if(ui.sort==='new'){const na=newCount(a)>0?1:0,nb=newCount(b)>0?1:0;if(na!==nb)return nb-na;if(na&&nb){const c=latestAdded(b).localeCompare(latestAdded(a));if(c)return c}}
    return rk(a)-rk(b)||(+b.risk_score||0)-(+a.risk_score||0)||String(a.company).localeCompare(String(b.company));
  });
  window.__shown=rows;
  if(!rows.length){root.appendChild(el('p','empty',members.length?(ui.unreadOnly?'Nothing new. You are caught up.':'No members match these filters.'):'No members yet.'));$('more').hidden=true;return}
  rows.slice(0,ui.limit).forEach(m=>root.appendChild(card(m)));
  const left=rows.length-ui.limit;$('more').hidden=left<=0;$('more').textContent='Show more ('+left+' left)';
}
function card(m){
  const open=ui.open.has(m.id);const n=newCount(m);const nc=n>0&&!ui.readShown.has(m.id);
  const c=el('article','card'+(nc?' unread':''));c.id='m-'+m.id;
  const btn=el('button','cbtn');btn.type='button';btn.setAttribute('aria-expanded',open?'true':'false');
  btn.onclick=()=>{
    if(open){ui.open.delete(m.id);flushRead();ui.readShown.delete(m.id)}
    else{ui.open.add(m.id);if(n>0){ui.readShown.add(m.id);pendingRead.add(m.id);setTimeout(flushRead,400)}}
    renderTop();renderRoster();
  };
  btn.appendChild(el('span','chev','▶'));
  const main=el('div','cmain');
  const top=el('div','top');const left=el('div');
  left.appendChild(el('div','co',m.company));
  const bits=[m.board_rep,m.sector,m.owner?'Owner: '+m.owner:''].filter(Boolean).join(' · ');
  if(bits)left.appendChild(el('div','rep',bits));
  const pills=el('div','pills');
  if(nc)pills.appendChild(el('span','newpill',n+' new'));
  pills.append(el('span','pill p-'+(STAT_CLS[m.status]||'na'),m.status||'Active'),el('span','pill '+riskCls(m.risk_level),m.risk_level||'Not assessed'));
  top.append(left,pills);main.appendChild(top);
  if(m.headline)main.appendChild(el('p','head1',m.headline));
  else if(!total(m))main.appendChild(el('p','head1 rep','Not researched yet.'));
  const chips=el('div','chips');
  SECS.forEach(([k,l])=>{const cnt=items(m,k).length;if(cnt){const ch=el('span','chip');ch.append(document.createTextNode(l+' '),el('b',null,String(cnt)));chips.appendChild(ch)}});
  if(chips.children.length)main.appendChild(chips);
  btn.appendChild(main);c.appendChild(btn);
  if(!open)return c;
  const body=el('div','body');
  const tools=el('div','bar2');
  const mu=el('button','btn ghost sm','Mark unread');mu.type='button';mu.onclick=()=>{ui.readShown.delete(m.id);markSeen({[m.id]:''});renderTop();renderRoster()};
  tools.appendChild(mu);
  if(m.last_checked)tools.appendChild(el('span','rep','Last researched '+dLong(m.last_checked)));
  body.appendChild(tools);
  if(m.risk_summary||m.next_step||m.activity_summary){
    const v=el('div','view');
    if(m.activity_summary){const x=el('div','vbox');x.append(el('span','lbl','What they are doing'),document.createTextNode(m.activity_summary));v.appendChild(x)}
    if(m.risk_summary){const x=el('div','vbox');x.append(el('span','lbl','Retention view'),document.createTextNode(m.risk_summary));v.appendChild(x)}
    if(m.next_step){const x=el('div','vbox act');x.append(el('span','lbl','Suggested next step'),document.createTextNode(m.next_step));v.appendChild(x)}
    body.appendChild(v);
  }
  SECS.forEach(([k,label])=>{
    const arr=items(m,k).slice().sort((a,b)=>added(b).localeCompare(added(a))||String(b.date||'').localeCompare(String(a.date||'')));
    const key=m.id+'|'+k;const isOpen=ui.sec.has(key)?ui.sec.get(key):arr.length>0;
    const sec=el('div','sec');
    const sb=el('button','sbtn'+(arr.length?'':' zero'));sb.type='button';sb.setAttribute('aria-expanded',isOpen?'true':'false');
    const nn=arr.filter(it=>isNewItem(m,it)&&!ui.readShown.has(m.id)).length;
    sb.append(el('span','chev','▶'),el('span','t',label));
    if(nn)sb.appendChild(el('span','newpill',nn+' new'));
    sb.appendChild(el('span','c',arr.length?arr.length+(arr.length===1?' item':' items'):'Nothing found'));
    sb.onclick=()=>{ui.sec.set(key,!isOpen);renderRoster()};
    sec.appendChild(sb);
    if(isOpen){
      if(!arr.length)sec.appendChild(el('div','none',m.last_checked?'Nothing notable found in public sources.':'Not researched yet.'));
      else arr.forEach(it=>sec.appendChild(itemNode(m,k,it,{})));
    }
    body.appendChild(sec);
  });
  const aOpen=ui.archOpen.has(m.id);const as=archive[m.id];
  const asec=el('div','sec');
  const ab=el('button','sbtn');ab.type='button';ab.setAttribute('aria-expanded',aOpen?'true':'false');
  ab.append(el('span','chev','▶'),el('span','t','Archive'),el('span','c',as&&as.state==='ok'?as.items.length+(as.items.length===1?' item':' items'):'Older items'));
  ab.onclick=()=>{if(aOpen)ui.archOpen.delete(m.id);else{ui.archOpen.add(m.id);loadArchive(m)}renderRoster()};
  asec.appendChild(ab);
  if(aOpen){
    if(!as||as.state==='loading')asec.appendChild(el('div','none','Loading the archive…'));
    else if(as.state==='error')asec.appendChild(el('div','none','Could not load the archive.'));
    else if(!as.items.length)asec.appendChild(el('div','none','Nothing archived yet. Items move here 45 days after they are added.'));
    else as.items.forEach(it=>asec.appendChild(itemNode(m,it.category,it,{archived:true})));
  }
  body.appendChild(asec);
  const rec=el('div','sec');const rh=el('div','sbtn');rh.style.cursor='default';rh.append(el('span','t','Account record (edited by the team)'));rec.appendChild(rh);
  const rb=el('div','item');
  const st=el('select');STATUSES.forEach(s=>{const o=el('option',null,s);if(s===(m.status||'Active'))o.selected=true;st.appendChild(o)});
  const ow=el('input');ow.type='text';ow.value=m.owner||'';ow.placeholder='Account owner';
  const rd=el('input');rd.type='date';rd.value=m.renewal_date||'';
  const br=el('input');br.type='text';br.value=m.board_rep||'';br.placeholder='Main contact / board rep';
  const nt=el('textarea');nt.value=m.notes||'';nt.placeholder='Notes: conversations, concerns, what to do next';
  const form=el('div','form');
  form.append(field('Membership status',st),field('Account owner',ow),field('Renewal date',rd),field('Main contact',br),field('Notes',nt,true));
  rb.appendChild(form);
  const row=el('div','row');const save=el('button','btn','Save changes');save.type='button';const msg=el('span','msg');
  save.onclick=async()=>{
    save.disabled=true;msg.textContent='Saving…';
    try{await api('/api/members/'+encodeURIComponent(m.id),{method:'PATCH',body:{status:st.value,owner:ow.value,renewal_date:rd.value,board_rep:br.value,notes:nt.value}});
      ui.pending=false;msg.textContent='Saved.';await load()}
    catch(e){msg.textContent='Could not save. '+e.message}
    save.disabled=false;
  };
  row.append(save,msg);rb.appendChild(row);
  if(Array.isArray(m.status_history)&&m.status_history.length){
    const h=el('div');h.appendChild(el('span','lbl','Status history'));
    const ul=el('ul','hist');m.status_history.slice().reverse().slice(0,6).forEach(x=>ul.appendChild(el('li',null,dLong(x.date)+': '+x.from+' → '+x.to+(x.by?' ('+x.by+')':''))));h.appendChild(ul);rb.appendChild(h);
  }
  if(m.updated_at)rb.appendChild(el('p','msg','Last edited '+dLong(m.updated_at)+(m.updated_by?' by '+m.updated_by:'')+'.'));
  rec.appendChild(rb);body.appendChild(rec);
  c.appendChild(body);return c;
}

/* ---------- quarterly review ---------- */
function quarterOptions(){
  const d=new Date();let y=d.getFullYear(),q=Math.ceil((d.getMonth()+1)/3);const out=[];
  for(let i=0;i<6;i++){out.push(y+'-Q'+q);q--;if(q===0){q=4;y--}}return out;
}
async function loadQuarter(qs){
  ui.qData={q:qs,state:'loading',items:[]};renderQuarter();
  try{const d=await api('/api/quarter/'+qs);ui.qData={q:qs,state:'ok',items:d.items}}
  catch(e){ui.qData={q:qs,state:'error',items:[]}}
  renderQuarter();
}
function renderQuarter(){
  const body=$('q-body');body.replaceChildren();
  const d=ui.qData;
  if(!d||d.q!==ui.quarter){loadQuarter(ui.quarter);return}
  if(d.state==='loading'){body.appendChild(el('p','empty','Loading the quarter…'));return}
  if(d.state==='error'){body.appendChild(el('p','empty','Could not load this quarter.'));return}
  const all=d.items;
  if(!all.length){body.appendChild(el('p','empty','Nothing logged for '+ui.quarter+' yet.'));return}
  const risk=all.filter(i=>i.impact==='Retention risk'),opp=all.filter(i=>i.impact==='Opportunity');
  const by={};all.forEach(i=>{const r=(by[i.member_id]=by[i.member_id]||{company:i.company,n:0,risk:0,opp:0,cat:{}});r.n++;if(i.impact==='Retention risk')r.risk++;if(i.impact==='Opportunity')r.opp++;r.cat[i.category]=(r.cat[i.category]||0)+1});
  const tiles=el('div','tiles');
  [['Items logged',all.length,''],['Retention risks',risk.length,'bad'],['Opportunities',opp.length,'ok'],['Members with news',Object.keys(by).length,''],['Members with a risk item',Object.values(by).filter(r=>r.risk>0).length,'warn']].forEach(([l,n,c])=>{const t=el('div','tile statict');t.append(el('span','n '+c,String(n)),el('span','l',l));tiles.appendChild(t)});
  body.appendChild(tiles);
  const bars=(title,pairs,fmt)=>{const w=el('div');w.style.cssText='display:flex;flex-direction:column;gap:8px';w.appendChild(el('h2',null,title));const mx=Math.max(1,...pairs.map(p=>p[1]));const g=el('div');pairs.forEach(([l,n])=>{const r=el('div','mixrow');const tr=el('div','track');const i=el('i');i.style.width=(n/mx*100)+'%';tr.appendChild(i);r.append(el('span',null,l),tr,el('span','n',String(n)));g.appendChild(r)});w.appendChild(g);return w};
  body.appendChild(bars('What members did, by topic',SECS.map(([k,l])=>[l,all.filter(i=>i.category===k).length])));
  const months={};all.forEach(i=>{const k=String(i.date||'').slice(0,7)||'Unknown';(months[k]=months[k]||{n:0,r:0});months[k].n++;if(i.impact==='Retention risk')months[k].r++});
  body.appendChild(bars('By month',Object.keys(months).sort().map(k=>[k+' ('+months[k].r+' risk)',months[k].n])));
  const th=el('div');th.style.cssText='display:flex;flex-direction:column;gap:8px';th.appendChild(el('h2',null,'By member'));
  const wrap=el('div','tblwrap');const tb=el('table');
  const hr=el('tr');['Member','Risk now','Risk change','Items','Risk','Opportunity'].concat(SECS.map(s=>s[1])).forEach((h,i)=>hr.appendChild(el('th',i>=3?'num':'',h)));tb.appendChild(el('thead')).appendChild(hr);
  const tbody=el('tbody');
  Object.entries(by).sort((a,b)=>b[1].risk-a[1].risk||b[1].n-a[1].n).forEach(([id,r])=>{
    const m=members.find(x=>x.id===id)||{};
    const hist=(m.risk_history||[]).filter(x=>qOf(x.date)===ui.quarter);const ch=hist.length?hist[0].from+' → '+hist[hist.length-1].to:'No change';
    const tr=el('tr');tr.appendChild(el('td','wrapc',r.company));
    const tdr=el('td');tdr.appendChild(el('span','pill '+riskCls(m.risk_level),m.risk_level||'Not assessed'));tr.appendChild(tdr);
    tr.appendChild(el('td',null,ch));
    [r.n,r.risk,r.opp].forEach(v=>tr.appendChild(el('td','num',String(v))));
    SECS.forEach(([k])=>tr.appendChild(el('td','num',String(r.cat[k]||0))));
    tbody.appendChild(tr)});
  tb.appendChild(tbody);wrap.appendChild(tb);th.appendChild(wrap);body.appendChild(th);
  body.appendChild(el('p','note','For the written trend analysis and recommended updates, download this quarter\'s items and ask Claude to review them. The numbers above include archived items.'));
}

/* ---------- wiring ---------- */
function setView(){
  const m=ui.view==='m';$('view-m').hidden=!m;$('view-q').hidden=m;
  $('tab-m').setAttribute('aria-selected',m?'true':'false');$('tab-q').setAttribute('aria-selected',m?'false':'true');
}
$('tab-m').onclick=()=>{ui.view='m';setView()};
$('tab-q').onclick=()=>{ui.view='q';setView();renderQuarter()};
const qs=$('q-sel');quarterOptions().forEach(q=>qs.appendChild(el('option',null,q)));ui.quarter=quarterOptions()[0];
qs.onchange=e=>{ui.quarter=e.target.value;ui.qData=null;renderQuarter()};
$('q-csv').onclick=()=>{location.href='/api/export/items.csv?quarter='+encodeURIComponent(ui.quarter)};
$('csv').onclick=()=>{location.href='/api/export/members.csv'};
$('f-q').oninput=e=>{ui.q=e.target.value;ui.limit=25;renderRoster()};
$('f-risk').onchange=e=>{ui.risk=e.target.value;ui.limit=25;renderRoster()};
$('f-sort').onchange=e=>{ui.sort=e.target.value;renderRoster()};
$('more').onclick=()=>{ui.limit+=25;renderRoster()};
$('expand').onclick=()=>{const shown=(window.__shown||[]).slice(0,ui.limit);const all=shown.every(m=>ui.open.has(m.id));shown.forEach(m=>{if(all)ui.open.delete(m.id);else{ui.open.add(m.id);if(newCount(m)>0){ui.readShown.add(m.id);pendingRead.add(m.id)}}});if(!all)setTimeout(flushRead,400);$('expand').textContent=all?'Expand all shown':'Collapse all shown';renderTop();renderRoster()};
$('roster').addEventListener('focusout',()=>{setTimeout(()=>{if(ui.pending&&!$('roster').contains(document.activeElement))renderRoster()},150)});
$('add-btn').onclick=()=>{$('add-box').hidden=!$('add-box').hidden};
$('a-save').onclick=async()=>{
  const name=$('a-name').value.trim(),msg=$('a-msg');
  if(!name){msg.textContent='Enter a company name.';return}
  msg.textContent='Saving…';
  try{await api('/api/members',{method:'POST',body:{company:name,status:$('a-status').value,owner:$('a-owner').value}});msg.textContent='Added.';$('a-name').value='';$('a-owner').value='';await load()}
  catch(e){msg.textContent=e.message}
};
$('name-btn').onclick=()=>{
  const cur=who();
  $('name-box').hidden=!$('name-box').hidden;$('name-in').value=cur;
};
$('name-save').onclick=()=>{try{localStorage.setItem('mw_name',$('name-in').value.trim().slice(0,60))}catch(e){}$('name-box').hidden=true;renderName()};
function renderName(){$('name-btn').textContent=who()?('Editing as '+who()):'Set your name'}
$('run-btn').onclick=async()=>{
  const b=$('run-btn');b.disabled=true;$('run-msg').textContent='Starting…';
  try{await api('/api/sweep',{method:'POST',body:{}});$('run-msg').textContent='Update started. This takes several minutes; new items appear as they are found.';sweepRunning=true;renderHeader();pollSweep()}
  catch(e){$('run-msg').textContent=e.message}
  b.disabled=false;
};
function pollSweep(){const t=setInterval(async()=>{await load();if(!sweepRunning){clearInterval(t);$('run-msg').textContent='Update finished.'}},20000)}
document.addEventListener('visibilitychange',()=>{if(!document.hidden)load()});
setInterval(()=>{if(!document.hidden&&!ui.pending)load()},5*60*1000);
renderName();renderAll();load();
