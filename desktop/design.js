'use strict'
const design=(()=>{
 let closePreview=null, refreshProjects=null
 const fail=e=>String(e.message||e).replace(/^.*Error:\s*/,'')
 modal.addEventListener('close',()=>{if(!modal.open){closePreview?.();closePreview=null;refreshProjects=null}})
 api.events(m=>{
   if(m.event==='projectsChanged')refreshProjects?.()
   if(m.event==='projectError'&&modal.open&&$('#projectStatus'))$('#projectStatus').textContent=fail(m.error)
   if(m.event==='ended'||m.event==='failure')closePreview?.(m)
 })
 function projects(){
   pop('工程引用与归档',`<section id="projectView">
    <div class="designTools"><button id="projectBack">${icon('arrow-left')}素材篮</button><button id="projectScript">${icon('folder-open')}定位 Lua 动作</button></div>
    <button id="flImport">${icon('folder-input')}核对 FL Studio 导出目录</button>
    <p>REAPER 在动作列表加载并运行 Lua 文件，每个工程运行一次。FL 请选择单个工程的 Project data files 导出目录。</p>
    <label><input type="checkbox" disabled id="projectEnabled">接收 REAPER 已保存工程的引用</label>
    <label><input type="checkbox" disabled id="projectLearn">将记录用于个性化推荐</label>
    <p>仅本机保存名称、路径摘要与引用统计。副本需核对并确认，FL 仅表示文件依赖。按工程去重，停止接收会保留历史。</p>
    <p id="projectStatus" role="status"></p><div id="projectRows"></div>
    <div class="designTools"><button id="projectReload">刷新</button><button id="projectClear">清空并停用</button></div>
   </section>`)
   modal.className='workflow projectDialog'
   const view=$('#projectView'),status=$('#projectStatus'),rows=$('#projectRows')
   const active=()=>modal.open&&view.isConnected
   let serial=0
   async function refresh(change){
     if(!active())return
     const request=++serial
     try{
       const data=change?await call('projectOptions',change):await call('projectState')
       if(!active()||request!==serial)return
       for(const [key,sel] of [['enabled','#projectEnabled'],['learn','#projectLearn']]){
         const box=$(sel)
         box.disabled=false;box.checked=data[key]
         box.onchange=()=>{box.disabled=true;refresh({[key]:box.checked})}
       }
       status.textContent=(data.enabled?'正在接收':'同步关闭')+' · '+data.projects.length+' 个工程'+(data.learn?' · 参与推荐':' · 仅统计')
       $('#projectClear').disabled=!data.projects.length&&!data.enabled&&!data.learn
       rows.innerHTML=data.projects.map((p,i)=>`<article>
          <strong>${p.code.startsWith('fl-')?'FL':'REAPER'} · ${esc(p.name)}</strong><small>${dateLabel(p.updated)} · ${p.sounds} 条 / ${p.items} ${p.code.startsWith('fl-')?'个文件':'个片段'} · 未匹配 ${p.missed}</small>
          <div class="designTools"><button data-inspect="${i}">查看引用</button><button data-deps="${i}">核对与归档</button><button data-remove="${i}">移除</button></div>
          <div class="projectItems" hidden></div></article>`).join('')||'<p>尚无记录。请在已保存的工程中运行动作。</p>'
       rows.onclick=async e=>{
         const b=e.target.closest('button')
         if(!b)return
         if(b.hasAttribute('data-deps'))return dependencyView.open(data.projects[b.dataset.deps].code)
         const p=data.projects[b.dataset.inspect??b.dataset.remove]
         if(!p)return
         if(b.hasAttribute('data-remove')){
           if(b.dataset.confirm)return refresh({action:'remove',code:p.code})
           b.dataset.confirm='1';b.textContent='确认移除';return
         }
         const list=b.closest('article').querySelector('.projectItems')
         if(!list.hidden){list.hidden=true;b.textContent='查看引用';return}
         try{
           const files=await call('projectFiles',{code:p.code})
           if(!list.isConnected)return
           b.textContent='收起';list.hidden=false
           list.innerHTML=files.map(x=>`<div title="${esc(x.path)}"><b>${x.items} ×</b> ${esc(attr(x.path))}</div>`).join('')
           if(!files.length){list.textContent='没有匹配的原路径';return}
           const add=document.createElement('button')
           add.textContent='加入当前素材篮 · '+files.length
           add.onclick=()=>{const n=addToBasket(files.map(x=>x.path));add.textContent='新增 '+n+' 条'}
           list.append(add)
         }catch(e){status.textContent=fail(e)}
       }
     }catch(e){if(active())status.textContent=fail(e)}
   }
   refreshProjects=()=>refresh()
   button('flImport',()=>dependencyView.importFL())
   button('projectBack',openBasket)
   button('projectScript',async()=>{status.textContent=await call('reaperAction')})
   button('projectReload',()=>refresh())
   button('projectClear',e=>{
     const b=e.currentTarget
     if(!b.dataset.confirm){b.dataset.confirm='1';b.textContent='确认清空并停用';return}
     delete b.dataset.confirm;b.textContent='清空并停用';refresh({action:'clear'})
   })
   return refresh()
 }
 function layers(files,group,saveLayers){
   if(!files.length||files.length>8)return
   const base=path=>({path,db:0,pan:0,ms:0,speed:1,pitch:0,mute:false})
   let data=files.map(path=>({...base(path),...group.layers.find(x=>x.path===path)})),undo,preview=0
   pop('分层试听',`<section id="layerView">
    <div class="designTools"><button id="layerBack">${icon('arrow-left')}素材篮</button><strong>${esc(group.name)}</strong></div>
    <div class="layerToolbar"><button id="layerRandom">${icon('dices')}随机变体</button><button id="layerUndo" disabled>撤销</button><button id="layerReset">复位</button></div>
    <div id="layerRows"></div>
    <p id="layerStatus" role="status">自动保存参数 · 最长试听 60 秒 · 导出新 WAV，原件保留</p>
    <div class="layerToolbar"><button id="layerListen">${icon('play')}试听</button><button id="layerMix">导出混音</button><button id="layerStems">分层导出</button></div>
    <div id="layerReady" hidden><button id="layerDrag" draggable="true">${icon('grip-vertical')}拖入 DAW</button><button id="layerReveal">定位文件</button></div>
   </section>`)
   modal.className='workflow layerDialog'
   const panel=$('#layerView'),rows=$('#layerRows'),status=$('#layerStatus'),listen=$('#layerListen')
   const live=()=>modal.open&&panel.isConnected
   const fields=[['db','增益 dB',-60,12,.5],['pan','声像 %',-100,100,1],['ms','延迟 ms',0,5000,1],['speed','倍速',.5,2,.01],['pitch','半音',-12,12,.1]]
   function finish(m){
     if(!preview||m&&(m.event==='ended'&&m.playId!==preview))return
     if(!m&&preview===playId)stop()
     preview=0
     listen.innerHTML=icon('play')+'试听'
     if(m?.error)status.textContent=fail(m.error)
   }
   closePreview=finish
   const bound=(v,min,max)=>Math.max(min,Math.min(max,v))
   function show(){
     rows.innerHTML=data.map((layer,i)=>`<article data-layer="${i}" class="${layer.mute?'muted':''}">
       <div><small>${String(i+1).padStart(2,'0')}</small><strong title="${esc(layer.path)}">${esc(attr(layer.path))}</strong>
       <button data-solo title="只听这一层，重按打开全部层">S</button><button data-mute aria-pressed="${layer.mute}" title="静音">${icon(layer.mute?'volume-x':'volume-2')}</button></div>
       <section>${fields.map(([k,label,min,max,step])=>`<label>${label}<input type="number" data-field="${k}" min="${min}" max="${max}" step="${step}" value="${layer[k]}"></label>`).join('')}</section>
     </article>`).join('')
     $('#layerUndo').disabled=!undo
   }
   function saveEdit(next,redraw=true,remember=true){
     finish()
     if(!saveLayers(next)){status.textContent='保存失败，请检查本机存储空间';show();return}
     if(remember)undo=data
     data=next
     $('#layerReady').hidden=true
     $('#layerUndo').disabled=!undo
     status.textContent='分层参数已保存 · 点击试听应用新参数'
     if(redraw)show()
   }
   rows.onchange=e=>{
     const input=e.target,k=input.dataset.field
     if(!k)return
     const i=+input.closest('article').dataset.layer
     const v=bound(Number.isFinite(input.valueAsNumber)?input.valueAsNumber:data[i][k],+input.min,+input.max)
     input.value=v
     saveEdit(data.map((r,j)=>j===i?{...r,[k]:v}:r),false)
   }
   rows.onclick=e=>{
     const b=e.target.closest('button')
     if(!b)return
     const i=+b.closest('article').dataset.layer
     if(b.hasAttribute('data-mute'))saveEdit(data.map((r,j)=>j===i?{...r,mute:!r.mute}:r))
     else{
       const solo=data.every((r,j)=>r.mute===(i!==j))
       saveEdit(data.map((r,j)=>({...r,mute:!solo&&i!==j})))
     }
   }
   button('layerBack',()=>{finish();openBasket()})
   button('layerUndo',()=>{const prev=undo;undo=null;if(prev)saveEdit(prev,true,false)})
   button('layerReset',()=>saveEdit(files.map(base)))
   button('layerRandom',()=>{
     const delta=n=>(Math.random()*2-1)*n
     saveEdit(data.map(r=>r.mute?r:{...r,db:bound(Math.round((r.db+delta(2))*2)/2,-60,12),
       pan:bound(Math.round(r.pan+delta(12)),-100,100),ms:bound(Math.round(r.ms+delta(20)),0,5000),
       pitch:bound(Math.round((r.pitch+delta(1))*10)/10,-12,12)}))
   })
   async function render(mode){
     if(preview){finish();if(mode==='preview')return}
     stop()
     const controls=[...panel.querySelectorAll('input,button')].filter(b=>!b.disabled)
     controls.forEach(b=>b.disabled=true)
     status.textContent='正在本机合成…'
     $('#layerReady').hidden=true
     try{
       const result=await call('layerMix',{mode,layers:data})
       if(!live())return
       status.textContent=(result.truncated?'试听前 60 秒':result.seconds.toFixed(2)+' 秒')+' · 48 kHz / 32 float'+(result.reduction?' · 峰值保护 −'+result.reduction+' dB':'')
       if(mode==='preview'){
         preview=++playId
         listen.innerHTML=icon('square')+'停止'
         await call('play',{path:result.paths[0],gain,loop:false,start:0,end:1,a:0,playId:preview,device:opt.device,latency:opt.latency,speed:1,pitch:0})
       }else{
         status.textContent='已导出 '+result.paths.length+' 个文件 · '+status.textContent
         $('#layerReady').hidden=false
         $('#layerDrag').ondragstart=e=>{e.preventDefault();api.drag(result.paths)}
         button('layerReveal',()=>call('reveal',{path:result.paths[0]}))
       }
     }catch(e){finish();status.textContent=fail(e)}
     finally{controls.forEach(b=>b.disabled=false)}
   }
   button('layerListen',()=>render('preview'))
   button('layerMix',()=>render('mix'))
   button('layerStems',()=>render('stems'))
   show()
 }
 return {projects,layers}
})()
