'use strict'

// Keep retrieval and preview separate from the main list's filters, scroll,
// selection and clip. Only a deliberate basket action changes saved data.
const discoveryPanel=(()=>{
 let session=null
 const examples=['玻璃碎裂','木头敲击','金属碰撞']
 const labels={audio:'听音',index:'索引',both:'综合'}
 const sources={audio:'同模型声音向量',index:'文件名、素材包或标签等索引信息',both:'声音向量与索引信息'}
 const errorText=e=>String(e?.message||e).replace(/^.*Error:\s*/,'')
 const field=(id,name)=>`<label for="discovery${id}">${name}
   <input id="discovery${id}" type="range" min="0" max="100" value="0" step="1">
   <output for="discovery${id}">0</output></label>`
 const control=(action,title,glyph)=>`<button data-${action} title="${title}" aria-label="${title}">${icon(glyph)}</button>`
 function hit(row,i,basket){
   const info=[row.seconds!=null&&mm(row.seconds),row.category,row.material!=='未定'&&row.material,row.pack].filter(Boolean).join(' · ')
   const collected=basket.has(row.path.toLowerCase())
   const scoreInfo=[sources[row.source]||'相关性']
   if(Number.isFinite(row.transientScore))scoreInfo.push('瞬态 '+row.transientScore.toFixed(3))
   if(Number.isFinite(row.spectrumScore))scoreInfo.push('频谱 '+row.spectrumScore.toFixed(3))
   return `<div data-hit="${i}" title="${esc(row.path)}" draggable="true">
     ${control('audition','试听原件','play')}
     <div class="discoverName"><b>${esc(attr(row.path))}</b><small>${esc(info)}</small></div>
     <span class="discoverRank" title="${esc(scoreInfo.join(' · '))} · 排序分，非概率">
       ${labels[row.source]||'相关'}<b>${Number.isFinite(row.score)?row.score.toFixed(3):'—'}</b>
     </span>
     ${control('as-ref','换成这条参考音频','scan-search')}
     ${control('collect',collected?'已在素材篮':'加入素材篮',collected?'check':'package-plus')}
   </div>`
 }
 function open(entry=null){
   session?.close()
   pop('智能搜索',`<section id="discovery">
     <select id="discoveryModel" aria-label="搜索模型" title="仅切换搜索模型，保留分析设置">
       ${Object.keys(modelNames).map(k=>`<option value="${k}">${esc(modelLabel(k))}</option>`).join('')}
     </select>
     <div class="discoverPrompt">
       <input type="search" id="discoveryText" placeholder="描述声音，如清脆的玻璃碎裂" maxlength="200" aria-label="中文声音描述" autocomplete="off" spellcheck="false">
       <button id="discoveryRun" disabled></button>
     </div>
     <div id="discoveryReference">
       <button id="discoveryPick">${icon('audio-lines')}<span></span></button>
       <button id="discoveryClear" title="去掉参考音频" aria-label="去掉参考音频">${icon('x')}</button>
       <button id="discoveryCurrent" title="使用主列表选中的音频">用所选</button>
       <button id="discoveryTune" aria-controls="discoveryWeights" aria-expanded="false">${icon('sliders-horizontal')}精排</button>
     </div>
     <div id="discoveryWeights" hidden>
       ${field('Transient','瞬态')}${field('Spectrum','频谱')}
       <small>精排最多返回 30 条。0 不启用，100 与模型等权。</small>
     </div>
     <div id="discoveryStatus" role="status" hidden></div>
     <small id="discoveryChanged" role="status" hidden>条件已变更，点击搜索更新结果</small>
     <div id="discoveryResults" tabindex="0" role="region" aria-label="智能搜索结果"></div>
     <div id="discoveryHint"></div>
   </section>`)
   modal.className='workflow discoveryDialog'
   const panel=$('#discovery'),input=$('#discoveryText'),results=$('#discoveryResults'),status=$('#discoveryStatus')
   const run=$('#discoveryRun'),model=$('#discoveryModel'),picker=$('#discoveryPick'),tune=$('#discoveryTune')
   const clear=$('#discoveryClear'),use=$('#discoveryCurrent'),weights=$('#discoveryWeights'),hint=$('#discoveryHint')
   const transient=$('#discoveryTransient'),spectrum=$('#discoverySpectrum')
   const buttons=[input,model,picker,tune,clear,use,transient,spectrum]
   const selectedFile=selected.size===1?[...selected][0]:null
   let path='',rows=[],active=-1,preview=null,busy=false,cancelling=false,picking=false
   let lastQuery='',hintTimer
   const visible=()=>modal.open&&panel.isConnected
   const options=()=>({text:input.value.trim(),path,model:model.value,threads:modelThreads(),
     transient:path?+transient.value:0,spectrum:path?+spectrum.value:0})
   function tip(message=''){
     clearTimeout(hintTimer)
     hint.textContent=message||(rows.length?'↑ ↓ 试听 · 空格播放或停止 · 拖动原件到 DAW':'仅在本机检索 · 外部参考音频不会入库')
     hint.title=hint.textContent+(rows.length&&!message?' · '+opt.addKey+' 加入素材篮 · '+opt.focusKey+' 修改描述':'')
     if(message)hintTimer=setTimeout(()=>tip(),3500)
   }
   function notice(message='',error=false){
     status.classList.toggle('warn',error)
     status.hidden=!message
     status.title=status.textContent=message
   }
   function controls(){
     for(const el of buttons)el.disabled=busy||picking
     run.disabled=cancelling||picking||(!busy&&!path&&!input.value.trim())
     run.textContent=busy?(cancelling?'取消中':'取消'):'搜索'
     run.classList.toggle('cancel',busy)
     clear.hidden=tune.hidden=!path
     use.hidden=!!path||!selectedFile||offlineFile({path:selectedFile})
     if(selectedFile)use.title='用作参考 · '+selectedFile
     if(!path)expand(false)
     panel.classList.toggle('hasRef',!!path)
     picker.querySelector('span').textContent=path?attr(path):'选择或拖入参考音频'
     picker.title=path?'更换参考音频 · '+path:'从本机选择一个参考音频'
     tune.classList.toggle('on',!!path&&(+transient.value>0||+spectrum.value>0))
     if(lastQuery){
       const changed=!busy&&!status.classList.contains('warn')&&lastQuery!==JSON.stringify(options())
       panel.querySelector('#discoveryChanged').hidden=!changed
       status.hidden=changed||!status.textContent
     }
   }
   function expand(on){
     weights.hidden=!on
     tune.setAttribute('aria-expanded',String(on))
   }
   function setReference(file=''){
     path=file||''
     controls()
     input.focus()
   }
   async function pick(getPath){
     if(busy||picking)return
     picking=true;controls()
     try{
       const file=await getPath()
       if(file&&visible())path=file
     }catch(e){notice(errorText(e),true)}
     finally{picking=false;controls();if(visible())input.focus()}
   }
   function empty(title='',note=''){
     results.innerHTML=`<div class="discoveryEmpty">
       ${icon(title?'scan-search':'audio-lines')}
       <strong>${esc(title||'中文语义搜索 · 以音搜音')}</strong>
       <small>${esc(note||'输入描述或选择参考音频，也可以一起使用。')}</small>
       <div>${examples.map(x=>`<button data-example>${x}</button>`).join('')}</div>
     </div>`
   }
   function show(data){
     rows=data.rows
     const count=`${num(rows.length)} 条 · 听音覆盖 ${num(data.analyzed)} / ${num(data.total)}`
     const notes=[...(data.concepts||[])]
     if(path&&data.analyzed)notes.unshift(data.cached?'复用参考向量':'临时分析参考')
     if(path&&rows.length&&(+transient.value||+spectrum.value)){
       const skipped=rows.length-data.reranked
       notes.unshift(`精排 ${num(data.reranked)} 条`+(skipped>0?`，跳过 ${num(skipped)} 条`:''))
     }
     if(!data.analyzed&&rows.length)notes.unshift('仅匹配索引')
     notice(count)
     if(notes.length){
       const detail=document.createElement('small')
       detail.textContent=notes.join(' · ')
       status.title+=' · '+detail.textContent
       status.append(detail)
     }
     if(!rows.length){
       if(!data.total)empty('暂无可检索的素材','请检查素材库是否已连接并建好索引。')
       else if(!data.analyzed){
         empty('当前模型还没有分析记录','请用该档模型分析库内声音，或切换到已分析的档位。')
         if(data.alternative){
           const retry=document.createElement('button')
           retry.id='discoveryRetry'
           retry.textContent='改用 '+modelLabel(data.alternative)+' 搜索'
           retry.onclick=()=>{model.value=data.alternative;search()}
           results.querySelector('.discoveryEmpty>div').replaceChildren(retry)
         }
       }
       else if(path&&data.cached&&data.analyzed===1)empty('只有参考音频完成了分析','结果会排除参考音频本身。请用同一档模型分析更多声音。')
       else empty('没有找到匹配的声音','换个描述、模型或参考音频试试。')
     }else{
       const basket=new Set(get('basket',[]).map(x=>x.toLowerCase()))
       results.innerHTML=rows.map((r,i)=>hit(r,i,basket)).join('')
       results.scrollTop=0
     }
     tip()
   }
   function progress(m){
     if(!busy||cancelling||!visible())return
     const known=m.total>0
     notice(m.phase+(known?` · ${num(m.done)} / ${num(m.total)}`:''))
     const bar=document.createElement('progress')
     bar.setAttribute('aria-label',m.phase)
     if(known){bar.max=m.total;bar.value=m.done}
     status.append(bar)
   }
   async function cancel(){
     if(!busy||cancelling)return
     cancelling=true;controls()
     notice('正在取消搜索…')
     try{await call('cancelDiscovery')}
     catch(e){if(busy){cancelling=false;controls();notice(errorText(e),true)}}
   }
   async function search(){
     if(busy||picking||(!path&&!input.value.trim()))return
     stopPreview()
     busy=true;rows=[];active=-1
     const p=options()
     lastQuery=JSON.stringify(p)
     expand(false);controls();tip()
     results.replaceChildren()
     progress({phase:path?'正在比对参考音频…':'正在检索声音…'})
     try{
       const data=await call('discover',p)
       if(!visible())return
       if(cancelling||data?.cancelled){notice('搜索已取消');empty()}
       else show(data)
     }catch(e){
       if(visible()){notice(cancelling?'搜索已取消':errorText(e),!cancelling);empty()}
     }finally{
       busy=cancelling=false
       if(visible()){controls();if(rows.length)results.focus();else input.focus()}
     }
   }
   function mark(i){
     results.querySelector('.focused')?.classList.remove('focused')
     active=i
     results.children[i]?.classList.add('focused')
   }
   function stopPreview(ended=false){
     if(!preview)return
     const btn=preview.btn
     btn.innerHTML=icon('play')
     btn.title=btn.ariaLabel='试听原件'
     btn.classList.remove('on')
     if(!ended&&preview.id===playId)call('stop').catch(e=>tip(errorText(e)))
     preview=null
   }
   async function listen(i,toggle=true){
     if(!rows[i])return
     if(toggle&&preview?.index===i){stopPreview();return}
     if(playing)stop()
     stopPreview()
     mark(i)
     const row=results.children[i],btn=row.querySelector('[data-audition]')
     results.focus({preventScroll:true})
     row.scrollIntoView({block:'nearest'})
     btn.innerHTML=icon('square')
     btn.title=btn.ariaLabel='停止试听'
     btn.classList.add('on')
     const id=++playId
     preview={id,index:i,btn}
     try{await call('play',{path:rows[i].path,gain,device:opt.device,latency:opt.latency,start:0,end:1,a:0,loop:false,playId:id})}
     catch(e){if(preview?.id===id){stopPreview(true);tip(errorText(e))}}
   }
   function collect(i){
     if(!rows[i])return
     const path=rows[i].path,btn=results.children[i].querySelector('[data-collect]')
     const added=addToBasket([path])
     if(added||get('basket',[]).some(p=>p.toLowerCase()===path.toLowerCase())){
       btn.innerHTML=icon('check')
       btn.title=btn.ariaLabel='已在素材篮'
       tip((added?'已加入素材篮 · ':'已在素材篮 · ')+attr(path))
     }else tip('未能保存到素材篮')
   }
   function event(m){
     if(m.event==='discoveryProgress')progress(m)
     if(!preview)return
     if(['hidden','finderPlayback'].includes(m.event)||m.event==='ended'&&m.playId===preview.id)stopPreview(true)
     if(m.event==='failure'){stopPreview();tip(m.error)}
   }
   function close(){
     clearTimeout(hintTimer)
     stopPreview()
     if(busy)cancel()
     session=null
   }
   session={close,event}
   model.value=entry?.state===1&&Object.hasOwn(modelNames,entry.analysis_model)?entry.analysis_model:modelState.model
   model.onchange=input.oninput=controls
   picker.onclick=()=>pick(()=>call('referencePick'))
   use.onclick=()=>setReference(selectedFile)
   clear.onclick=()=>setReference()
   tune.onclick=()=>expand(weights.hidden)
   for(const slider of [transient,spectrum])slider.oninput=()=>{
     slider.nextElementSibling.textContent=slider.value
     controls()
   }
   run.onclick=()=>busy?cancel():search()
   panel.ondragover=e=>{
     e.preventDefault()
     if(!busy&&!picking&&e.dataTransfer.types.includes('Files')){
       e.dataTransfer.dropEffect='copy'
       panel.classList.add('receiving')
     }
   }
   panel.ondragleave=e=>{if(!panel.contains(e.relatedTarget))panel.classList.remove('receiving')}
   panel.ondrop=e=>{
     e.preventDefault()
     panel.classList.remove('receiving')
     if(busy||picking)return
     const files=e.dataTransfer.files
     if(files.length!==1)return tip('请一次拖入一个音频文件')
     pick(()=>api.referenceDrop(files[0]))
   }
   results.onclick=e=>{
     const sample=e.target.closest('[data-example]')
     if(sample){input.value=sample.textContent;controls();search();return}
     const el=e.target.closest('[data-hit]')
     if(!el)return
     const i=+el.dataset.hit
     if(e.target.closest('[data-collect]'))collect(i)
     else if(e.target.closest('[data-as-ref]')){stopPreview();setReference(rows[i].path)}
     else listen(i)
   }
   results.ondragstart=e=>{
     e.preventDefault()
     const el=e.target.closest('[data-hit]')
     if(!el)return
     const i=+el.dataset.hit
     stopPreview();mark(i)
     if(pro&&!prefs.pin){dismiss();call('busy',{value:false})}
     api.drag([rows[i].path])
   }
   panel.onkeydown=e=>{
     if(e.isComposing||e.repeat&&e.key!=='ArrowDown'&&e.key!=='ArrowUp')return
     const chord=(e.ctrlKey?'Ctrl+':'')+(e.altKey?'Alt+':'')+(e.shiftKey?'Shift+':'')+(e.key.length===1?e.key.toUpperCase():e.key)
     if(chord===opt.focusKey){e.preventDefault();input.focus();input.select();return}
     if(chord===opt.addKey&&results.contains(e.target)){
       e.preventDefault()
       const hit=e.target.closest('[data-hit]')
       collect(hit?+hit.dataset.hit:active)
       return
     }
     if(e.target===input&&e.key==='Enter'){e.preventDefault();search();return}
     if(!rows.length||e.target.closest('select,input[type=range]'))return
     if(['ArrowDown','ArrowUp'].includes(e.key)&&!e.ctrlKey&&!e.altKey){
       e.preventDefault()
       listen(Math.min(rows.length-1,Math.max(0,active+(e.key==='ArrowDown'?1:-1))),false)
     }else if(e.target===results&&[' ','Enter'].includes(e.key)){
       e.preventDefault();listen(Math.max(0,active))
     }
   }
   setReference(entry?.path)
   tip()
   if(path)return search()
   empty()
 }
 api.events(m=>session?.event(m))
 modal.addEventListener('close',()=>{if(!modal.open)session?.close()})
 new MutationObserver(()=>{if(!$('#discovery'))session?.close()}).observe($('#content'),{childList:true})
 return {open}
})()
function openDiscovery(entry=null){return discoveryPanel.open(entry)}
