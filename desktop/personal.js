'use strict'

// Keep the current browser, waveform and user selection intact during exploration.
const personalPanel=(()=>{
 const sources={audio:'听音',index:'索引',both:'综合',cold:'探索'}
 const grades={clean:'正常',review:'建议复核',risk:'有风险',unknown:'待检查'}
 const pages=[['picks','personalPicks','sparkles','为你推荐'],['quality','personalQuality','activity','技术检查'],['settings','personalSettings','sliders-horizontal','学习设置']]
 const message=e=>String(e?.message||e).replace(/^.*Error:\s*/,'')
 const norm=p=>p.replaceAll('/','\\').toLowerCase()
 const grade=q=>Object.hasOwn(grades,q?.grade)?q.grade:'unknown'
 const gradeLabel=q=>grades[grade(q)]
 const fileName=row=>attr(row.path)
 const detail=row=>[row.seconds?mm(row.seconds):'',row.category,row.material!=='未定'?row.material:'',row.pack].filter(Boolean).join(' · ')
 const reason=row=>(row.reasons||[]).filter(Boolean).join(' · ')
 const buttonHTML=(prop,title,glyph)=>`<button ${prop} title="${title}" aria-label="${title}">${icon(glyph)}</button>`
 const playButton=()=>buttonHTML('data-pick-play','试听原件','play')
 const feedback=(row,added)=>`<div class="pickActions">
   ${buttonHTML('data-vote="1" aria-pressed="'+(row.vote===1)+'"','喜欢','heart')}
   ${buttonHTML('data-vote="-1" aria-pressed="'+(row.vote===-1)+'"','减少推荐','thumbs-down')}
   ${buttonHTML('data-pick-add',added?'已在素材篮':'加入素材篮',added?'check':'package-plus')}
 </div>`
 function badge(q){
   const title='技术检查 · '+(q?.full?'完整检查':'已有分析简报')+' · '+gradeLabel(q)
   return `<button data-check data-grade="${grade(q)}" title="${title}" aria-label="${title}">
     ${icon('activity')}<span>${gradeLabel(q)}</span></button>`
 }
 function hit(row,i,added){
   const source=sources[row.basis]||'探索'
   const score=Number.isFinite(row.affinity)?row.affinity.toFixed(3):''
   return `<article data-pick="${i}" draggable="true">
      ${playButton()}
      <div class="pickText" title="${esc(row.path+'\\n'+detail(row)+'\\n'+reason(row))}">
       <strong>${esc(fileName(row))}</strong><small>${esc(reason(row)||detail(row))}</small>
      </div>
      <div class="pickBasis" title="${esc(source+(score?' · 偏好排序分 '+score+'，仅供本次比较':'')+' · '+reason(row))}">
        ${source}${score?'<b>'+score+'</b>':''}
      </div>
      ${badge(row.quality)}
      ${feedback(row,added)}
    </article>`
 }
 function report(q){
   const score=q?.full&&Number.isFinite(q.score)?Math.round(q.score):null
   const title=q?.full?'完整检查':grade(q)==='unknown'?'暂无检查记录':'分析简报'
   const info=grade(q)==='unknown'?'点「完整检查」读取这条音频，原件保持不变。':
      q.full?'从 100 分起按风险扣分。失真或静音可能是有意设计。':'初筛只引用已有分析。完整检查会读取整条音频并给出技术分。'
   return `<div class="qualityIntro" data-grade="${grade(q)}">
     <div class="qualityMark">${score===null?icon('activity'):'<b>'+score+'</b><small>/100</small>'}</div>
     <div><strong>${title}${grade(q)!=='unknown'?' · '+gradeLabel(q):''}</strong><small>${info}</small></div>
    </div>
    ${q?.issues?.length?`<div class="qualityIssues">${q.issues.map(x=>`<div data-severity="${esc(x.severity)}">
      ${icon(x.severity==='info'?'info':'triangle-alert')}<div><b>${esc(x.title)}${q.full&&x.penalty?'<em>−'+esc(x.penalty)+' 分</em>':''}</b><small>${esc(x.detail)}</small></div>
    </div>`).join('')}</div>`:''}
    ${q?.metrics?.length?`<dl class="qualityMetrics">${q.metrics.map(x=>`<div><dt>${esc(x.label)}</dt><dd>${esc(x.value)}</dd></div>`).join('')}</dl>`:''}`
 }
 let session=null
 function open(entry=null,initial='picks'){
   session?.close()
   const snapshot=entry?.path?entry:current?.path?current:null
   const start=entry?.path?'quality':initial
   pop('偏好与音质',`<section id="personal">
    <nav aria-label="偏好与音质">${pages.map(([key,id,glyph,text])=>`<button id="${id}" data-page="${key}">${icon(glyph)}${text}</button>`).join('')}</nav>
    <div data-pane="picks" hidden>
     <div class="pickFilter">
      <select id="pickScene" aria-label="推荐场景"><option value="all">全部素材</option><option value="fx">游戏音效</option><option value="music">音乐采样</option></select>
      <select id="pickModel" aria-label="推荐模型" title="仅使用这个模型的本地听音记录">${Object.keys(modelNames).map(m=>`<option value="${m}">${esc(modelLabel(m))}</option>`).join('')}</select>
      <button id="pickRefresh" title="按当前偏好更新推荐" aria-label="刷新推荐">${icon('refresh-cw')}<span>刷新推荐</span></button>
     </div>
     <div id="pickSummary"></div>
     <div id="pickResults" tabindex="0" role="region" aria-label="为你推荐"></div>
    </div>
    <div data-pane="quality" hidden>
     <div id="qualitySource"></div>
     <div class="qualityToolbar">
      <span>技术分与个人偏好分开显示</span>
      <button id="qualityRun">${icon('activity')}<span>完整检查</span></button>
     </div>
     <div id="qualityReport" tabindex="0" role="region" aria-label="技术检查报告"></div>
    </div>
    <div data-pane="settings" hidden>
     <div class="learnBlock">
      <strong>推荐依据</strong>
      <p>4–5 星表示喜欢，1–2 星表示少推荐。3 星和未评分保持中立。直接点喜欢或减少推荐优先，再点一次可撤销。</p>
      <div id="learnStats"></div><button id="learnProjects">REAPER 工程引用与学习</button>
     </div>
     <div class="learnBlock">
      <label for="learnBehavior"><strong>从使用习惯学习</strong><input type="checkbox" role="switch" id="learnBehavior" disabled></label>
      <p>默认关闭。开启后只在本机累计已收录声音的试听、加篮和发起拖出次数。未评分时，试听至少 3 次、加篮或发起拖出会作为辅助线索。无法判断 DAW 是否接收。关闭后保留次数，停止记录和使用。</p>
     </div>
     <div class="learnBlock">
      <strong>重置学习数据</strong>
      <p>清除所有场景的喜欢、减少推荐、行为次数和工程引用，并关闭学习和同步。保留原件、星级、标签和技术检查记录。星级仍会影响推荐。</p>
      <button id="learnReset" disabled>${icon('trash-2')}清除学习数据</button>
      <div id="learnWarning" hidden>
       <b>清除后无法撤销，确定继续吗？</b>
       <div><button id="learnKeep">取消</button><button id="learnConfirm">确认清除</button></div>
      </div>
     </div>
    </div>
    <div id="personalFoot"><span id="personalStatus" role="status"></span><progress hidden></progress><button id="personalCancel" hidden>取消</button></div>
   </section>`)
   modal.className='workflow personalDialog'
   const panel=$('#personal'),tabs=Array.from(panel.querySelectorAll('[data-page]'))
   const parts=Array.from(panel.querySelectorAll('[data-pane]'))
   const scene=$('#pickScene'),model=$('#pickModel'),refresh=$('#pickRefresh'),summary=$('#pickSummary')
   const list=$('#pickResults'),source=$('#qualitySource'),result=$('#qualityReport'),run=$('#qualityRun')
   const behavior=$('#learnBehavior'),reset=$('#learnReset'),warning=$('#learnWarning')
   const keep=$('#learnKeep'),confirm=$('#learnConfirm'),stats=$('#learnStats')
   const status=$('#personalStatus'),progress=$('#personalFoot progress'),cancel=$('#personalCancel')
   let pane='',busy='',cancelling=false,tracks=[],active=-1,preview=null,dirty=false,loaded=false
   let selectedRow=snapshot?{...snapshot}:null,info=null,serial=0,timer=0,validReport=false
   let saved=new Set(get('basket',[]).map(norm))
   const alive=()=>panel.isConnected&&modal.open
   const hasBasket=row=>saved.has(norm(row.path))
   const same=(a,b)=>a&&b&&norm(a.path)===norm(b.path)
   const hint=()=>pane==='settings'?'学习数据仅保存在本机':pane==='quality'?'检查音频不会改写原件':
      dirty?'偏好已保存，刷新推荐后更新排序':tracks.length?'↑ ↓ 试听 · 空格停止 · 拖动原件到 DAW':'推荐仅使用本地素材'
   function tell(text='',error=false,temporary=false){
     clearTimeout(timer)
     status.title=status.textContent=text||hint()
     status.classList.toggle('failed',error)
     if(temporary)timer=setTimeout(()=>{if(alive()&&!busy)tell()},3200)
   }
   function controls(){
     const long=busy==='recommend'||busy==='quality'
     for(const el of [...tabs,scene,model,refresh,keep,confirm])el.disabled=!!busy
     run.disabled=!!busy||!selectedRow||!validReport
     reset.disabled=behavior.disabled=!!busy||!info
     cancel.hidden=progress.hidden=!long
     cancel.disabled=cancelling
     panel.setAttribute('aria-busy',!!busy)
   }
   function begin(task,text){
     busy=task;cancelling=false
     progress.removeAttribute('value')
     tell(text);controls()
   }
   function end(){
     busy='';cancelling=false;controls()
   }
   async function abort(){
     if(!['recommend','quality'].includes(busy)||cancelling)return
     cancelling=true;controls();tell('正在取消…')
     try{await call('cancelPersonal')}
     catch(e){if(alive()&&busy){cancelling=false;controls();tell(message(e),true)}}
   }
   function updateWarning(value){
     warning.hidden=!value
     reset.hidden=value
     if(value)keep.focus()
   }
   function showLearning(data){
     info=data
     behavior.checked=!!info.behavior
     stats.innerHTML=`<span>主动标记 <b>${num(info.votes)}</b> 条</span><span>行为记录 <b>${num(info.events)}</b> 次</span>`
     controls()
   }
   function showQuality(){
     const row=selectedRow
     source.innerHTML=row?`<div class="qualityTrack">
       ${playButton()}<div class="pickText" title="${esc(row.path)}">
       <strong>${esc(fileName(row))}</strong><small>${esc(detail(row)||row.path)}</small></div>
       ${feedback(row,hasBasket(row))}
       </div>${reason(row)?`<small class="pickReason">推荐依据 · ${esc(reason(row))}</small>`:''}`:''
     result.innerHTML=!row?`<div class="pickEmpty">${icon('audio-lines')}<strong>还没选中声音</strong><small>从推荐列表点技术状态，或右键库内声音进行检查。</small></div>`:
       validReport?report(row.quality):''
     result.scrollTop=0
     run.querySelector('span').textContent=row?.quality?.full?'重新检查':'完整检查'
     controls()
   }
   function renderList(data){
     tracks=data.rows
     const count=tracks.length,cold=!data.positive&&!data.implicit||count&&tracks.every(r=>r.basis==='cold')
     const context=`喜欢 ${num(data.positive-data.implicit)} · 减少 ${num(data.negative)} · 听音样本 ${num(data.vectors)}${data.implicit?' · 行为样本 '+num(data.implicit):''}`
     summary.innerHTML=`<strong>${cold?'探索':'推荐'} ${num(count)} 条</strong>
       <small>${cold?'点喜欢或减少推荐，刷新后查看变化':context}</small>`
     summary.title='候选 '+num(data.total)+' 条 · '+context+' · 听音只比较相同模型'
     list.innerHTML=tracks.map((row,i)=>hit(row,i,hasBasket(row))).join('')||
      `<div class="pickEmpty">${icon('headphones')}<strong>暂无推荐</strong>
       <small>换个场景试试，或确认素材库已连接，并有未评价的声音。</small></div>`
     list.scrollTop=0
     loaded=true;dirty=false
     if(count)list.focus({preventScroll:true})
   }
   async function recommend(){
     if(busy||!alive())return
     halt()
     active=-1;loaded=false;tracks=[];summary.textContent='';list.replaceChildren()
     begin('recommend','正在匹配偏好…')
     try{
       const data=await call('recommend',{model:model.value,scene:scene.value})
       if(!alive())return
       if(data?.cancelled||cancelling){tell('已取消，可点刷新推荐重试');return}
       renderList(data);tell()
     }catch(e){if(alive())tell(message(e),true)}
     finally{if(alive())end()}
   }
   async function inspect(){
     if(busy||!selectedRow||!alive())return
     const {path}=selectedRow
     begin('quality','正在检查原件…')
     try{
       const quality=await call('quality',{path})
       if(!alive())return
       if(quality?.cancelled||cancelling){tell('检查已取消');return}
       selectedRow.quality=quality
       const i=tracks.findIndex(row=>same(row,selectedRow))
       if(i>=0){
         tracks[i].quality=quality
         list.children[i].querySelector('[data-check]').outerHTML=badge(quality)
       }
       window.dispatchEvent(new CustomEvent('qualityChecked',{detail:{path,quality}}))
       showQuality();tell('完整检查已完成',false,true)
     }catch(e){if(alive())tell(message(e),true)}
     finally{if(alive())end()}
   }
   async function switchTo(page,row=null){
     if(busy||!alive())return
     const seq=++serial
     halt();updateWarning(false)
     pane=page;info=null;validReport=false
     for(const tab of tabs)tab.setAttribute('aria-pressed',tab.dataset.page===pane)
     for(const el of parts)el.hidden=el.dataset.pane!==pane
     controls();tell()
     if(pane==='picks'){
       if(!loaded)return recommend()
       list.focus({preventScroll:true});return
     }
     if(row)selectedRow=row
     if(pane==='quality'){
       source.replaceChildren();result.replaceChildren()
       if(!selectedRow){showQuality();return}
       tell('读取技术信息…')
     }else{stats.textContent='读取本机设置…';tell()}
     try{
       const data=await call('personalState',pane==='quality'?{path:selectedRow.path}:{})
       if(!alive()||seq!==serial)return
       if(pane==='quality'){
         selectedRow.quality=data.quality
         selectedRow.vote=data.vote
         validReport=true
         showQuality()
       }else showLearning(data)
       tell()
     }catch(e){if(alive()&&seq===serial){stats.textContent='';tell(message(e),true)}}
   }
   async function learning(change){
     if(busy||!info)return
     begin('save','正在保存…')
     try{
       const data=await changeLearning(change)
       if(!alive())return
       showLearning(data);loaded=false;dirty=false
       if(change.reset&&selectedRow)selectedRow.vote=0
       updateWarning(false)
       tell(change.reset?'学习数据已清除，已保留原有星级':data.behavior?'已启用本机行为学习':'已停止记录和使用行为次数')
     }catch(e){
       if(alive()){behavior.checked=!!info.behavior;tell(message(e),true)}
     }finally{if(alive())end()}
   }
   async function vote(row,n){
     if(busy)return
     begin('save','正在保存偏好…')
     try{
       const value=await saveVote(row.path,row.vote===n?0:n)
       if(!alive())return
       row.vote=value
       if(same(row,selectedRow))selectedRow.vote=value
       const i=tracks.findIndex(item=>same(item,row))
       if(i>=0)tracks[i].vote=value
       for(const container of [i>=0?list.children[i]:null,same(row,selectedRow)?source:null]){
         if(!container)continue
         for(const b of container.querySelectorAll('[data-vote]')){
           b.setAttribute('aria-pressed',+b.dataset.vote===value)
           b.title=b.ariaLabel=(+b.dataset.vote===value?'撤销':'')+(+b.dataset.vote===1?'喜欢':'减少推荐')
         }
       }
       dirty=true
       tell((value>0?'喜欢':value<0?'减少推荐':'已撤销标记')+' · 刷新推荐后生效',false,true)
     }catch(e){if(alive())tell(message(e),true)}
     finally{if(alive())end()}
   }
   function add(row){
     if(!row||busy)return
     const added=addToBasket([row.path])
     saved=new Set(get('basket',[]).map(norm))
     const ok=hasBasket(row)
     if(ok){
       const i=tracks.findIndex(x=>same(row,x))
       for(const container of [i>=0?list.children[i]:null,same(row,selectedRow)?source:null]){
         const btn=container?.querySelector('[data-pick-add]')
         if(btn){btn.innerHTML=icon('check');btn.title=btn.ariaLabel='已在素材篮'}
       }
     }
     tell(ok?(added?'已加入素材篮':'已在素材篮'):'未能保存到素材篮',!ok,true)
   }
   function mark(i){
     list.querySelector('.focused')?.classList.remove('focused')
     active=i;list.children[i]?.classList.add('focused')
   }
   function halt(ended=false){
     if(!preview)return
     const {btn,id}=preview
     preview=null
     btn.innerHTML=icon('play');btn.title=btn.ariaLabel='试听原件';btn.classList.remove('on')
     if(!ended&&playId===id)call('stop').catch(e=>{if(alive())tell(message(e),true)})
   }
   async function audition(row,el,toggle=true){
     if(!row||busy)return
     if(toggle&&same(preview?.row,row)){halt();return}
     if(playing)stop()
     halt()
     const btn=el.querySelector('[data-pick-play]'),id=++playId
     if(pane==='picks'){
       list.focus({preventScroll:true});el.scrollIntoView({block:'nearest'})
     }
     btn.innerHTML=icon('square');btn.title=btn.ariaLabel='停止试听';btn.classList.add('on')
     preview={row,btn,id}
     try{
       await call('play',{path:row.path,gain,device:opt.device,latency:opt.latency,start:0,end:1,a:0,loop:false,playId:id})
     }catch(e){if(preview?.id===id){halt(true);tell(message(e),true)}}
   }
   function action(e){
     const node=e.target.closest('[data-pick],.qualityTrack')
     if(!node||busy)return
     const i=+node.dataset.pick,row=pane==='quality'?selectedRow:tracks[i]
     if(!row)return
     if(pane==='picks'){mark(i);selectedRow=row}
     const voteButton=e.target.closest('[data-vote]')
     if(voteButton)return vote(row,+voteButton.dataset.vote)
     if(e.target.closest('[data-pick-add]'))return add(row)
     if(e.target.closest('[data-check]'))return switchTo('quality',row)
     audition(row,node)
   }
   function event(m){
     if(!alive())return
     if(m.event==='personalProgress'&&['quality','recommend'].includes(busy)&&!cancelling&&m.total>0){
       progress.max=m.total;progress.value=m.done
       tell((busy==='quality'?'检查原件':'匹配偏好')+' · '+Math.min(100,Math.floor(100*m.done/m.total))+'%')
     }
     if(!preview)return
     if(['hidden','finderPlayback'].includes(m.event)||m.event==='ended'&&m.playId===preview.id)halt(true)
     if(m.event==='failure'){halt(true);tell(m.error,true)}
   }
   function close(){
     clearTimeout(timer);halt();abort();session=null
   }
   session={event,close}
   scene.value=get('pickScene','all')
   if(!scene.value)scene.value='all'
   model.value=modelState.model
   for(const tab of tabs)tab.onclick=()=>switchTo(tab.dataset.page)
   scene.onchange=()=>{save('pickScene',scene.value);recommend()}
   refresh.onclick=model.onchange=recommend
   source.onclick=list.onclick=action
   run.onclick=inspect
   cancel.onclick=abort
   button('learnProjects',()=>design.projects())
   behavior.onchange=()=>learning({behavior:behavior.checked})
   reset.onclick=()=>updateWarning(true)
   keep.onclick=()=>updateWarning(false)
   confirm.onclick=()=>learning({reset:true})
   list.ondragstart=e=>{
     e.preventDefault()
     const hit=e.target.closest('[data-pick]')
     if(!hit||busy)return
     const i=+hit.dataset.pick
     halt();mark(i)
     if(pro&&!prefs.pin){dismiss();call('busy',{value:false})}
     api.drag([tracks[i].path])
   }
   panel.onkeydown=e=>{
     if(e.isComposing||busy||pane!=='picks'||!tracks.length||e.target.matches('select'))return
     const chord=(e.ctrlKey?'Ctrl+':'')+(e.altKey?'Alt+':'')+(e.shiftKey?'Shift+':'')+(e.key.length===1?e.key.toUpperCase():e.key)
     if(chord===opt.addKey&&list.contains(e.target)){
       e.preventDefault();add(tracks[+(e.target.closest('[data-pick]')?.dataset.pick??Math.max(0,active))]);return
     }
     if(e.ctrlKey||e.altKey||e.metaKey)return
     const step=e.key==='ArrowDown'?1:e.key==='ArrowUp'?-1:0
     if(step||e.target===list&&[' ','Enter'].includes(e.key)){
       e.preventDefault()
       if(!step&&e.repeat)return
       const i=Math.min(tracks.length-1,Math.max(0,active+step))
       mark(i);selectedRow=tracks[i];audition(tracks[i],list.children[i],!step)
     }
   }
   switchTo(start)
 }
 api.events(m=>session?.event(m))
 modal.addEventListener('close',()=>{if(!modal.open)session?.close()})
 new MutationObserver(()=>{if(!$('#personal'))session?.close()}).observe($('#content'),{childList:true})
 return {open}
})()
function openPersonal(entry=null,page='picks'){return personalPanel.open(entry,page)}
