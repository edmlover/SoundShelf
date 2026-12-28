'use strict'
const $=s=>document.querySelector(s), $$=s=>Array.from(document.querySelectorAll(s))
const api=window.shelf,call=(method,data)=>api.call(method,data)
const num=n=>(n||0).toLocaleString('en-US')
const esc=t=>String(t??'').replace(/[<>&"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const attr=p=>p.replace(/^.*[\\/]/,'')
const cache={}
function icon(name,cls=''){
 if(!cache[name]){
   const key=name.split('-').map(s=>s.charAt(0).toUpperCase()+s.slice(1)).join('')
   cache[name]=lucide.createElement(lucide.icons[key]||lucide.icons.Circle).outerHTML
 }
 return cache[name].replace('<svg ',`<svg class="${cls}" `)
}
lucide.createIcons()
$$('[data-icon]').forEach(el=>el.innerHTML=icon(el.dataset.icon))
let toastTimer
function notify(msg){
 const el=$('#toast')
 el.textContent=String(msg).replace(/^.*?Error:\s*(Error:\s*)?/,'')
 el.hidden=false
 clearTimeout(toastTimer)
 toastTimer=setTimeout(()=>el.hidden=true,3400)
}
window.addEventListener('unhandledrejection',e=>{notify(e.reason.message);console.error(e.reason)})
const button=(id,fn)=>$('#'+id).onclick=fn
const get=(k,d)=>JSON.parse(localStorage.getItem(k)??'null')??d
const save=(k,v)=>localStorage.setItem(k,JSON.stringify(v))
const colors=['#ff8152','#8dd5bc','#c4b2ff','#edcb7a','#95baff','#f29aa4']
const lightColors=['#c64c27','#228366','#795ac2','#a46e1c','#3b71b8','#bf5265']
let prefs={},pro=false,meta={packs:[]},roots=[],pack=null,source='',tab='tree',coverIndex=0
let current=null,playing=false,loop=false,auto=get('auto',true),convert=false,gain=get('gain',.48)
let bars=[],position=0,region=null,clip=null,clipVersion=0,recent=get('recent',[]),ref=null
let treeMap=new Map(),open=new Set(get('open',[])),paths=[],results=[],total=0,requestNo=0,fetching=false
let selected=new Set(),stamp=0,debounce,ready=false,switching=false
const views={library:{},production:{}}
let handoff=null
const pane=$('#pane'),list=$('#list'),modal=$('#modal')
const subjects=['category','material','status','order','music']
const mm=v=>{if(!Number.isFinite(v))return '—';const n=Math.round(v*100);return [Math.floor(n/6000),Math.floor(n/100)%60,n%100].map(x=>String(x).padStart(2,'0')).join(':').replace(/:(\d\d)$/,'.$1')}
const text=()=>$('#search').value.trim()
const browsing=()=>pro&&!handoff&&!text()&&tab==='tree'&&!ref
const historyTab=()=>pro&&!handoff&&!text()&&tab==='recent'&&!ref
const pathName=(path)=>attr(path).replace(/\.[^\.]+$/,'')
function saveView(){
 views[pro?'production':'library']={
   query:$('#search').value,scroll:pane.scrollTop,ref,pack,source,tab,
   filters:subjects.map(k=>$('#'+k).value),handoff
 }
}
function restoreView(view){
 list.replaceChildren()
 paths=[];results=[];total=0
 handoff=view.handoff||null
 $('#search').value=view.query||''
 ref=view.ref||null;pack=view.pack||null;source=view.source||'';tab=view.tab||'tree'
 subjects.forEach((k,i)=>{
   const el=$('#'+k)
   el.value=view.filters?.[i]||''
   if(el.selectedIndex<0)el.value=''
 })
 if(!pro)covers()
 pane.focus({preventScroll:true})
 render(false,view.scroll||0)
}
// Keep a single return point per destination. Repeated transfers replace
// the temporary view without nesting copies of previous transfers.
async function transferTo(mode,view,context){
 if(!ready||switching||prefs.mode===mode)return
 const previous=views[mode]
 views[mode]={...view,handoff:{...context,home:previous.handoff?.home||previous}}
 try{await changeMode(mode)}
 catch(e){views[mode]=previous;notify(e.message)}
}
function leaveHandoff(){
 if(!handoff)return
 const home=handoff.home
 views[prefs.mode]=home
 restoreView(home)
}
function carryResults(){
 if(pro||handoff||!total||$('#carryResults').disabled)return
 // Transfer the whole query, including the sorting model, not just the loaded page.
 const model=scope().model
 const filters=subjects.map(k=>$('#'+k).value)
 return transferTo('production',{query:$('#search').value,ref,pack,source,filters},{kind:'results',model})
}
async function locateInLibrary(row){
 if(!pro||!row||switching)return
 const path=row.path
 try{
   const item=await call('item',{path})
   if(!pro||switching)return
   if(current?.path!==path)await choose(-1,false,item)
   if(!pro||current?.path!==path)return
   await transferTo('library',{},{kind:'locate',item})
 }catch(e){notify(e.message)}
}
$('#total').outerHTML='<div class="resultHeading"><span id="total"></span><button id="carryResults" disabled title="将当前筛选和排序带入制作面板">'+icon('panel-left-open')+'带入制作模式</button></div>'
$('.trackinfo').insertAdjacentHTML('beforeend','<button id="locateCurrent" hidden class="prod" title="在资料库中定位当前声音">'+icon('locate-fixed')+'资料库定位</button>')
button('carryResults',carryResults)
button('locateCurrent',()=>locateInLibrary(current))
function syncLayout(p){
 const changed=pro!==(p.mode==='production')
 if(ready&&changed&&!switching)saveView()
 prefs=p
 pro=p.mode==='production'
 document.body.classList.toggle('production',pro)
 applyTheme()
 document.title='SoundShelf Studio · '+(pro?'制作模式':'资料库')
 for(const b of $$('.mode button')){
   const here=b.id===p.mode
   b.setAttribute('aria-pressed',here)
   b.querySelector('kbd').textContent=opt.modeKey
   b.title=b.id==='library'?(here?'当前为资料库 · 浏览素材包与分类':'返回资料库 · '+opt.modeKey):(here?'当前为制作模式 · 试听并拖入 DAW':'进入制作模式 · '+opt.modeKey)
   if(!here)b.setAttribute('aria-keyshortcuts',opt.modeKey)
   else b.removeAttribute('aria-keyshortcuts')
 }
 $('#hide').title='隐藏面板'+(p.shortcut?' · '+(p.hotkey||'Alt+Shift+S'):' · Esc')
 $('#dock span').textContent=p.dock?'贴边':'浮窗'
 $('#dock').title=p.dock?'已吸附左侧，点击切为浮窗':'当前为浮窗，点击吸附左侧'
 $('#dock').setAttribute('aria-pressed',p.dock)
 $('#dock svg').outerHTML=icon(p.dock?'panel-left-dashed':'app-window')
 const pinned=!!(pro?p.pin:p.libraryPin)
 $('#pin').classList.toggle('on',pinned)
 $('#pin').setAttribute('aria-pressed',pinned)
 $('#pin span').textContent=p.pin?'已固定':'自动收起'
 $('#pin').title=pro?(p.pin?'点击取消固定，离开自动收起':'点击固定面板，离开不收起'):(pinned?'取消窗口置顶':'窗口置顶')
 $('#hint').textContent=pro?(p.shortcut?(p.hotkey||'Alt+Shift+S')+'  隐藏 / 唤回':'左边缘停靠唤回'):'Space  试听　·　↑ ↓  切换　·　'+opt.addKey+'  加入素材篮　·　'+opt.modeKey+'  制作模式'
 $('#findNow').title='快速搜索'+(p.finderShortcut?' · '+p.finderKey:p.finderKey?' · 快捷键被占用':'')
 $('#basket').title='打开素材篮 · '+opt.basketKey+'　加入所选 · '+opt.addKey
 $('.search kbd').textContent=opt.focusKey
 if(ready&&changed){
   if(modal.open)dismiss()
   restoreView(views[p.mode])
 }
 draw()
}
api.layout(syncLayout)
button('findNow',()=>call('finderOpen'))
button('smartSearch',()=>{
 const query=text()
 openDiscovery()
 if(query){
   const input=$('#discoveryText')
   input.value=query.slice(0,200)
   input.dispatchEvent(new Event('input'))
   input.select()
 }
})
for(const k of ['min','max','close','hide']) button(k,()=>call(k))
for(const k of ['pin','dock'])button(k,async()=>syncLayout(await call(k)))
async function changeMode(mode=pro?'library':'production'){
 if(switching||mode===prefs.mode)return
 switching=true
 saveView()
 try{await call('mode',{mode})}finally{switching=false}
}
for(const mode of ['library','production'])button(mode,()=>changeMode(mode))
$('header').ondblclick=e=>{if(!pro&&!e.target.closest('button'))call('max')}
api.events(m=>{
 if(m.event==='basketRequest')call('basketReceipt',{id:m.id,added:!!addToBasket([m.path])})
 if(m.event==='finderPlayback'&&playing){playing=false;playId++;cancelAnimationFrame(raf);clock=null;playIcon()}
 if(m.event==='position'&&playing&&m.playId===playId&&current?.path===m.path)syncPlayhead(m)
 if(m.event==='hidden'||(m.event==='ended'&&m.playId===playId&&current?.path===m.path)){
   playing=false;cancelAnimationFrame(raf);position=region?.[0]||0;playIcon();paintHead()
   if(m.underflows>1)notify('检测到音频缓冲不足，请在设置中增大缓冲')
 }
 if(m.event==='failure'){notify(m.error)}
 if(['progress','analyzed','complete'].includes(m.event))taskEvent(m)
 if(m.event==='models')applyModelState(m)
 if(m.event==='modelDownload')downloadProgress(m.key,m.status)
 if(m.event==='modelWarm')finishModelWarm(m)
})

function artwork(i,series=0){
 const bg=['#fc6842','#242329','#c0b6fc','#f3d164','#3961d9','#9bd7bd']
 const ink=['#202128','#f5f3dc','#2a2445','#34212b','#cef3d4','#14382e']
 let shapes='',k=i%6
 if(series)ink[k]=[1,4].includes((k+series)%6)?'#fff4df':'#22212a'
 for(let j=0;j<25;j++){
   switch(k){
     case 0:shapes+=`<ellipse cx="112" cy="64" rx="${9+j*2.7}" ry="86" transform="rotate(${j*4+12} 112 64)"/>`;break
     case 1:shapes+=`<path d="M-10 ${110-j*4} C70 ${-100+j*4} 100 ${225-j*3} 230 ${j*4-4}"/>`;break
     case 2:shapes+=`<path d="M30 40 Q135 60 156 1 L113 65Z" fill="${ink[k]}" stroke="none" transform="rotate(${j*14.4} 110 58)"/>`;break
     case 3:shapes+=`<rect x="${10+j*3.65}" y="${-33+j*3.65}" width="${186-j*7.3}" height="${186-j*7.3}" transform="rotate(${j*3-22} 103 60)"/>`;break
     case 4:shapes+=`<ellipse cx="${22+7*j}" cy="${60-24*Math.cos(j*.27)}" rx="24" ry="51" transform="skewX(12)"/>`;break
     case 5:shapes+=`<path d="M${j*10-16} -6 l-14 36 22 26 -16 27 24 40" stroke-width="4"/>`
   }
 }
 return `<svg viewBox="0 0 215 116" preserveAspectRatio="xMidYMid slice"><rect width="215" height="116" fill="${bg[(k+series)%6]}"/><g transform="rotate(${series*13} 108 58)" fill="none" stroke="${ink[k]}" stroke-width="1.55">${shapes}</g></svg>`
}
function covers(){
 const n=meta.packs.length
 $('#packCount').textContent=num(n)
 $('#covers').innerHTML=meta.packs.slice(coverIndex,coverIndex+6).map((r,j)=>`<button class="cover ${pack?.pack===r.pack?'selected':''}" data-pack="${coverIndex+j}" title="${esc(r.pack)}"><span class="art">${artwork(j,Math.floor(coverIndex/6))}<small>${r.kind==='游戏音效'?'SFX':'SAMPLE'}　${String(coverIndex+j+1).padStart(2,'0')}</small><em>${num(r.n)}</em></span><b>${esc(r.pack)}</b></button>`).join('')
 $('#prevPack').disabled=!coverIndex
 $('#nextPack').disabled=coverIndex+6>=n
}
button('prevPack',()=>{coverIndex=Math.max(0,coverIndex-6);covers()})
button('nextPack',()=>{coverIndex+=6;covers()})
function choosePack(i){
 handoff=null
 pack=meta.packs[i]
 source='';ref=null
 $('#search').value=''
 subjects.forEach(k=>$('#'+k).value='')
 covers();render()
}
$('#covers').onclick=e=>{const el=e.target.closest('[data-pack]');if(el)choosePack(+el.dataset.pack)}
async function refresh(){
 roots=await call('roots')
 updateDiskBadge()
 meta=await call('summary')
 for(const [key,title] of [['category','分类'],['material','材质']]){
   const el=$('#'+key),value=el.value
   el.innerHTML=`<option value="">${title}</option>`+meta[key].map(t=>`<option>${esc(t)}</option>`).join('')
   if(meta[key].includes(value))el.value=value
 }
 covers()
}
function reset(){
 handoff=null
 source='';pack=null;ref=null;tab='tree'
 $('#search').value=''
 subjects.forEach(k=>$('#'+k).value='')
 covers();render()
}
button('reset',reset)
button('clear',()=>{$('#search').value='';ref=null;render()})
$('#search').oninput=()=>{
 if(!pro)handoff=null
 ref=null
 $('#clear').hidden=!text()
 clearTimeout(debounce)
 debounce=setTimeout(()=>render(),opt.searchDelay)
}
subjects.forEach(k=>$('#'+k).onchange=()=>{handoff=null;ref=null;render()})
$$('[data-source]').forEach(el=>el.onclick=()=>{
 handoff=null
 source=el.dataset.source;pack=null;ref=null;covers();render()
})
$$('[data-tab]').forEach(el=>el.onclick=()=>{
 handoff=null;source='';pack=null
 subjects.forEach(k=>$('#'+k).value='')
 tab=el.dataset.tab;$('#search').value='';ref=null;render()
})
function scope(){
 const filtered=!pro||handoff?.kind==='results'
 const s={text:text(),favorites:filtered?source==='stars':tab==='favorites'&&!text(),ref:ref?.id,model:ref?.analysis_model||handoff?.model||modelState.model}
 if(filtered){
   if(pack)Object.assign(s,{pack:pack.pack,root:pack.root})
   if(source&&source!=='stars')s.kind=source
   for(const k of subjects)s[k]=$('#'+k).value
 }
 return s
}
function empty(msg,action='重置',id='resetList'){
 list.innerHTML=`<div class="empty">${esc(msg)}<button id="${id}">${esc(action)}</button></div>`
 button(id,id==='addHere'?folders:reset)
}
function highlight(){
 $$('#list [data-file]').forEach(el=>el.classList.toggle('active',selected.has(paths[el.dataset.file]?.path)))
}
function fileRow(r,i){
 const offline=offlineFile(r)
 const ext=attr(r.path).split('.').pop().toUpperCase()
 const name=pathName(r.path)
 const badge=qualityMark(r)
 return `<div class="row grid ${offline?'offline':''} ${selected.has(r.path)?'active':''}" data-file="${i}" draggable="${!offline}" title="${esc(r.path)}"><span class="file">${offline?'<small>离线</small>':''}${badge}<b>${esc(name)}</b><small class="filetype">${esc(ext)}</small>${musicBadge(r)}</span><span>${esc(r.category||'')}</span><span>${r.candidate&&!r.mat&&!r.fixed?'≈ ':''}${esc(r.material==='未定'?'—':r.material)}</span><span>${esc(r.pack)}</span><span class="clock">${mm(r.seconds??r.musicSeconds)}</span><span class="stars ${r.rating?'gold':''}">${icon('star')} ${r.rating||''}</span></div>`
}
async function page(no,append){
 fetching=true
 if(!append){
   $('#carryResults').disabled=true
   $('#matchCount').textContent='查询中…'
 }
 try{
  const result=handoff?.kind==='locate'
    ?{total:1,rows:[await call('item',{path:handoff.item.path})]}
    :await call('query',{...scope(),offset:append?results.length:0})
  if(!result||no!==requestNo)return
  if(!append){
    total=result.total;results=[];list.innerHTML=''
    $('#carryResults').disabled=!total
    $('#matchCount').textContent=num(total)+' 条'
    $('#total').textContent=`声音名称　/　${num(total)}`
    $('#count').textContent=pro?num(total)+' 条声音':`${num(total)} 条声音　·　CLAP ${num(meta.done)} / ${num(meta.total)}`
  }
  const base=results.length
  results.push(...result.rows);paths=results
  list.insertAdjacentHTML('beforeend',result.rows.map((r,i)=>fileRow(r,i+base)).join(''))
  if(!results.length){
    if(!roots.length)empty('连接你的第一个素材文件夹','添加目录','addHere')
    else empty('没有匹配的素材')
  }
  if(!current&&results.length)choose(results.findIndex(r=>!offlineFile(r)),false)
 }catch(e){
  if(no===requestNo){
    if(!append)$('#matchCount').textContent='查询失败'
    notify(e.message)
    if(ref||$('#order').value==='taste'){ref=null;$('#order').value='';render()}
  }
 }finally{if(no===requestNo)fetching=false}
}
pane.onscroll=()=>{
 if(!fetching&&!browsing()&&!historyTab()&&results.length<total&&pane.scrollTop+pane.clientHeight>pane.scrollHeight-190)page(requestNo,true)
}
function renderScope(){
 const strip=$('#scope'),located=handoff?.kind==='locate'
 $('#carryResults').hidden=located
 $('#search').placeholder=pro?(handoff?'搜索带入范围':'全库搜索'):'搜索声音、材质、素材包或标签'
 strip.classList.toggle('linked',!!handoff)
 strip.onclick=null
 if(!handoff){
   const label=ref?'相似声音 · '+pathName(ref.path):(!pro?pack?.pack:'')
   const music=pro?'':musicFilterLabel()
   strip.hidden=!(label||music)
   strip.innerHTML=(label?`<span>${esc(label)}</span><button id="clearPack">清除 ×</button>`:'')+
     (music?`<button id="clearMusic" title="清除音乐筛选">${icon('music-2')}${esc(music)} ×</button>`:'')
   if(label)button('clearPack',()=>{ref=null;pack=null;covers();render()})
   if(music)button('clearMusic',()=>{$('#music').value='';render()})
   return
 }
 strip.hidden=false
 const item=handoff.item
 const index=located?meta.packs.findIndex(p=>p.root===item.root&&p.pack===item.pack):-1
 const details=[ref&&'相似声音 · '+pathName(ref.path),pack?.pack,source==='stars'?'精选':source,
   ...subjects.map(k=>$('#'+k).value&&((k==='order'?'排序 · ':'')+(k==='music'?musicFilterLabel():$('#'+k).selectedOptions[0]?.textContent)))].filter(Boolean)
 const label=located?'已定位 · '+attr(item.path):'来自资料库 · '+(details.join(' / ')||'全部声音')
 strip.innerHTML=`<span title="${esc(located?item.path:label)}">${esc(label)}</span>
   ${index>=0?'<button id="locatedPack">浏览所属素材包</button>':''}
   <button id="leaveHandoff">${icon('undo-2')}${located?'恢复原列表':'退出联动'}</button>`
 button('leaveHandoff',leaveHandoff)
 if(index>=0)button('locatedPack',()=>{coverIndex=Math.floor(index/6)*6;choosePack(index)})
}
async function render(keep=false,scroll=0){
 clearTimeout(debounce)
 resetMusicRows()
 const no=++requestNo
 const old=keep?pane.scrollTop:scroll
 fetching=false
 if(!keep){selected=new Set(current?[current.path]:[]);syncQuick()}
 $('#clear').hidden=!text()
 $$('#sources button').forEach(b=>b.classList.toggle('selected',b.dataset.source===source))
 $$('.tabs [data-tab]').forEach(b=>b.classList.toggle('selected',!handoff&&!text()&&!ref&&b.dataset.tab===tab))
 $('#matchCount').hidden=!(pro&&(text()||ref||handoff))
 $('#reloadTree').hidden=!browsing()
 subjects.forEach(k=>$('#'+k).classList.toggle('on',!!$('#'+k).value))
 syncMusicFilter()
 renderScope()
 if(browsing()){
   await tree(no)
 }else if(historyTab()){
   paths=recent.filter(t=>roots.some(r=>t.path.startsWith(r.path+'\\')))
   list.innerHTML=paths.map(fileRow).join('')
   watchMusicRows(no)
   if(!paths.length)empty('试听后，声音会出现在这里','回到目录')
   $('#count').textContent=paths.length+' 条最近使用'
 }else{
   await page(no,false)
   // Refill enough pages to reach the previous viewport, even beyond row 100.
   while(no===requestNo&&old>0&&results.length<total&&pane.scrollHeight<old+pane.clientHeight){
     const n=results.length
     await page(no,true)
     if(results.length===n)break
   }
 }
 if(no===requestNo)pane.scrollTop=old
}
const tint=str=>(document.body.classList.contains('dark')?colors:lightColors)[Array.from(str).reduce((s,c)=>s+c.charCodeAt(0),0)%colors.length]
async function tree(no){
 const out=[],files=[],pending=[]
 const walk=(entry,depth,color)=>{
   if(!depth&&entry.online===false){
     out.push(`<div class="branch root offline" data-offline="${esc(entry.path)}" title="${esc(entry.path)}">${icon('hard-drive')}<b>${esc(entry.name)}</b><span>离线 · 重新定位</span></div>`)
     return
   }
   const path=entry.path,dir=entry.dir,opened=open.has(path)
   const t=depth<=2&&dir?tint(entry.name):color
   if(!dir)files.push(entry)
   out.push(`<div class="branch ${depth===0?'root ':''}${dir?'dir':'audio'} ${selected.has(path)?'active':''}" style="--depth:${Math.min(9,depth)};--tint:${t}" ${dir?`data-dir="${esc(path)}"`:`data-file="${files.length-1}" draggable="true"`} title="${esc(path)}">${dir?icon(opened?'chevron-down':'chevron-right','arrow'):'<span style="width:12px"></span>'}${icon(dir?(depth===0?'hard-drive':opened?'folder-open':'folder'):'audio-lines','node')}<b>${esc(entry.name)}</b>${dir?'':musicBadge(entry)}${depth===0?`<span class="badge">${entry.kind==='游戏音效'?'SFX':'SAMPLE'}</span>`:''}</div>`)
   if(dir&&opened){
     const items=treeMap.get(path)
     if(!items){
       pending.push(call('folder',{path}).then(children=>treeMap.set(path,children)).catch(e=>{open.delete(path);notify(e.message)}))
     }else if(!items.length)out.push('<div class="note" style="padding:5px 28px;color:#a2a2ab">此层没有音频或子文件夹</div>')
     else items.forEach(c=>walk(c,depth+1,t))
   }
 }
 roots.forEach(r=>walk({...r,dir:true,name:attr(r.path)||r.path},0))
 if(no!==requestNo)return
 list.innerHTML=out.join('')
 if(!roots.length)empty('尚未添加目录','添加目录','addHere')
 paths=files
 $('#count').textContent=`${num(roots.length)} 个根目录　·　${num(files.length)} 个音频`
 if(pending.length){await Promise.all(pending);if(no===requestNo)return tree(no)}
 else watchMusicRows(no)
}
button('reloadTree',async()=>{roots=await call('roots');updateDiskBadge();treeMap.clear();render(true)})
list.onclick=e=>{
 if(e.target.closest('[data-offline]'))return folders()
 const folder=e.target.closest('[data-dir]')
 if(folder){
   const path=folder.dataset.dir
   if(open.has(path))open.delete(path)
   else open.add(path)
   save('open',[...open]);render(true);return
 }
 const row=e.target.closest('[data-file]')
 if(!row)return
 const i=+row.dataset.file
 if(e.target.closest('.stars')){
   const r=paths[i]
   if(r?.id)call('update',{id:r.id,rating:r.rating>=4?0:5}).then(changed=>{
     if(paths[i]?.id!==r.id)return
     Object.assign(r,changed)
     if(current?.id===r.id){mergeRow(current,changed);track()}
     if(source==='stars'||tab==='favorites')render(true)
     else row.outerHTML=fileRow(r,i)
   })
   return
 }
 if(e.ctrlKey||e.shiftKey){
   const entry=paths[i]
   if(e.shiftKey){
    const first=Math.max(0,paths.findIndex(r=>r.path===current?.path))
    selected=new Set(paths.slice(Math.min(first,i),Math.max(first,i)+1).map(r=>r.path))
   }else if(selected.has(entry.path))selected.delete(entry.path)
   else selected.add(entry.path)
   highlight();syncQuick()
 }else choose(i,auto||e.detail>1)
}
list.ondragstart=e=>{
 e.preventDefault()
 const el=e.target.closest('[data-file]')
 if(!el)return
 const path=paths[+el.dataset.file].path
 const batch=selected.has(path)?[...selected]:[path]
 if(batch.some(path=>offlineFile({path})))return notify('所选素材包含离线文件，请先重连')
 api.drag(batch)
}


function track(){
 const r=current
 syncMusicTrack(r)
 $('#locateCurrent').hidden=!r
 if(!r)return
 $('#trackname').textContent=pathName(r.path)
 $('#trackname').title=r.path
 const fmt=attr(r.path).split('.').pop().toUpperCase()
 const rate=r.rate?Number(r.rate/1000)+' kHz':null
 const channels=r.channels?({1:'Mono',2:'Stereo'}[r.channels]||r.channels+' ch'):null
 const details=[r.state===1?(r.guess||'已分析'):r.state===-1?'分析失败':null,r.state===1?modelLabel(r.analysis_model):null,r.fixed?'手动 · '+r.fixed:r.candidate?'候选 · '+r.candidate:null,fmt,rate,r.encoding?r.encoding.replace('PCM_','')+(r.encoding.startsWith('PCM_')?' bit':''):null,channels,Number.isFinite(r.peak)?r.peak.toFixed(1)+' dBFS':null,r.warning,r.tags]

 $('#details').textContent=details.filter(Boolean).join('   ·   ')
 $('#details').title=[r.category,r.material,r.alt&&'听音候选 '+r.alt,r.guess&&'听音分类 '+r.guess,r.error].filter(Boolean).join(' / ')
 $('#rating').innerHTML=Array.from({length:5},(_,i)=>`<button data-n="${i+1}" class="${i<r.rating?'on':''}" title="${i+1} 星">${icon('star')}</button>`).join('')
 $('#duration').textContent=mm(r.seconds)
 syncFeedback()
 syncQuick()
}
async function choose(i,listen=true,entry=null){
 const r=entry||paths[i]
 if(!r)return
 if(offlineFile(r))return folders()
 const serial=++stamp
 current={...r}
 selected=new Set([r.path])
 highlight()
 if(!entry)list.querySelector(`[data-file="${i}"]`)?.scrollIntoView({block:'nearest'})
 region=null;position=0;bars=[];clip=null
 waveView.reset()
 stop();track();draw()
 if(listen)play(true)
 const info=call('item',{path:r.path}).then(row=>{
   if(serial!==stamp)return
   mergeRow(current,row);Object.assign(r,row);track()
 }).catch(e=>{if(serial===stamp)notify(e.message)})
 call('wave',{path:r.path}).then(w=>{
   if(serial!==stamp||!w)return
   bars=w.bars
   delete w.bars
   Object.assign(current,w)
   track();draw()
 }).catch(e=>{if(serial===stamp)notify(e.message)})
 waveView.request()
 prepare()
 await info
}
function jump(n){
 let i=paths.findIndex(r=>r.path===current?.path)
 if(i===-1)i=n>0?-1:paths.length
 choose(i+n,true)
}
function playIcon(){$('#play').innerHTML=icon(playing?'pause':'play')}
function stop(){playId++;playing=false;cancelAnimationFrame(raf);clock=null;call('stop');playIcon()}
function play(restart=false){
 if(!current)return
 const path=current.path
 const [a,end]=region||[0,1]
 if(restart||position>=end||position<a)position=a
 playing=true;playIcon();clock=null;cancelAnimationFrame(raf);paintHead()
 recent=[{path,name:attr(path)},...recent.filter(x=>x.path!==path)].slice(0,opt.recents)
 save('recent',recent)
 const id=++playId
 call('play',{path,gain,loop,start:position,end,a,playId:id,device:opt.device,latency:opt.latency,
   speed:inspector.speed,pitch:inspector.pitch}).catch(e=>{
   if(playId===id){stop();notify(e.message)}
 })
}
button('play',()=>playing?stop():play())
button('back',()=>jump(-1));button('next',()=>jump(1))
button('loop',()=>{loop=!loop;save('loop',loop);$('#loop').classList.toggle('on',loop);call('loop',{loop})})
button('auto',()=>{auto=!auto;save('auto',auto);$('#auto').classList.toggle('on',auto)})
function volume(n){
 gain=n
 $('#volume').value=n*100
 $('#mute').innerHTML=icon(n?'volume-2':'volume-x')
 call('volume',{gain})
 shareFinderOptions()
}
$('#volume').oninput=e=>{volume(+e.target.value/100);save('gain',gain)}
button('mute',()=>volume(gain?0:get('gain',.48)||.48))
const canvas=$('#wave')
let down=null,playId=0,raf=0,clock=null,paintWidth=0,paintTime=-1,lastTick=0
const needle=$('#needle'),played=$('#played')
function paintHead(){
 const px=Math.max(0,Math.min(paintWidth-1,position*paintWidth))
 needle.style.transform='translate3d('+px+'px,0,0)'
 played.style.clipPath='inset(0 '+(100-position*100)+'% 0 0)'
 const t=performance.now()
 if(!playing||t-paintTime>32||position===0){
   inspector.follow()
   $('#time').textContent=mm(position*(current?.seconds||0));paintTime=t
 }
}
function estimate(now){
 if(!clock)return position
 return Math.min(clock.end,clock.pos+Math.max(0,Math.min(130,now-clock.time))*.001*clock.speed/clock.seconds)
}
function tick(now){
 if(!playing||!clock)return
 const step=opt.fps?1000/opt.fps:0
 if(!step||now-lastTick>=step-.7){
   position=Math.max(position,estimate(now));paintHead()
   // Carry the remaining fraction into the next frame on e.g. 180 Hz / 120 fps.
   lastTick=step&&now-lastTick<step*2?lastTick+step:now
 }
 raf=requestAnimationFrame(tick)
}
function syncPlayhead(m){
 if(!m.seconds)return
 const time=performance.now(),end=region?.[1]||1
 if(!current.seconds){current.seconds=m.seconds;$('#duration').textContent=mm(m.seconds);draw()}
 if(!clock||m.cycle!==clock.cycle){
   if(m.position===position&&m.cycle===0)return
   position=m.position
   if(!clock){lastTick=0;raf=requestAnimationFrame(tick)}
   clock={pos:m.position,time,cycle:m.cycle,seconds:m.seconds,end,speed:m.speed||1}
 }else{
   const predicted=estimate(time)
   const drift=(m.position-predicted)*m.seconds/clock.speed
   clock.pos=Math.abs(drift)>.12?m.position:predicted+(m.position-predicted)*.18
   if(drift<-.12)position=m.position
   clock.time=time
 }
}
function draw(){waveView.render()}
function clearRegion(){waveView.clear()}
button('region',clearRegion)
async function prepare(){
 const version=++clipVersion
 clip=null
 $('#region').hidden=!region
 if(region)$('#region').textContent=mm((region[1]-region[0])*(current?.seconds||0))+' ×'
 $('#drag span').textContent=region?'拖出片段':'拖入 DAW'
 $('#convert').classList.toggle('on',convert)
 if(!current)return
 if(!convert&&!region){clip=current.path;return}
 $('#drag span').textContent='生成中…'
 try{
   const path=await call('clip',{path:current.path,a:region?.[0]||0,b:region?.[1]??1})
   if(version===clipVersion){
    clip=path
    $('#drag span').textContent=region?'拖出片段':'拖出 WAV'
   }
 }catch(e){if(version===clipVersion){notify(e.message);$('#drag span').textContent='生成失败'}}
}
button('convert',()=>{convert=!convert;prepare()})
$('#drag').ondragstart=e=>{
 e.preventDefault()
 if(clip)api.drag([clip])
 else notify('请等待片段生成')
}
async function update(values){
 const row=await call('update',{...values,id:current.id})
 if(current?.path!==row.path)return
 mergeRow(current,row)
 if(browsing()||historyTab()){
   const r=paths.find(t=>t.path===current.path)
   if(r)Object.assign(r,row)
   return track()
 }
 if(scope().favorites&&row.rating<4){track();return render(true)}
 let idx=paths.findIndex(r=>r.path===row.path)
 if(idx>=0){
  paths[idx]=row
  const el=list.querySelector(`[data-file="${idx}"]`)
  if(el)el.outerHTML=fileRow(row,idx)
 }
 track()
}
function rate(n){if(current?.id)update({rating:n===current.rating?0:n})}
$('#rating').onclick=e=>{const b=e.target.closest('button');if(b)rate(+b.dataset.n)}
button('similar',()=>{
 if(!current?.id)return
 if(current.state!==1)return analyzePaths([current.path])
 if(!pro)handoff=null
 ref={...current}
 $('#search').value=''
 render()
})
document.onkeydown=e=>{
 if(pro)call('activity')
 if(modal.open||e.isComposing)return
 const input=e.target.closest('input:not([type=range]),select')
 const chord=(e.ctrlKey?'Ctrl+':'')+(e.altKey?'Alt+':'')+(e.shiftKey?'Shift+':'')+(e.key.length===1?e.key.toUpperCase():e.key)
 const actions={
   [opt.focusKey]:()=>{$('#search').focus();$('#search').select()},
   [opt.modeKey]:()=>changeMode(),[opt.addKey]:()=>addToBasket(selected),
   [opt.basketKey]:()=>openBasket(),[opt.analyzeKey]:()=>analyzeSelection()
 }
 if(Object.hasOwn(actions,chord)&&!(input&&input.id!=='search'&&chord==='Tab')){
   e.preventDefault();if(!e.repeat)actions[chord]();return
 }
 if(e.key==='Escape'){
  if(region)clearRegion()
  else if(text()||ref){$('#clear').click();pane.focus()}
  else if(pro)call('hide')
  else stop()
  return
 }
 if(e.ctrlKey||e.altKey||e.metaKey)return
 if(inspector.slicing&&!input&&!e.shiftKey&&['BracketLeft','BracketRight'].includes(e.code)){
   e.preventDefault()
   if(!e.repeat)$(e.code==='BracketLeft'?'#slicePrev':'#sliceNext').click()
   return
 }
 if(input){
   if(e.target===$('#search')&&['ArrowDown','Enter'].includes(e.key)){
    e.preventDefault();pane.focus()
    render().then(()=>choose(0,true))
   }
   return
 }
 if(e.key===' '){e.preventDefault();if(!e.repeat)playing?stop():play()}
 else if(e.key==='ArrowDown'||e.key==='ArrowUp'){e.preventDefault();jump(e.key==='ArrowDown'?1:-1)}
 else if(e.key==='Enter')play(true)
 else if(/^[0-5]$/.test(e.key))rate(+e.key)
}


function pop(title,content){
 modal.className=''
 $('#content').scrollTop=0
 $('.dialogHead strong').textContent=title
 $('#content').innerHTML=content
 if(!modal.open){modal.showModal();call('busy',{value:true})}
}
function dismiss(){if(!libraryBusy)modal.close()}
modal.onclose=()=>{if(!modal.open)call('busy',{value:false})}
modal.onclick=e=>{if(e.target===modal&&e.clientX<modal.getBoundingClientRect().left)dismiss()}
button('dismiss',dismiss)
function menu(actions,note=''){
 $('#content').innerHTML=actions.map(([g,title],i)=>`<button data-action="${i}">${icon(g)}${esc(title)}</button>`).join('')+note
 $$('[data-action]').forEach(el=>el.onclick=()=>actions[el.dataset.action][2]())
}
button('allPacks',()=>{
 pop('素材包　'+meta.packs.length,'<input id="packQuery" placeholder="筛选素材包"><div id="packs"></div>')
 function show(){
  const s=$('#packQuery').value.toLowerCase()
  $('#packs').innerHTML=meta.packs.map((r,i)=>r.pack.toLowerCase().includes(s)?`<button data-j="${i}" class="packLink">${icon('folder')}<b>${esc(r.pack)}</b><span>${num(r.n)}</span></button>`:'').join('')
 }
 $('#packQuery').oninput=show;$('#packQuery').focus();show()
 $('#packs').onclick=e=>{const b=e.target.closest('button');if(b){choosePack(+b.dataset.j);dismiss()}}
})
function edit(){
 const r=current
 if(!r?.id)return
 pop('本地标签',`<p>${esc(r.name)}</p><p>${esc([r.alt&&'材质候选 '+r.alt,r.guess&&'听音分类 '+r.guess,r.warning,r.error].filter(Boolean).join(' · '))}</p>
 <label>分类</label><input id="custom" placeholder="${esc(r.category)}" value="${esc(r.custom)}">
 <label>材质</label><input id="fixed" placeholder="${esc(r.material)}" value="${esc(r.fixed)}">
 <label>个人标签</label><input id="tags" value="${esc(r.tags)}">
 <p>清空可恢复自动分类。只修改本地索引。</p><button id="save" class="primary">保存</button><button id="showFile">在资源管理器中显示</button>`)
 button('save',async()=>{await update({custom:$('#custom').value,fixed:$('#fixed').value,tags:$('#tags').value});dismiss();refresh()})
 button('showFile',()=>call('reveal',{path:r.path}))
}
button('edit',edit)
async function add(){
 const path=await call('pick')
 if(!path)return
 pop('连接目录',`<p>${esc(path)}</p><label>素材类型</label><select id="kind"><option>游戏音效</option><option>音乐采样</option></select><label>素材包分组</label><select id="depth"><option value="0">此目录为一个包</option><option value="1" selected>第一级子目录</option><option value="2">第二级子目录</option><option value="3">第三级子目录</option></select><button class="primary" id="addFast">只连接目录，立即浏览</button><button id="addIndex">连接并建立全库搜索索引</button><p>只连接时按需读取文件夹。选中的声音会单独加入索引。之后可随时增量刷新。</p>`)
 async function apply(scan){
   const root=await call('add',{path,depth:+$('#depth').value,kind:$('#kind').value})
   dismiss();open.add(root);treeMap.clear()
   if(scan)run({type:'scan',root})
   roots=await call('roots')
   if(!scan&&!pro)await changeMode()
   reset()
 }
 button('addFast',()=>apply(false));button('addIndex',()=>apply(true))
}
button('manage',()=>settings())
list.oncontextmenu=e=>{
 e.preventDefault()
 const el=e.target.closest('[data-file]')
 if(!el)return
 const i=+el.dataset.file,r=paths[i]
 const targets=selected.has(r.path)&&selected.size>1?[...selected]:[r.path]
 const withRow=async fn=>{
   dismiss()
   if(current?.path!==r.path||!current.id)await choose(i,false)
   if(current?.path===r.path)fn()
 }
 pop('声音操作','')
 menu([['audio-lines',targets.length>1?'分析所选 '+targets.length+' 条':'分析声音',()=>analyzePaths(targets)],
 ['music-2',targets.length>1?'音乐识别 · 所选 '+num(targets.length)+' 条':'音乐分析与校准',()=>targets.length>1?MusicJobs.batch(targets):MusicPanel.open(r.path)],
 ['shopping-basket',targets.length>1?'加入素材篮 · '+num(targets.length)+' 条':'加入素材篮',()=>{dismiss();addToBasket(targets)}],
 ['activity',targets.length>1?'技术检查 · 所选 '+num(targets.length)+' 条':'技术检查与偏好',()=>targets.length>1?batchQuality(targets):openPersonal(r)],
 ...(pro?[['locate-fixed','在资料库定位',()=>{dismiss();locateInLibrary(r)}]]:[]),
 ['scan-search','以音搜音',()=>openDiscovery(r)],
 ['tags','编辑标签',()=>withRow(edit)],['list-music','在列表中找相似',()=>withRow(()=>$('#similar').click())],
 ['folder','在资源管理器中显示',()=>{dismiss();call('reveal',{path:r.path})}]],
 `<p>${esc(r.path)}</p><p id="contextEstimate"></p>`)
 estimateContext(targets,$('#contextEstimate'))
}
async function init(){
 new ResizeObserver(draw).observe(canvas)
 applyOptions()
 syncLayout(await call('layout'))
 $('#auto').classList.toggle('on',auto);volume(gain)
 await useTransfer()
 roots=await call('roots')
 if(!localStorage.getItem('open'))roots.forEach(r=>open.add(r.path))
 const initialMode=pro
 if(pro)await render()
 await refresh()
 ready=true
 if(!pro||initialMode!==pro)await render()
 await restoreJobs()
 initModels().catch(e=>notify(e.message))
}
window.addEventListener('DOMContentLoaded',init)
