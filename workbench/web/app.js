import * as product from './product.js'
const $=q=>document.querySelector(q)
let app,current,locked=false,selected,token=0,input,canWrite
const el=(root,type,text='',cls='')=>{let n=document.createElement(type);n.textContent=text;n.className=cls;root.append(n);return n}
const fail=e=>{$('#alert').hidden=false;$('#alert').textContent=e.message||String(e);window.scrollTo(0,0)}
window.addEventListener('unhandledrejection',e=>fail(e.reason))
async function request(path,data){
 let res=await fetch('/api/jobs'+path,data?{method:'POST',headers:{'X-Workspace':'1','Content-Type':'application/json'},body:JSON.stringify(data)}:{})
 let body=await res.json();if(!res.ok)throw Error(JSON.stringify(body.detail));return body
}
const button=(root,text,fn,cls='')=>{let n=el(root,'button',text,cls);n.type='button';n.onclick=async()=>{n.disabled=true;try{await fn()}finally{n.disabled=false}};return n}
const link=(root,text,url)=>{let n=el(root,'a',text);n.href=url;return n}
const when=t=>new Date(t*1000).toLocaleString('en-GB',{day:'2-digit',month:'short',hour:'2-digit',minute:'2-digit'})
const tools={el,button,link,edit,save,fail,open,write:()=>canWrite}
async function refresh(){
 app=await request('');canWrite=app.role==='reviewer'
 document.body.className=product.theme;document.title=app.name;$('#name').textContent=app.name;$('#role').textContent=app.role+'   /   Local workspace'
 $('#create').hidden=!canWrite
 let nav=$('nav');nav.replaceChildren()
 for(let j of app.jobs){
  let b=button(nav,'',()=>open(j.id),current?.id===j.id?'active':'')
  el(b,'b',when(j.created));el(b,'small',j.id.slice(0,7)+' · '+j.state)
 }
}
function edit(data){
 token++;$('#alert').hidden=true;$('#new').hidden=false;$('#run').hidden=true
 $('#start').textContent=product.start;$('#intro').textContent=product.intro
 input=structuredClone(data||app.sample)
 let fields=$('#fields');fields.replaceChildren()
 $('#raw').value=JSON.stringify(input,null,2)
 const change=()=>$('#raw').value=JSON.stringify(input,null,2)
 product.fields(fields,input,change,tools)
 $('#cancel').hidden=!current
}
async function save(data,media){
 if(locked)return
 locked=true
 try{
  let r
  if(media){
   let f=new FormData();f.append('data',JSON.stringify(data));f.append('media',media)
   let res=await fetch('/api/uploads',{method:'POST',headers:{'X-Workspace':'1'},body:f})
   r=await res.json();if(!res.ok)throw Error(JSON.stringify(r.detail))
  }else r=await request('',data)
  await open(r.id)
 }finally{locked=false}
}
$('#create').onclick=()=>edit()
$('#cancel').onclick=()=>open(current.id)
$('#sample').onclick=()=>save(app.sample)
$('#input').onsubmit=e=>{e.preventDefault();try{save(JSON.parse($('#raw').value),$('#media')?.files[0])}catch(e){fail(e)}}
async function open(id,keep=false){
 const turn=++token
 $('#alert').hidden=true
 const job=await request('/'+id)
 if(turn!==token)return
 current=job;history.replaceState(null,'','#'+id)
 $('#new').hidden=true;$('#run').hidden=false
 if(!keep){selected=null;$('#search').value='';$('#issues').checked=false}
 await refresh()
 if(turn!==token)return
 $('#crumb').textContent=job.id+'   /   '+when(job.created)+'   /   '+job.state
 $('#heading').textContent=product.title
 for(let s of ['#actions','#metrics','#stage','#history','#table','#inspector'])$(s).replaceChildren()
 $('#workspace').hidden=!job.result
 const actions=$('#actions'),log=$('#history')
 el(log,'h2','Run history')
 for(let e of job.events.slice().reverse()){let row=el(log,'div','','event');el(row,'small',when(e.at));el(row,'b',e.kind);el(row,'span',[e.actor,e.detail.item,e.detail.note].filter(Boolean).join(' · '))}
 if(job.parent)button(log,'Open previous snapshot',()=>open(job.parent))
 if(canWrite){
  button(actions,'Edit inputs',()=>edit(job.source))
  button(actions,'Replay',async()=>open((await request('/'+id+'/restore',{})).id))
 }
 if(job.error)el($('#stage'),'p',job.error,'bad')
 if(!job.result){
  if(['running','queued'].includes(job.state)){el($('#stage'),'p','Processing · attempt '+job.attempts);setTimeout(()=>{if(turn===token)open(id,true)},1100)}
  return
 }
 if(canWrite)button(actions,job.state==='approved'?'Reopen':'Approve',()=>review(job.state==='approved'?'reopen':'approve'),'primary')
 for(let [label,value] of Object.entries(job.result.metrics)){let box=el($('#metrics'),'div');el(box,'small',label);el(box,'strong',value)}
 $('#title').textContent=product.table
 let downloads=el(log,'div','','actions')
 link(downloads,'Review CSV','/api/jobs/'+id+'/rows.csv')
 for(let f of Object.keys(job.result.artifacts))link(downloads,f,'/api/jobs/'+id+'/files/'+encodeURIComponent(f))
 let peers=app.jobs.filter(j=>j.id!==id&&['approved','review'].includes(j.state))
 if(peers.length){let pick=el(downloads,'select');pick.setAttribute('aria-label','Run for comparison')
 for(let j of peers)el(pick,'option',when(j.created)+' · '+j.id.slice(0,6)).value=j.id
 button(downloads,'Compare snapshots',async()=>{let result=await request('/'+id+'/compare/'+pick.value);let d=el(log,'details');el(d,'summary',result.changed.length+' changed · '+result.added.length+' only in comparison · '+result.removed.length+' only here');el(d,'pre',JSON.stringify(result,null,2))})}
 el(log,'small','Input SHA-256 · '+job.digest)
 render()
 await product.stage($('#stage'),job,tools)
}
async function review(action,item='',note=''){let id=current.id;await request('/'+id+'/review',{action,item,note,revision:current.revision});await open(id,true)}
function render(){
 let rows=current.result.rows.filter(r=>(!$('#issues').checked||r.issue)&&JSON.stringify(r).toLowerCase().includes($('#search').value.toLowerCase()))
 let root=$('#table');root.replaceChildren()
 let chosen=rows.find(x=>x.id===selected)||rows.find(x=>x.issue)||rows[0]
 if(!chosen){el(root,'p','No matching rows');$('#inspector').replaceChildren();return}
 let table=el(root,'table');let head=el(table,'tr')
 for(let s of product.columns)el(head,'th',s)
 for(let r of rows){
  let tr=el(table,'tr');tr.tabIndex=0
  el(tr,'td',r.subject)
  let tag=el(el(tr,'td'),'span',current.reviews[r.id]?.decision||r.finding,r.issue?'tag warning':'tag')
  if(current.reviews[r.id]?.decision==='accept')tag.className='tag'
  el(tr,'td',r.evidence)
  if(chosen.id===r.id)tr.className='selected'
  tr.onclick=()=>{table.querySelector('.selected')?.classList.remove('selected');tr.classList.add('selected');inspect(r)}
  tr.onkeydown=e=>{if(e.key==='Enter')tr.click()}
 }
 inspect(chosen)
}
function inspect(r){
 selected=r.id;let side=$('#inspector');side.replaceChildren()
 el(side,'small','Selected record');el(side,'h2',r.subject);el(side,'p',r.finding);el(side,'p',r.evidence)
 product.inspect(side,r,current,tools)
 if(canWrite&&current.state==='review'){
 let n=el(side,'textarea');n.placeholder='Reason for your decision';n.rows=3;n.value=current.reviews[r.id]?.note||''
 let buttons=el(side,'div','','actions')
 for(let action of ['accept','hold','clear'])button(buttons,action[0].toUpperCase()+action.slice(1),()=>review(action,r.id,n.value))
 }
 let d=el(side,'details');el(d,'summary','Source evidence');el(d,'pre',JSON.stringify(r,null,2))
}
$('#search').oninput=render;$('#issues').onchange=render
await refresh()
if(app.jobs.length)await open(location.hash.slice(1)||app.jobs[0].id)
else if(canWrite)edit()
else el($('main'),'p','Waiting for a reviewer to import data.')
