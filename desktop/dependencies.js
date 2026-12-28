'use strict'
const dependencyView=(()=>{
 const error=e=>String(e.message||e).replace(/^.*Error:\s*/,'')
 const labels={confirmed:'副本已确认',path:'原路径',changed:'原件已变化',unknown:'未匹配',unsupported:'格式不支持'}
 api.events(m=>{
   if(m.event==='libraryProgress'&&libraryBusy&&$('#depMeter')){
     $('#depMeter').max=m.total||1
     $('#depMeter').value=m.done
     $('#depCount').textContent=num(m.done)+' / '+num(m.total)
   }
 })
 function setup(){
   pop('工程依赖',`<div id="depView"><div class="designTools"><button id="depBack">${icon('arrow-left')}工程</button><strong id="depName"></strong></div>
     <p id="depSummary"></p><div id="depList"></div><p id="depNotice" role="status"></p>
     <div id="depControls" class="designTools"></div><div id="depBusy" hidden><progress id="depMeter"></progress>
     <span id="depCount"></span><button id="depStop">取消</button></div></div>`)
   modal.className='workflow depDialog'
   button('depBack',()=>design.projects())
 }
 function control(id,label,fn){
   const b=document.createElement('button')
   b.id=id;b.textContent=label;b.onclick=fn;$('#depControls').append(b)
   return b
 }
 async function work(method,p,title){
   if(libraryBusy)return
   const list=$('#depList')
   const controls=[...list.querySelectorAll('select:not(:disabled)')]
   function lock(on){
     $('#depControls').hidden=on;$('#depBusy').hidden=!on
     $('#dismiss').disabled=$('#depBack').disabled=libraryBusy=on
     controls.forEach(c=>c.disabled=on)
   }
   lock(true)
   $('#depNotice').textContent=title
   $('#depCount').textContent=''
   $('#depMeter').removeAttribute('value')
   $('#depStop').disabled=false
   button('depStop',()=>{$('#depStop').disabled=true;call('stopMaintenance')})
   try{
     const result=await call(method,p)
     if(!result.cancelled)return result
     $('#depNotice').textContent='已取消选择'
   }catch(e){$('#depNotice').textContent=error(e)}
   finally{lock(false)}
 }
 function details(data){
   setup()
   $('#depName').textContent=data.name
   const unresolved=data.rows.filter(x=>!x.original||x.missing).length
   $('#depSummary').textContent=data.legacy?'旧快照只保留命中记录。请重新运行 Lua 动作，再核对副本。':
      (data.fl?'FL 目录':'REAPER')+' · '+num(data.rows.length)+' 个来源 · '+num(unresolved)+' 条待处理'
   $('#depList').innerHTML=data.rows.map(d=>`<article><div><b title="${esc(d.name)}">${esc(d.name)}</b>
     <small class="${d.original&&!d.missing?'depGood':''}">${d.missing?'原件离线':labels[d.via]} ${data.fl?'':'× '+d.items}</small></div>
     ${d.original?`<span title="${esc(d.original)}">${esc(d.original)}</span>`:''}</article>`).join('')||'<p>尚无文件引用</p>'
   $('#depNotice').textContent='归档仅复制在线、已匹配原件与 JSON 清单。缺失项会列出，不包含 DAW 工程或插件。'
   if(!data.fl)control('depResolve','选目录核对副本',()=>scan(data.code)).disabled=data.legacy||!data.rows.some(d=>!['path','unsupported'].includes(d.via))
   control('depArchive','导出素材归档…',async()=>{
     const result=await work('depArchive',{code:data.code},'正在复制原件并校验…')
     if(result)$('#depNotice').textContent=`已归档 ${result.count} 个文件 · 未匹配 ${result.missed} · 不可用 ${result.unavailable}　${result.path}`
   }).disabled=!data.rows.some(d=>d.original&&!d.missing)
 }
 async function open(code){
   setup()
   const view=$('#depView')
   try{
     const data=await call('depInspect',{code})
     if(view.isConnected&&modal.open)details(data)
   }catch(e){if(view.isConnected)$('#depNotice').textContent=error(e)}
 }
 async function scan(code){
   const plan=await work('depPreview',{code},'正在按文件大小筛选并核对内容…')
   if(!plan)return
   setup()
   $('#depName').textContent=plan.name
   const count=plan.rows.length,unique=plan.rows.filter(x=>x.candidates.length===1).length
   const amb=plan.rows.filter(x=>x.candidates.length>1).length
   $('#depSummary').textContent=`共 ${count} 条 · 唯一匹配 ${unique} · 多个原件 ${amb} · 无匹配 ${count-amb-unique}`
   const list=$('#depList')
   list.innerHTML=plan.rows.map((d,i)=>`<article><div><b title="${esc(d.name)}">${esc(d.name)}</b>
      <small class="${d.candidates.length===1?'depGood':''}">${d.candidates.length===1?'内容一致':d.candidates.length?d.candidates.length+' 个相同原件':'未匹配'}</small></div>
      ${d.candidates.length?`<select data-pick-dep="${i}" aria-label="选择原件"><option value="">暂不关联</option>${d.candidates.map(c=>`<option value="${c.id}" ${c.id===d.previous?'selected':''}>${esc(c.path)}</option>`).join('')}</select><span></span>`:''}</article>`).join('')
   $('#depNotice').textContent=[plan.replace?'保存将替换该 FL 目录的历史记录。':'',
     plan.fl?'FL 只统计目录依赖，不推断播放次数。':'仅更新本次核对的来源。未选中会取消该来源的旧关联。',
     plan.skipped?'未能核对 '+plan.skipped+' 个库内候选。':'',plan.omitted?'另有 '+plan.omitted+' 个来源未在所选目录中。':'',
     '确认后才写入。启用工程学习时参与推荐。'].join('')
   const picks=[...list.querySelectorAll('select')]
   const choices=()=>Object.fromEntries(picks.filter(b=>b.value).map(b=>[plan.rows[b.dataset.pickDep].source,+b.value]))
   function update(){
     for(const b of picks)b.nextElementSibling.textContent=b.value?b.selectedOptions[0].textContent:''
     $('#depSave').textContent='保存关联 · '+Object.keys(choices()).length
   }
   control('depUnique','选中唯一匹配',()=>{
     for(const b of picks)if(b.options.length===2)b.selectedIndex=1
     update()
   }).disabled=!unique
   control('depSave','保存关联',async()=>{
     const result=await work('depApply',{token:plan.token,choices:choices()},'正在复核已选文件…')
     if(result)details(result)
   })
   list.onchange=update;update()
 }
 function importFL(){
   setup()
   $('#depName').textContent='FL Studio · 文件依赖'
   $('#depSummary').textContent='将 File → Export → Project data files 导出到独立空目录，再选择该目录。'
   $('#depNotice').textContent='逐个核对目录下的音频。相同目录视为同一个工程。'
   control('depBrowse','选择导出目录…',()=>scan(null))
   return scan(null)
 }
 return {open,importFL}
})()
