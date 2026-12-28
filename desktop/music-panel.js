'use strict'

// Keep automatic estimates and manual overrides separate. An absent field follows
// the analysis; an explicit null clears a value even after the next analysis.
window.MusicPanel=(()=>{
 const keys=['C','C#','D','D#','E','F','F#','G','G#','A','A#','B']
 const modes=[['major','大调'],['minor','小调'],['','单音']]
 const forms={loop:'Loop · 循环',oneshot:'One Shot · 单次'}
 const fields=['bpm','key','form']
 const errorText=e=>String(e?.message||e).replace(/^.*Error:\s*/,'')
 const keyLabel=k=>{
   const [note,mode]=k.split(' ')
   return note+' '+(modes.find(([v])=>v===(mode||''))?.[1]||mode)
 }
 const keyOptions=modes.map(([mode,label])=>`<optgroup label="${label}">${keys.map(note=>{
   const k=(note+' '+mode).trim()
   return `<option value="${k}">${keyLabel(k)}</option>`
 }).join('')}</optgroup>`).join('')
 const field=(name,title,id,editor)=>`<div class="musicField" data-music-field="${name}">
   <div class="musicCaption">
     <label for="${id}">${title}</label><span class="musicManual" hidden>手动</span>
     <small class="musicEstimate"></small>
   </div>
   <div class="musicEditor">${editor}
     <button data-auto="${name}" title="此项恢复自动" aria-label="${title}恢复自动">${icon('rotate-ccw')}</button>
   </div>
 </div>`
 let session=null
 function open(path){
   if(!path)return
   pop('音乐分析与校准',`<section id="musicPanel">
     <div class="musicSource">
       <strong title="${esc(path)}">${esc(attr(path))}</strong>
       <button id="musicRun" disabled>${icon('activity')}<span>开始分析</span></button>
     </div>
     <div class="musicFields">
       ${field('bpm','速度 BPM','musicBpm',`
         <input type="number" id="musicBpm" inputmode="decimal" min="20" max="400" step="any" placeholder="未定" title="输入 20–400 BPM，删除数字可手动清空">
         <button id="musicHalf" title="半速校准" aria-label="速度减半">÷2</button>
         <button id="musicDouble" title="倍速校准" aria-label="速度加倍">×2</button>`)}
       ${field('key','调性 / 单音','musicKey',`
         <select id="musicKey"><option value="">未定</option>${keyOptions}</select>`)}
       ${field('form','采样类型','musicForm',`
         <select id="musicForm"><option value="">未定</option>${Object.entries(forms).map(([v,t])=>`<option value="${v}">${t}</option>`).join('')}</select>`)}
       <section id="musicEvidence" hidden>
         <strong>识别依据</strong>
         <p id="musicRhythmNote"></p>
         <p id="musicKeyNote"></p>
       </section>
     </div>
     <div id="musicProgress"><span id="musicStatus" role="status"></span></div>
     <div class="musicActions">
       <button id="musicReset">${icon('rotate-ccw')}全部恢复自动</button>
       <button id="musicSave">${icon('check')}保存校准</button>
     </div>
   </section>`)
   modal.className='workflow musicDialog'
   const panel=$('#musicPanel'),run=$('#musicRun'),save=$('#musicSave'),reset=$('#musicReset')
   const status=$('#musicStatus'),half=$('#musicHalf'),double=$('#musicDouble')
   const editors={bpm:$('#musicBpm'),key:$('#musicKey'),form:$('#musicForm')}
   const groups=Object.fromEntries(fields.map(k=>[k,panel.querySelector('[data-music-field="'+k+'"]')]))
   let data=null,draft={},serial=0,running=false,saving=false
   const live=()=>panel.isConnected&&modal.open&&session?.panel===panel
   const changed=k=>draft[k]!==data?.overrides?.[k]
   const validBpm=()=>editors.bpm.validity.valid
   function tell(msg,failed=false){
     status.title=status.textContent=msg
     status.classList.toggle('failed',failed)
   }
   function hint(){
     if(!validBpm())tell('请输入 20–400 BPM，或留空。',true)
     else if(fields.some(changed))tell('有未保存的校准。保存后重新分析仍会保留手动值。')
     else tell(data?.analyzed?'百分比表示自动识别的置信度。校准只写入本地索引。':'可直接分析，也可以手动填写后保存。')
   }
   function controls(){
     const busy=running||saving
     panel.setAttribute('aria-busy',busy||!data)
     run.disabled=busy||!data
     save.disabled=busy||!data||!validBpm()||!fields.some(changed)
     reset.disabled=busy||!data||(!Object.keys(draft).length&&validBpm())
     const bpm=editors.bpm.valueAsNumber
     half.disabled=busy||!data||!validBpm()||!(bpm>=40)
     double.disabled=busy||!data||!validBpm()||!(bpm<=200)
     editors.bpm.setAttribute('aria-invalid',!validBpm())
     for(const k of fields){
       const manual=Object.hasOwn(draft,k)
       groups[k].querySelector('.musicManual').hidden=!manual
       groups[k].querySelector('[data-auto]').disabled=busy||!data||!manual
       editors[k].disabled=busy||!data
     }
   }
   function fill(k){
     editors[k].value=(Object.hasOwn(draft,k)?draft[k]:data.auto?.[k])??''
   }
   function render(result,retain=false){
     // Reanalysis may finish while a calibration is being edited.
     const editing=fields.filter(k=>retain&&data&&changed(k))
     const next={...result.overrides}
     for(const k of editing){
       if(Object.hasOwn(draft,k))next[k]=draft[k]
       else delete next[k]
     }
     data=result;draft=next
     run.querySelector('span').textContent=data.analyzed?'重新分析':'开始分析'
     for(const k of fields){
       const auto=data.auto?.[k],confidence=data[k+'_confidence']
       const value=auto==null?'未定':k==='form'?forms[auto]:k==='key'?keyLabel(auto):auto
       const pct=Number.isFinite(confidence)&&auto!=null?' · '+Math.round(confidence*100)+'%':''
       groups[k].querySelector('.musicEstimate').textContent=data.analyzed?'自动 '+value+pct:'待分析'
       if(!editing.includes(k)||!Object.hasOwn(draft,k))fill(k)
     }
     $('#musicRhythmNote').textContent=data.rhythm_note||''
     $('#musicKeyNote').textContent=data.key_note||''
     $('#musicEvidence').hidden=!(data.rhythm_note||data.key_note)
     controls()
     if(!running)hint()
   }
   function edit(k){
     const el=editors[k]
     draft[k]=el.value===''?null:k==='bpm'?el.valueAsNumber:el.value
     controls();hint()
   }
   function restore(list){
     for(const k of list){delete draft[k];fill(k)}
     controls();hint()
   }
   async function refresh(){
     if(!live()||saving)return
     const request=++serial
     try{
       const result=await call('musicInfo',{path})
       if(live()&&request===serial)render(result,true)
     }catch(e){
       if(!live()||request!==serial)return
       tell(errorText(e),true)
       if(!data){
         run.disabled=false
         run.querySelector('span').textContent='重新读取'
       }
     }
   }
   async function analyze(){
     if(saving||running)return
     if(!data){run.disabled=true;return refresh()}
     running=true;controls();tell('正在分析…')
     try{
       const result=await window.MusicJobs.run([path])
       if(!live())return
       const error=result?.rows?.[0]?.error
       if(error)tell(errorText(error),true)
       else if(result?.cancelled)tell('已取消分析')
       else hint()
     }catch(e){if(live())tell(errorText(e),true)}
     finally{running=false;if(live())controls()}
   }
   async function commit(){
     if(save.disabled)return
     ++serial;saving=true;controls();tell('正在保存…')
     try{
       const result=await call('musicSave',{path,overrides:{...draft}})
       if(live()){render(result);tell(Object.keys(draft).length?'校准已保存':'已恢复自动识别')}
       await window.MusicJobs.changed(result)
     }catch(e){if(live())tell(errorText(e),true)}
     finally{saving=false;if(live())controls()}
   }
   for(const k of fields){
     editors[k][k==='bpm'?'oninput':'onchange']=()=>edit(k)
     groups[k].querySelector('[data-auto]').onclick=()=>restore([k])
   }
   editors.bpm.onkeydown=e=>{
     if(e.key==='Enter'&&!e.isComposing){e.preventDefault();commit()}
   }
   for(const [button,factor] of [[half,.5],[double,2]]){
     button.onclick=()=>{
       editors.bpm.value=+(editors.bpm.valueAsNumber*factor).toFixed(3)
       edit('bpm')
     }
   }
   run.onclick=analyze;reset.onclick=()=>restore(fields);save.onclick=commit
   session={panel,refresh,live,path}
   controls();tell('正在读取…')
   return refresh()
 }
 modal.addEventListener('close',()=>{if(!modal.open)session=null})
 return {open,close(){if(session?.live())dismiss()},refresh(path){if(path===session?.path)return session?.refresh()}}
})()
