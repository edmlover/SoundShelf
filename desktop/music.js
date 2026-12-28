'use strict'
const musicFormName={loop:'Loop',oneshot:'One Shot'}
const musicKeyName=k=>k?.replace(' major',' 大调').replace(' minor',' 小调')
function musicSummary(row){
 return [row.bpm&&row.bpm+' BPM',musicKeyName(row.tonal),musicFormName[row.form]].filter(Boolean).join(' · ')
}
function musicBadge(row){
 if(!row.musicChecked&&!row.musicEdited)return ''
 const text=[row.bpm,row.tonal?.replace(' major',' Maj').replace(' minor',' min'),musicFormName[row.form]].filter(Boolean).join(' · ')
 return `<small class="musicBadge" title="${esc((row.musicEdited?'含手动校准 · ':'')+(musicSummary(row)||'已分析，待确认'))}">${row.musicEdited?'✎ ':''}${esc(text||'未定')}</small>`
}
function syncMusicTrack(r){
 const b=$('#musicNow'),label=r&&musicSummary(r)
 b.disabled=!r||offlineFile(r)
 b.title=(label?label+' · ':'')+'音乐分析与校准'
 b.querySelector('span').textContent=label||(r?.musicChecked?'待校准':'音乐分析')
 b.classList.toggle('tagged',!!label)
}
button('musicNow',()=>{if(current)MusicPanel.open(current.path)})
function musicFilterLabel(){
 const v=JSON.parse($('#music').value||'{}')
 return [(v.min||v.max)&&((v.min||20)+'–'+(v.max||400)+' BPM'),musicKeyName(v.key),musicFormName[v.form],
  ({todo:'待识别',done:'已识别',manual:'已校准'})[v.state]].filter(Boolean).join(' · ')
}
function syncMusicFilter(){
 const b=$('#mfOpen'),summary=musicFilterLabel()
 b.classList.toggle('on',!!summary)
 b.querySelector('span').textContent='BPM'
 b.title=summary||'按 BPM、调性、采样类型筛选或批量识别'
}
let musicObserver
function resetMusicRows(){musicObserver?.disconnect();musicObserver=null}
function watchMusicRows(no){
 // Resolve only visible rows after the filesystem view has painted.
 const observer=musicObserver=new IntersectionObserver(async entries=>{
   const visible=new Map()
   for(const entry of entries){
     if(!entry.isIntersecting)continue
     observer.unobserve(entry.target)
     const i=+entry.target.dataset.file
     if(paths[i])visible.set(paths[i].path,i)
   }
   const names=[...visible.keys()]
   for(let start=0;start<names.length&&no===requestNo;start+=200){
     const rows=await call('musicHints',{paths:names.slice(start,start+200)})
     if(no!==requestNo)return
     for(const row of rows)reflectMusic(row,visible.get(row.path))
   }
 },{root:pane,rootMargin:'120px'})
 for(const el of list.querySelectorAll('[data-file]'))observer.observe(el)
}
function reflectMusic(row,i=paths.findIndex(r=>r.path===row.path)){
 if(i>=0){
   Object.assign(paths[i],row)
   const el=list.querySelector(`.row[data-file="${i}"]`)
   if(el)el.outerHTML=fileRow(paths[i],i)
   else {
     const branch=list.querySelector(`.branch[data-file="${i}"]`)
     branch?.querySelector('.musicBadge')?.remove()
     branch?.insertAdjacentHTML('beforeend',musicBadge(row))
   }
 }
 if(current?.path===row.path){Object.assign(current,row);syncMusicTrack(current)}
}
window.MusicJobs=(()=>{
 const waiting=new Map(),finished=new Map()
 async function changed(info){
   reflectMusic({path:info.path,musicSeconds:info.seconds,bpm:info.bpm,tonal:info.key,form:info.form,
     musicChecked:info.checked,musicEdited:!!Object.keys(info.overrides).length})
   if(scope().music||scope().order==='bpm')await render(true)
 }
 api.events(m=>{
   if(m.kind!=='music')return
   if(m.event==='musicResult'){
     reflectMusic(m.row)
     taskEvent(m)
     if(!waiting.has(m.id))MusicPanel.refresh(m.row.path)
   }
   const listener=waiting.get(m.id)
   if(m.event==='complete'){
     if(listener)listener.resolve(m)
     else {
       finished.set(m.id,m)
       if(finished.size>32)finished.delete(finished.keys().next().value)
     }
     if(scope().music||scope().order==='bpm')render(true)
   }else if(listener?.status?.isConnected){
     listener.status.textContent=stages[m.state]+' · '+(m.detail||m.title)
   }
 })
 async function submit(data){
   if(data.paths){
     if(data.paths.some(path=>offlineFile({path})))throw Error('所选声音含离线文件，请先重连')
     if(historyTab())for(const path of data.paths)await call('item',{path})
   }
   return call('job',{type:'music',...data})
 }
 async function run(files){
   const status=$('#musicStatus')
   const {id}=await submit({paths:files,title:'音乐识别 · '+attr(files[0])})
   const stop=document.createElement('button')
   stop.textContent='停止'
   stop.onclick=()=>{stop.disabled=true;call('cancel',{id})}
   status?.after(stop)
   let listener=waiting.get(id)
   if(!listener){
     listener={status}
     listener.promise=new Promise(resolve=>listener.resolve=resolve)
     waiting.set(id,listener)
   }else listener.status=status
   try{
     if(status&&active.get(id))status.textContent=stages[active.get(id).state]+' · '+attr(files[0])
     const m=finished.get(id)||await listener.promise
     if(m.state==='failed')throw Error(m.detail)
     if(m.errors){
       const log=await call('history',{id,errors:true})
       throw Error(log.items[0]?.error||'音乐分析失败')
     }
     await MusicPanel.refresh(files[0])
     return {cancelled:m.state==='stopped',rows:[]}
   }finally{stop.remove();waiting.delete(id);finished.delete(id)}
 }
 async function batch(files,scope){
   const data=files?{paths:files,title:'音乐识别 · 所选 '+num(files.length)+' 条'}:{scope,title:'音乐识别 · 当前范围待识别'}
   try{
     const {id}=await submit(data)
     jobs(id)
   }catch(e){
     const output=$('#jobInfo')||$('#mfMessage')
     if(output)output.textContent=e.message
     else {dismiss();notify(e.message)}
   }
 }
 return {batch,run,changed}
})()

button('mfOpen',async()=>{
 const old=JSON.parse($('#music').value||'{}'),group=scope()
 const notes='C C# D D# E F F# G G# A A# B'.split(' ')
 const keys=['major','minor',''].map(mode=>`<optgroup label="${mode==='major'?'大调':mode?'小调':'单音'}">${notes.map(n=>{
   const k=(n+' '+mode).trim()
   return `<option value="${k}">${musicKeyName(k)}</option>`
 }).join('')}</optgroup>`).join('')
 pop('音乐筛选',`<form id="mfForm">
  <div class="mfPair"><label>最低 BPM<input id="mfMin" type="number" min="20" max="400" step="any" placeholder="20"></label>
  <label>最高 BPM<input id="mfMax" type="number" min="20" max="400" step="any" placeholder="400"></label></div>
  <div class="mfPair"><label>调性 / 单音<select id="mfKey"><option value="">全部</option>${keys}</select></label>
  <label>采样类型<select id="mfType"><option value="">全部</option><option value="loop">Loop</option><option value="oneshot">One Shot</option></select></label></div>
  <label>分析状态<select id="mfState"><option value="">全部</option><option value="todo">待音乐识别</option><option value="done">已音乐识别</option><option value="manual">已手动校准</option></select></label>
  <div class="actions"><button type="button" id="mfClear">清除音乐筛选</button><button class="primary" id="mfApply">应用筛选</button></div>
 </form>
 <section id="mfScope"><b>识别当前列表</b><p>范围以打开面板前的列表为准。只读在线原件，跳过已识别素材，保留校准。长音频取前 60 秒。</p>
 <div class="actions"><button id="mfRun" disabled>统计待识别数量…</button><button id="mfSelected" ${selected.size?'':'disabled'}>识别所选 · ${num(selected.size)}</button></div>
 <p id="mfMessage" role="status"></p></section>`)
 modal.className='workflow mfDialog'
 const fields={min:$('#mfMin'),max:$('#mfMax'),form:$('#mfType'),key:$('#mfKey'),state:$('#mfState')}
 for(const [k,el] of Object.entries(fields))el.value=old[k]||''
 function apply(v){
   $('#music').value=Object.keys(v).length?JSON.stringify(v):''
   dismiss();$('#music').onchange()
 }
 button('mfClear',()=>apply({}))
 $('#mfForm').onsubmit=e=>{
   e.preventDefault()
   const v={}
   for(const [k,el] of Object.entries(fields))if(el.value)v[k]=el.value
   if(v.min&&v.max&&+v.min>+v.max){$('#mfMessage').textContent='最低 BPM 不能高于最高 BPM';return}
   apply(v)
 }
 button('mfSelected',()=>MusicJobs.batch([...selected]))
 const start=$('#mfRun')
 if(handoff?.kind==='locate'||group.ref||group.order==='taste'){start.textContent='请直接多选识别';return}
 try{
   const n=await call('musicCount',{scope:group})
   start.textContent=n?'识别待处理的 '+num(n)+' 条':'当前无待识别素材'
   start.disabled=!n
   start.onclick=()=>{start.disabled=true;MusicJobs.batch(null,group)}
 }catch(e){if(start.isConnected)$('#mfMessage').textContent=e.message}
})
