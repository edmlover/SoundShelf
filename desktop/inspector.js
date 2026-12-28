'use strict'

// Display choices persist. Audition offsets start neutral on each launch.
const inspector=(()=>{
 const saved=get('soundInspector',{})||{}
 const views=['wave','rgb','spectrum']
 const state={
   mode:views.includes(saved.mode)?saved.mode:'wave',
   slicing:saved.slicing===true,
   sensitivity:Number.isInteger(saved.sensitivity)?Math.max(0,Math.min(100,saved.sensitivity)):60,
   speed:1,pitch:0,sync,follow
 }
 const settings=[
   ['Speed','速度',.5,2,.01,1,'速度倍率'],
   ['Pitch','移调',-12,12,1,0,'移调半音'],
   ['Sensitivity','灵敏度',0,100,1,60,'切片灵敏度，值越高越容易识别较弱的起音']
 ]
 const field=([name,label,min,max,step,initial,title])=>`
   <div class="inspectField">
     <label for="inspect${name}" title="${title}">${label}</label>
     <input id="inspect${name}" aria-label="${title}" type="range" min="${min}" max="${max}" step="${step}" value="${initial}">
     <button data-default="${name}" title="点击恢复默认${label}" aria-label="恢复默认${label}"></button>
   </div>`
 $('#scopeWave').insertAdjacentHTML('beforebegin',`
  <div id="inspector">
   <div class="inspectViews" role="group" aria-label="波形显示">
    <button data-view="wave" title="常规波形">${icon('audio-lines')}波形</button>
    <button data-view="rgb" title="RGB 波形 · 红色低频，绿色中频，蓝色高频" aria-label="RGB 波形"><span class="inspectRgb"><i>R</i><i>G</i><i>B</i></span></button>
    <button data-view="spectrum" title="频谱 · 横轴为时间，纵轴为频率">${icon('chart-no-axes-column')}频谱</button>
   </div>
   <button id="sliceToggle" title="按起音切片 · 点击波形选片试听，按住 Shift 点击定位" aria-label="瞬态切片">
    ${icon('scissors')}<span><span class="inspectExtra">瞬态</span>切片</span>
   </button>
   <div id="sliceNav" role="group" aria-label="切片试听" hidden>
    <button id="slicePrev" title="上一片 · [" aria-keyshortcuts="[" aria-label="上一片">${icon('chevron-left')}</button>
    <button id="sliceReplay" aria-label="试听当前片段"><span></span><small></small></button>
    <button id="sliceNext" title="下一片 · ]" aria-keyshortcuts="]" aria-label="下一片">${icon('chevron-right')}</button>
   </div>
   <button id="inspectRetry" hidden title="重新读取声音特征">${icon('refresh-cw')}重试</button>
   <span id="inspectGuide"></span>
   <button id="inspectTune" aria-expanded="false" aria-controls="inspectPanel" aria-label="变速移调与切片灵敏度">
    ${icon('sliders-horizontal')}<span id="inspectCaption">试听调节</span><b id="inspectReadout"></b>
   </button>
   <button id="inspectExpand" aria-label="放大波形区" aria-pressed="false" title="放大波形区">${icon('maximize-2')}</button>
   <section id="inspectPanel" aria-label="试听调节与瞬态切片" hidden>
    <div class="inspectTitle">
     <strong>试听调节</strong>
     <button id="inspectCompare" aria-pressed="false" title="临时恢复原速原调，再点一次返回调节值">原声对比</button>
     <button id="inspectReset" title="还原速度和移调">${icon('rotate-ccw')}复位</button>
     <button id="inspectDone" aria-label="收起调节" title="收起调节">${icon('x')}</button>
    </div>
    ${field(settings[0])}
    <div class="inspectSteps">${[.5,.75,1,1.25,1.5,2].map(n=>`<button data-speed="${n}">${n}×</button>`).join('')}</div>
    ${field(settings[1])}
    <div class="inspectSens">
     <button id="inspectSliceSwitch" aria-label="瞬态切片">${icon('scissors')}瞬态切片<span></span></button>
     ${field(settings[2])}
    </div>
    <p>仅改变主播放器试听，拖出保留原速原调。</p>
   </section>
  </div>`)
 const root=$('#inspector'),panel=$('#inspectPanel'),expand=$('#inspectExpand')
 const nav=$('#sliceNav'),replay=$('#sliceReplay'),guide=$('#inspectGuide')
 const tune=$('#inspectTune'),compare=$('#inspectCompare'),preview=$('#inspectReadout')
 const speed=$('#inspectSpeed'),pitch=$('#inspectPitch'),sensitivity=$('#inspectSensitivity')
 const slicing=$('#sliceToggle'),sliceSwitch=$('#inspectSliceSwitch')
 let cuts=[],busy=false,error='',bypass=false,timer=0,lastAudition=''
 const emit=(name,detail)=>window.dispatchEvent(new CustomEvent(name,{detail}))
 function changed(detail){
   if(detail!=='audition'&&detail!=='retry'){
     const {mode,slicing,sensitivity}=state
     save('soundInspector',{mode,slicing,sensitivity})
   }
   emit('inspectChange',detail)
 }
 function sync(data={}){
   cuts=data.cuts||[]
   busy=!!data.loading
   error=String(data.error||'')
   drawStatus()
 }
 function sliceIndex(){
   if(cuts.length<3)return -1
   const at=region?.[0]??position
   const next=cuts.findIndex(x=>x>at+1e-7)
   return next<1?cuts.length-2:next-1
 }
 let shown=-1
 function follow(){
   if(!state.slicing||cuts.length<3||busy||error)return
   const at=region?.[0]??position
   if(shown>=0&&cuts[shown]<=at&&at<cuts[shown+1])return
   shown=sliceIndex()
   replay.querySelector('span').textContent=shown+1
   replay.title='试听第 '+(shown+1)+' 片，共 '+(cuts.length-1)+' 片'
 }
 function auditionSlice(step){
   const count=cuts.length-1
   if(!state.slicing||count<2||busy||error)return
   let i=(sliceIndex()+step+count)%count
   if(!region&&position===0&&step===1){
     // Skip an almost silent lead-in when stepping from the beginning.
     const lead=bars.slice(0,Math.floor(cuts[1]*bars.length))
     i=lead.length&&Math.max(...lead)<Math.max(...bars)*.016?1:0
   }
   emit('inspectSlice',i)
 }
 function drawStatus(){
   const active=state.slicing,need=active||state.mode!=='wave'
   const loading=busy&&need,failed=!!error&&need
   const valid=active&&!loading&&!failed&&cuts.length>2
   const i=valid?sliceIndex()+1:0
   shown=i-1
   for(const b of [slicing,sliceSwitch])b.setAttribute('aria-pressed',active)
   for(const b of root.querySelectorAll('[data-view]'))b.setAttribute('aria-pressed',b.dataset.view===state.mode)
   root.classList.toggle('cutting',active)
   root.classList.toggle('reading',loading)
   root.setAttribute('aria-busy',loading)
   nav.hidden=!active||failed
   $('#inspectRetry').hidden=!failed
   $('#inspectRetry').title=failed?error+' · 点击重试':'重新读取声音特征'
   for(const b of nav.querySelectorAll('button'))b.disabled=!valid
   replay.querySelector('span').textContent=valid?i:loading?'…':'—'
   replay.querySelector('small').textContent=valid?' / '+(cuts.length-1):''
   replay.title=valid?'试听第 '+i+' 片，共 '+(cuts.length-1)+' 片':loading?'正在检测瞬态':'暂无切点，可提高灵敏度'
   sliceSwitch.querySelector('span').textContent=active?(valid?cuts.length-1+' 片':loading?'检测中':failed?'失败':'暂无切点'):'关闭'
   guide.textContent=failed?error:loading?'正在读取声音特征…':
       active?(valid?'点选试听 · [ ] 换片 · Shift + 单击定位 · 拖动自选':'暂无切点，可在试听调节中提高灵敏度'):
       state.mode==='rgb'?'红 · 低频　绿 · 中频　蓝 · 高频':
       state.mode==='spectrum'?'横轴时间 · 纵轴频率':''
   guide.title=guide.textContent
   guide.classList.toggle('fault',failed)
 }
 function toggleSlices(){
   state.slicing=!state.slicing
   drawStatus();changed('slice')
 }
 for(const b of root.querySelectorAll('[data-view]'))b.onclick=()=>{
   if(state.mode===b.dataset.view&&!error)return
   state.mode=b.dataset.view
   drawStatus();changed('view')
 }
 slicing.onclick=sliceSwitch.onclick=toggleSlices
 button('slicePrev',()=>auditionSlice(-1))
 button('sliceReplay',()=>auditionSlice(0))
 button('sliceNext',()=>auditionSlice(1))
 button('inspectRetry',()=>changed('retry'))

 function setReadout(input,text){
   const fraction=(input.valueAsNumber-Number(input.min))/(Number(input.max)-Number(input.min))
   input.style.setProperty('--amount',fraction*100+'%')
   input.setAttribute('aria-valuetext',text)
   input.nextElementSibling.textContent=text
 }
 function showAudition(){
   const rate=+speed.value,tone=+pitch.value
   const modified=rate!==1||tone!==0
   if(!modified)bypass=false
   state.speed=bypass?1:rate
   state.pitch=bypass?0:tone
   const rateLabel=rate.toFixed(2)+'×',note=(tone>0?'+':'')+tone
   setReadout(speed,rateLabel)
   setReadout(pitch,note+' 半音')
   setReadout(sensitivity,sensitivity.value+'%')
   compare.disabled=$('#inspectReset').disabled=!modified
   compare.setAttribute('aria-pressed',bypass)
   compare.textContent=bypass?'返回调节':'原声对比'
   for(const b of panel.querySelectorAll('[data-speed]'))b.setAttribute('aria-pressed',rate===+b.dataset.speed)
   tune.classList.toggle('altered',modified&&!bypass)
   const detail=bypass?'原声':rateLabel+' · '+note+' 半音'
   $('#inspectCaption').textContent=bypass?'原声':'试听调节'
   preview.textContent=detail
   tune.title='试听调节 · '+detail+' · 切片灵敏度 '+sensitivity.value+'%'
 }
 function applyAudition(delay=0){
   clearTimeout(timer)
   showAudition()
   const key=state.speed+'/'+state.pitch
   if(key===lastAudition)return
   const send=()=>{lastAudition=key;changed('audition')}
   if(delay)timer=setTimeout(send,delay)
   else send()
 }
 function adjust(){
   state.sensitivity=+sensitivity.value
   showAudition()
   changed('sensitivity')
 }
 for(const el of [speed,pitch]){
   el.oninput=()=>{bypass=false;applyAudition(160)}
   el.onchange=()=>{bypass=false;applyAudition()}
 }
 sensitivity.oninput=adjust
 sensitivity.onchange=()=>{if(+sensitivity.value!==state.sensitivity)adjust()}
 for(const [name,,,,,initial] of settings){
   const control=$('#inspect'+name)
   const reset=()=>{control.value=initial;control.onchange()}
   control.nextElementSibling.onclick=control.ondblclick=reset
 }
 for(const b of panel.querySelectorAll('[data-speed]'))b.onclick=()=>{
   speed.value=b.dataset.speed;bypass=false;applyAudition()
 }
 button('inspectReset',()=>{speed.value=1;pitch.value=0;applyAudition()})
 compare.onclick=()=>{bypass=!bypass;applyAudition()}
 function open(value){
   panel.hidden=!value
   tune.setAttribute('aria-expanded',value)
   if(!value&&panel.contains(document.activeElement))tune.focus({preventScroll:true})
 }
 tune.onclick=()=>open(panel.hidden)
 button('inspectDone',()=>open(false))
 document.addEventListener('pointerdown',e=>{
   if(!panel.hidden&&!panel.contains(e.target)&&!tune.contains(e.target))open(false)
 },true)
 // Retain main list geometry while temporarily using the full window for inspection.
 const header=$('header')
 function fit(){
   if(expanded())document.body.style.setProperty('--inspectTop',header.getBoundingClientRect().bottom+'px')
 }
 function expanded(){return document.body.classList.contains('inspectTall')}
 function zoom(value){
   open(false)
   document.body.classList.toggle('inspectTall',value)
   expand.setAttribute('aria-pressed',value)
   expand.innerHTML=icon(value?'minimize-2':'maximize-2')
   expand.title=value?'还原波形区 · Esc':'放大波形区'
   expand.setAttribute('aria-label',expand.title)
   fit()
 }
 expand.onclick=()=>zoom(!expanded())
 new ResizeObserver(fit).observe(header)
 root.addEventListener('keydown',e=>{
   if(e.key==='Tab'&&!panel.hidden||e.key==='Enter'||e.target.matches('input[type=range]')&&
     (e.key.startsWith('Arrow')||e.key==='Home'||e.key==='End'||e.key.startsWith('Page')))e.stopPropagation()
 })
 document.addEventListener('keydown',e=>{
   if(e.key!=='Escape'||modal.open||e.isComposing)return
   if(!panel.hidden)open(false)
   else if(expanded())zoom(false)
   else return
   e.stopImmediatePropagation()
   e.preventDefault()
 },true)
 window.addEventListener('blur',()=>open(false))
 new MutationObserver(()=>{if(modal.open)open(false)}).observe(modal,{attributes:true,attributeFilter:['open']})
 sensitivity.value=state.sensitivity
 lastAudition='1/0'
 showAudition()
 drawStatus()
 return state
})()
