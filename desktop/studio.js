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
const pane=$('#pane'),list=$('#list'),modal=$('#modal')
const subjects=['category','material','status','order']
const mm=v=>{if(!Number.isFinite(v))return '—';const n=Math.round(v*100);return [Math.floor(n/6000),Math.floor(n/100)%60,n%100].map(x=>String(x).padStart(2,'0')).join(':').replace(/:(\d\d)$/,'.$1')}
const text=()=>$('#search').value.trim()
const browsing=()=>pro&&!text()&&tab==='tree'&&!ref
const historyTab=()=>pro&&!text()&&tab==='recent'&&!ref
const pathName=(path)=>attr(path).replace(/\.[^\.]+$/,'')
function saveView(){
 views[pro?'production':'library']={
   query:$('#search').value,scroll:pane.scrollTop,ref,pack,source,tab,
   filters:subjects.map(k=>$('#'+k).value)
 }
}
function restoreView(view){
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
function syncLayout(p){
 const before=pro
 const changed=before!==(p.mode==='production')
 if(ready&&changed&&!switching)saveView()
 prefs=p
 pro=p.mode==='production'
 document.body.classList.toggle('production',pro)
 applyTheme()
 document.title='SoundShelf Studio · '+(pro?'制作模式':'资料库')
 for(const b of $$('.mode button')){
   const here=b.id===p.mode
   b.setAttribute('aria-pressed',here)
   b.title=b.id==='library'?(here?'当前为资料库 · 浏览素材包与分类':'返回资料库 · Tab'):(here?'当前为制作模式 · 试听并拖入 DAW':'进入制作模式 · Tab')
   if(!here)b.setAttribute('aria-keyshortcuts','Tab')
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
 $('#search').placeholder=pro?'全库搜索':'搜索声音、材质、素材包或标签'
 $('#hint').textContent=pro?(p.shortcut?(p.hotkey||'Alt+Shift+S')+'  隐藏 / 唤回':'左边缘停靠唤回'):'Space  试听　·　↑ ↓  切换　·　1–5  评分　·　Tab  制作模式'
 if(ready&&changed){
   if(modal.open)dismiss()
   restoreView(views[p.mode])
 }
 draw()
}
api.layout(syncLayout)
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
 pack=meta.packs[i]
 source='';ref=null
 $('#search').value=''
 subjects.forEach(k=>$('#'+k).value='')
 covers();render()
}
$('#covers').onclick=e=>{const el=e.target.closest('[data-pack]');if(el)choosePack(+el.dataset.pack)}
async function refresh(){
 roots=await call('roots')
 meta=await call('summary')
 for(const [key,title] of [['category','分类'],['material','材质']]){
   const el=$('#'+key),value=el.value
   el.innerHTML=`<option value="">${title}</option>`+meta[key].map(t=>`<option>${esc(t)}</option>`).join('')
   if(meta[key].includes(value))el.value=value
 }
 covers()
}
function reset(){
 source='';pack=null;ref=null;tab='tree'
 $('#search').value=''
 subjects.forEach(k=>$('#'+k).value='')
 covers();render()
}
button('reset',reset)
button('clear',()=>{$('#search').value='';ref=null;render()})
$('#search').oninput=()=>{
 ref=null
 $('#clear').hidden=!text()
 clearTimeout(debounce)
 debounce=setTimeout(()=>render(),opt.searchDelay)
}
subjects.forEach(k=>$('#'+k).onchange=()=>{ref=null;render()})
$$('[data-source]').forEach(el=>el.onclick=()=>{
 source=el.dataset.source;pack=null;ref=null;covers();render()
})
$$('[data-tab]').forEach(el=>el.onclick=()=>{
 tab=el.dataset.tab;$('#search').value='';ref=null;render()
})
function scope(){
 const s={text:text(),favorites:pro?tab==='favorites'&&!text():source==='stars',ref:ref?.id,model:ref?.analysis_model||modelState.model}
 if(!pro){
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
 const ext=attr(r.path).split('.').pop().toUpperCase()
 const name=pathName(r.path)
 return `<div class="row grid ${selected.has(r.path)?'active':''}" data-file="${i}" draggable="true" title="${esc(r.path)}"><span class="file">${icon(r.warning||r.state===-1?'triangle-alert':r.state===1?'circle-check':'audio-lines',r.warning||r.state===-1?'flag':r.state===1?'checked':'')}<b>${esc(name)}</b><small class="filetype">${esc(ext)}</small></span><span>${esc(r.category||'')}</span><span>${r.candidate&&!r.mat&&!r.fixed?'≈ ':''}${esc(r.material==='未定'?'—':r.material)}</span><span>${esc(r.pack)}</span><span class="clock">${mm(r.seconds)}</span><span class="stars ${r.rating?'gold':''}">${icon('star')} ${r.rating||''}</span></div>`
}
async function page(no,append){
 fetching=true
 try{
  const result=await call('query',{...scope(),offset:append?results.length:0})
  if(!result||no!==requestNo)return
  if(!append){
    total=result.total;results=[];list.innerHTML=''
    $('#matchCount').textContent=num(total)+' 条'
    $('#total').textContent=`声音名称　/　${num(total)}`
    $('#count').textContent=pro?num(total)+' 条声音':`${num(total)} 条声音　·　已分析 ${num(meta.done)} / ${num(meta.total)}`
  }
  const base=results.length
  results.push(...result.rows);paths=results
  list.insertAdjacentHTML('beforeend',result.rows.map((r,i)=>fileRow(r,i+base)).join(''))
  if(!results.length){
    if(!roots.length)empty('连接你的第一个素材文件夹','添加目录','addHere')
    else empty('没有匹配的素材')
  }
  if(!current&&results.length)choose(0,false)
 }catch(e){
  if(no===requestNo){
    notify(e.message)
    if(ref||$('#order').value==='taste'){ref=null;$('#order').value='';render()}
  }
 }finally{if(no===requestNo)fetching=false}
}
pane.onscroll=()=>{
 if(!fetching&&!browsing()&&!historyTab()&&results.length<total&&pane.scrollTop+pane.clientHeight>pane.scrollHeight-190)page(requestNo,true)
}
async function render(keep=false,scroll=0){
 clearTimeout(debounce)
 const no=++requestNo
 const old=keep?pane.scrollTop:scroll
 fetching=false
 if(!keep){selected=new Set(current?[current.path]:[]);syncQuick()}
 $('#clear').hidden=!text()
 $$('#sources button').forEach(b=>b.classList.toggle('selected',b.dataset.source===source))
 $$('.tabs [data-tab]').forEach(b=>b.classList.toggle('selected',!text()&&!ref&&b.dataset.tab===tab))
 $('#matchCount').hidden=!(pro&&(text()||ref))
 $('#reloadTree').hidden=!browsing()
 subjects.forEach(k=>$('#'+k).classList.toggle('on',!!$('#'+k).value))
 const label=ref?'相似声音 · '+pathName(ref.path):(!pro?pack?.pack:'')
 $('#scope').hidden=!label
 $('#scope').innerHTML=label?`<span>${esc(label)}</span><button>清除 ×</button>`:''
 $('#scope').onclick=()=>{ref=null;pack=null;covers();render()}
 if(browsing()){
   await tree(no)
 }else if(historyTab()){
   paths=recent.filter(t=>roots.some(r=>t.path.startsWith(r.path+'\\')))
   list.innerHTML=paths.map(fileRow).join('')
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
   const path=entry.path,dir=entry.dir,opened=open.has(path)
   const t=depth<=2&&dir?tint(entry.name):color
   if(!dir)files.push(entry)
   out.push(`<div class="branch ${depth===0?'root ':''}${dir?'dir':'audio'} ${selected.has(path)?'active':''}" style="--depth:${Math.min(9,depth)};--tint:${t}" ${dir?`data-dir="${esc(path)}"`:`data-file="${files.length-1}" draggable="true"`} title="${esc(path)}">${dir?icon(opened?'chevron-down':'chevron-right','arrow'):'<span style="width:12px"></span>'}${icon(dir?(depth===0?'hard-drive':opened?'folder-open':'folder'):'audio-lines','node')}<b>${esc(entry.name)}</b>${depth===0?`<span class="badge">${entry.kind==='游戏音效'?'SFX':'SAMPLE'}</span>`:''}</div>`)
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
}
button('reloadTree',()=>{treeMap.clear();render(true)})
list.onclick=e=>{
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
 api.drag(selected.has(path)?[...selected]:[path])
}


function track(){
 const r=current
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
 syncQuick()
}
async function choose(i,listen=true,entry=null){
 const r=entry||paths[i]
 if(!r)return
 const serial=++stamp
 current={...r}
 selected=new Set([r.path])
 highlight()
 if(!entry)list.querySelector(`[data-file="${i}"]`)?.scrollIntoView({block:'nearest'})
 region=null;position=0;bars=[];clip=null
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
 call('play',{path,gain,loop,start:position,end,a,playId:++playId,device:opt.device,latency:opt.latency})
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
   $('#time').textContent=mm(position*(current?.seconds||0));paintTime=t
 }
}
function estimate(now){
 if(!clock)return position
 return Math.min(clock.end,clock.pos+Math.max(0,Math.min(130,now-clock.time))*.001/clock.seconds)
}
function tick(now){
 if(!playing||!clock)return
 const step=opt.fps?1000/opt.fps:0
 if(!step||now-lastTick>=step-.7){
   position=Math.max(position,estimate(now));paintHead();lastTick=now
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
   clock={pos:m.position,time,cycle:m.cycle,seconds:m.seconds,end}
 }else{
   const predicted=estimate(time)
   const drift=(m.position-predicted)*m.seconds
   clock.pos=Math.abs(drift)>.12?m.position:predicted+(m.position-predicted)*.18
   clock.time=time
 }
}
function draw(){
 const dpr=window.devicePixelRatio||1
 const w=canvas.clientWidth,h=canvas.clientHeight
 if(!w||!h)return
 paintWidth=w
 for(const c of [canvas,played]){
   if(c.width!==Math.round(w*dpr))c.width=Math.round(w*dpr)
   if(c.height!==Math.round(h*dpr))c.height=Math.round(h*dpr)
 }
 needle.hidden=!bars.length
 const ctx=canvas.getContext('2d')
 ctx.setTransform(dpr,0,0,dpr,0,0);ctx.clearRect(0,0,w,h)
 const len=current?.seconds||0
 $('#time').textContent=mm(position*len)
 const line=(x,y,y2,c)=>{ctx.fillStyle=c;ctx.fillRect(x,y,1,y2-y)}
 const ticks=pro?4:10
 for(let n=0;n<ticks;n++){
  let x=Math.round(w*n/ticks)
  line(x,0,h,'#ffffff12')
  if(len>0){
   ctx.fillStyle='#888b95';ctx.font='9px Plex'
   ctx.fillText(len<60?(len*n/ticks).toFixed(2):mm(len*n/ticks).slice(0,5),x+4,9)
  }
 }
 const mid=Math.round((h+13)*.5)
 ctx.fillStyle='#ffffff1f';ctx.fillRect(0,mid,w,1)
 const m=Math.max(.00001,...bars)
 const cols=Math.floor(w/(opt.barWidth|| (pro?2:2.7)))
 const g=ctx.createLinearGradient(0,13,0,h)
 g.addColorStop(0,'#ffab78');g.addColorStop(.56,'#ff754e');g.addColorStop(1,'#cf472d')
 if(bars.length)for(let i=0;i<cols;i++){
   const f=i/cols
   let v=0
   for(let j=Math.floor(f*bars.length);j<(i+1)*bars.length/cols;j++)v=Math.max(v,bars[j]||0)
   const a=Math.max(1,(h-16)*.48*Math.pow(v/m,opt.wavePower))
   ctx.fillStyle=region&&(f<region[0]||f>region[1])?'#77747b':g
   ctx.fillRect(f*w,mid-a,w/cols*.72,2*a)
 }
 if(region){
   ctx.fillStyle='#ff87502b';ctx.fillRect(region[0]*w,0,(region[1]-region[0])*w,h)
   for(const x of region)line(x*w,0,h,'#ffae82')
 }
 const overlay=played.getContext('2d')
 overlay.clearRect(0,0,played.width,played.height)
 overlay.drawImage(canvas,0,0)
 overlay.globalCompositeOperation='source-in'
 overlay.fillStyle='#ffe8d8'
 overlay.fillRect(0,0,played.width,played.height)
 overlay.globalCompositeOperation='source-over'
 paintHead()
}
new ResizeObserver(draw).observe(canvas)
const where=e=>Math.max(0,Math.min(1,(e.clientX-canvas.getBoundingClientRect().left)/canvas.clientWidth))
canvas.onpointerdown=e=>{
 if(!current)return
 down=where(e);canvas.setPointerCapture(e.pointerId)
 call('busy',{value:true})
}
canvas.onpointermove=e=>{
 if(down===null)return
 region=[down,where(e)].sort((a,b)=>a-b)
 draw()
}
canvas.onpointerup=e=>{
 if(down===null)return
 call('busy',{value:false})
 const end=where(e)
 region=Math.abs(down-end)*canvas.clientWidth<4?null:[down,end].sort((a,b)=>a-b)
 down=null;position=region?.[0]??end
 if(playing)play()
 prepare();draw()
}
canvas.onpointercancel=()=>{down=null;call('busy',{value:false})}
function clearRegion(){region=null;if(playing)play();prepare();draw()}
canvas.ondblclick=clearRegion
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
 }catch(e){notify(e.message);$('#drag span').textContent='生成失败'}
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
 if((pro&&tab==='favorites'&&!text()||!pro&&source==='stars')&&row.rating<4){track();return render(true)}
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
 ref={...current}
 $('#search').value=''
 render()
})
document.onkeydown=e=>{
 if(pro)call('activity')
 if(modal.open)return
 const input=e.target.closest('input:not([type=range]),select')
 if(e.ctrlKey&&e.key.toLowerCase()==='f'){e.preventDefault();$('#search').focus();$('#search').select();return}
 if(e.key==='Escape'){
  if(region)clearRegion()
  else if(text()||ref){$('#clear').click();pane.focus()}
  else if(pro)call('hide')
  else stop()
  return
 }
 if(e.ctrlKey&&e.key==='Enter'){e.preventDefault();if(!e.repeat)analyzeSelection();return}
 if(input){
   if(e.target===$('#search')&&['ArrowDown','Enter'].includes(e.key)){
    e.preventDefault();pane.focus()
    render().then(()=>choose(0,true))
   }
   return
 }
 if(e.key==='Tab'&&!e.ctrlKey&&!e.altKey&&!e.shiftKey){e.preventDefault();if(!e.repeat)changeMode();return}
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
function dismiss(){modal.close()}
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
function folders(){
 pop('素材库与工作方式','')
 const actions=[
 ['folder-plus','添加目录',add],['refresh-cw','增量刷新所有目录',()=>run({type:'scan'})],
 ['audio-lines','分析中心',jobs],['folder','打开索引与截取片段目录',()=>call('clips')],
 ['panel-left',prefs.edge?'关闭屏幕左缘停靠唤回':'开启屏幕左缘停靠唤回',async()=>{
   if(!prefs.shortcut&&prefs.edge)return notify('全局快捷键被占用，请保留鼠标唤回')
   syncLayout(await call('edge'));folders()
 }]]
 menu(actions,`<p>${prefs.shortcut?(prefs.hotkey||'Alt+Shift+S')+'　显示或隐藏':'全局快捷键已被占用'}<br>Tab　切换制作模式<br>${prefs.edge?'鼠标停靠左边缘中段唤回。':''}固定图钉可持续显示。拖放时会暂时让出面板位置。</p><label>已连接目录</label>`+
 roots.map((r,i)=>`<button class="packLink" data-root="${i}">${icon('hard-drive')}<b>${esc(r.path)}</b><span>管理</span></button>`).join(''))
 $$('[data-root]').forEach(b=>b.onclick=()=>{
   const r=roots[b.dataset.root]
   pop('目录设置','')
   menu([['refresh-cw','建立或刷新此目录索引',()=>run({type:'scan',root:r.path})],['unlink','从索引移除…',()=>{
    pop('确认移除',`<p>${esc(r.path)}<br>此目录的本地标签和评分会移除。原始音频和拖出片段将保留。</p><button class="warn" id="remove">移除本地索引与评分</button>`)
    button('remove',async()=>{
      await call('remove',{path:r.path});dismiss();treeMap.clear();current=null;selected.clear();syncQuick();stop();bars=[];clip=null;draw()
      $('#trackname').textContent='选择声音';$('#details').textContent='';$('#rating').innerHTML=''
      await refresh();reset()
    })
   }]],`<p>${esc(r.path)}　·　${esc(r.kind)}</p>`)
 })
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
 ['tags','编辑标签',()=>withRow(edit)],['scan-search','找相似',()=>withRow(()=>$('#similar').click())],
 ['folder','在资源管理器中显示',()=>{dismiss();call('reveal',{path:r.path})}]],
 `<p>${esc(r.path)}</p><p id="contextEstimate"></p>`)
 estimateContext(targets,$('#contextEstimate'))
}
async function init(){
 applyOptions()
 syncLayout(await call('layout'))
 $('#auto').classList.toggle('on',auto);volume(gain)
 roots=await call('roots')
 if(!localStorage.getItem('open'))roots.forEach(r=>open.add(r.path))
 await refresh()
 ready=true
 await render()
 await restoreJobs()
 initModels().catch(e=>notify(e.message))
}
window.addEventListener('DOMContentLoaded',init)

