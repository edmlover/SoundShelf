'use strict'

// This shortlist stores original paths only. Playback and dragging use the
// existing local player and native DAW drag path, independent of WAV export.
const basketPanel=(()=>{
 const key=path=>path.replaceAll('/','\\').toLowerCase()
 function unique(paths){
   const found=new Set()
   return paths.filter(path=>{
     if(typeof path!=='string'||!path.trim()||found.has(key(path)))return false
     found.add(key(path));return true
   })
 }
 let saved
 try{saved=get('basket',[])}catch{saved=[]}
 let files=Array.isArray(saved)?unique(saved):[]
 function normalize(state,active){
   const groups=Array.isArray(state)?state.filter(x=>x&&typeof x.name==='string'&&Array.isArray(x.files)).map(x=>({
     name:x.name.slice(0,48),files:unique(x.files),layers:Array.isArray(x.layers)?x.layers:[]
   })):[]
   if(!groups.length)groups.push({name:'默认素材篮',layers:[]})
   groups[0].files=active
   return groups
 }
 let groups=normalize(get('shelves',[]),files)
 function persist(next){
   try{
     save('shelves',next)
     save('basket',next[0].files)
   }catch{
     try{save('shelves',groups)}catch{}
     message('本机存储空间不足，未能保存素材篮')
     return false
   }
   groups=next;files=groups[0].files;badge()
   return true
 }
 function switchTo(next){
   if(persist(next)){++request;checked.clear();open()}
 }
 function editGroup(action){
   const create=action==='new',remove=action==='remove'
   pop(create?'新建工程素材篮':remove?'移除工程素材篮':'重命名素材篮',
    (remove?`<p>移除「${esc(groups[0].name)}」及其分层设置？原始文件、导出和其他素材篮保留。</p>`:
      `<input id="shelfName" maxlength="48" placeholder="工程或声音名称" value="${create?'':esc(groups[0].name)}">`)+
    '<p id="shelfWarn"></p><div class="actions"><button id="shelfBack">取消</button><button class="primary" id="shelfApply">'+(remove?'确认移除':'保存')+'</button></div>')
   button('shelfBack',open)
   button('shelfApply',()=>{
     if(remove)return switchTo(groups.slice(1))
     const name=$('#shelfName').value.trim()
     if(!name||groups.slice(create?0:1).some(g=>g.name===name))return $('#shelfWarn').textContent='请填写不重复的名称'
     switchTo(create?[{name,files:[],layers:[]},...groups]:[{...groups[0],name},...groups.slice(1)])
   })
   if(!remove){
     $('#shelfName').focus()
     $('#shelfName').onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing)$('#shelfApply').click()}
   }
 }
 let checked=new Set(),marked=new Set(),anchor=null,request=0,loading=false
 const visible=()=>modal.open&&!!$('#basketRows')
 const targets=()=>files.filter(path=>checked.has(path)&&(!marked.size||marked.has(path)))
 function badge(){
   $('#basket span').textContent=files.length>99?'99+':String(files.length)
   $('#basket').setAttribute('aria-label','素材篮，共 '+num(files.length)+' 条')
   $('#basket').classList.toggle('on',files.length>0)
 }
 function message(msg){
   if(visible())$('#basketMessage').textContent=msg
   else notify(msg)
 }
 function commit(next){
   return persist([{...groups[0],files:next,layers:groups[0].layers.filter(x=>next.includes(x.path))},...groups.slice(1)])
 }
 function add(items){
   const next=unique(files.concat(Array.from(items)))
   const n=next.length-files.length
   if(!n){message(next.length?'所选声音已在素材篮':'请先选中声音');return 0}
   if(!commit(next))return 0
   call('learnBasket',{paths:next.slice(-n)}).catch(()=>{})
   if(visible())refresh()
   else notify('已加入 '+num(n)+' 条 · 素材篮共 '+num(files.length)+' 条')
   return n
 }
 function updateSelection(){
   const batch=targets()
   $('#layersOpen').disabled=!batch.length||batch.length>8
   $('#layersOpen').title=batch.length>8?'请选择 1–8 层':'编辑并试听选中层'
   $('#basketDrag').disabled=!batch.length
   $('#basketDrag').draggable=!!batch.length
   $('#basketDrag span').textContent=(marked.size?'拖出所选':'全部拖出')+' · '+num(batch.length)
   $('#basketAll').textContent=marked.size?'取消选择':'全选'
   $('#basketAll').disabled=!checked.size
   for(const row of $$('#basketRows [data-basket-row]')){
     const chosen=marked.has(files[+row.dataset.basketRow])
     row.classList.toggle('marked',chosen)
     row.querySelector('input').checked=chosen
   }
 }
 function playbackState(){
   if(!visible())return
   for(const b of $$('#basketRows [data-basket-play]')){
     const active=playing&&current?.path===files[+b.dataset.basketPlay]
     if(b.getAttribute('aria-pressed')===String(active))continue
     b.setAttribute('aria-pressed',String(active))
     b.title=active?'停止试听':'试听原件'
     b.innerHTML=icon(active?'square':'play')
   }
 }
 function showRows(error=''){
   const list=$('#basketRows'),scroll=list.scrollTop
   const count=files.length
   $('#basketClear').disabled=!count
   $('#basketRefresh').disabled=loading||!count
   $('#basketCount').textContent=num(count)+' 条'
   $('#shelfSelect').options[0].textContent=groups[0].name+' · '+count
   $('#basketMessage').textContent=error||(loading?'正在检查原件…':
     count>checked.size?num(count-checked.size)+' 条不可用，重新连接目录后点刷新':
     count?'拖动原件到 DAW，按 Ctrl 或 Shift 多选':'在声音上右键选择「加入素材篮」')
   list.innerHTML=files.map((path,i)=>{
     const ok=checked.has(path)
     const folder=path.slice(0,path.length-attr(path).length).replace(/[\\/]+$/,'')
     return `<div class="basketRow" data-basket-row="${i}" title="${esc(path)}" draggable="${ok}">
       <input type="checkbox" aria-label="选择 ${esc(attr(path))}" ${ok?'':'disabled'}>
       <button data-basket-play="${i}" aria-label="试听 ${esc(attr(path))}" ${ok?'':'disabled'}></button>
       <div class="basketName"><b>${esc(attr(path))}</b><small>${ok?esc(folder):loading?'检查中…':'原件不可用 · '+esc(folder)}</small></div>
       <button data-basket-remove="${i}" title="从素材篮移除" aria-label="移除 ${esc(attr(path))}">${icon('x')}</button>
     </div>`
   }).join('')||`<div class="basketEmpty">${icon('package-open')}还没有收集声音</div>`
   list.scrollTop=scroll
   updateSelection()
   playbackState()
 }
 async function refresh(){
   badge()
   if(!visible())return
   const id=++request
   loading=!!files.length
   checked=new Set()
   confirmClear(false)
   showRows()
   if(!loading)return
   const valid=new Set()
   let error=''
   try{
     for(let i=0;i<files.length;i+=100){
       const rows=await call('basketCheck',{paths:files.slice(i,i+100)})
       if(id!==request||!visible())return
       for(const path of rows)valid.add(path)
     }
   }catch{
     error='检查原件失败，请刷新重试'
     valid.clear()
   }
   if(id!==request||!visible())return
   checked=valid
   marked=new Set([...marked].filter(path=>checked.has(path)))
   loading=false
   showRows(error)
 }
 function confirmClear(confirming){
   $('#basketConfirmBar').hidden=!confirming
   $('#basketFooter').hidden=confirming
   if(confirming)$('#basketCancel').focus()
 }
 function selectRow(e){
   const row=e.target.closest('[data-basket-row]')
   if(!row)return
   const i=+row.dataset.basketRow,path=files[i]
   if(e.target.closest('[data-basket-remove]')){
     if(!commit(files.filter(x=>x!==path)))return
     marked.delete(path);checked.delete(path);anchor=null
     confirmClear(false)
     if(loading)refresh()
     else showRows()
     return
   }
   if(!checked.has(path))return
   if(e.target.closest('[data-basket-play]')){
     if(playing&&current?.path===path)stop()
     else choose(-1,true,{path,name:attr(path)})
     playbackState()
     return
   }
   if(e.shiftKey&&anchor!==null){
     if(!e.ctrlKey)marked.clear()
     for(const p of files.slice(Math.min(i,anchor),Math.max(i,anchor)+1))if(checked.has(p))marked.add(p)
   }else{
     const wasSelected=marked.has(path)
     const toggle=e.ctrlKey||e.target.matches('input')
     if(!toggle)marked.clear()
     if(wasSelected&&toggle)marked.delete(path)
     else marked.add(path)
     anchor=i
   }
   updateSelection()
 }
 function drag(e){
   e.preventDefault()
   const row=e.target.closest('[data-basket-row]')
   const path=row&&files[+row.dataset.basketRow]
   if(row&&!checked.has(path))return
   const batch=row&&!marked.has(path)?[path]:targets()
   if(!batch.length)return
   if(pro&&!prefs.pin){
     dismiss()
     call('busy',{value:false})
   }
   api.drag(batch)
 }
 function open(){
   marked.clear();anchor=null
   pop('工程素材篮',`<div class="shelfPicker">
     <select id="shelfSelect" aria-label="工程素材篮">${groups.map((g,i)=>`<option value="${i}">${esc(g.name)} · ${g.files.length}</option>`).join('')}</select>
     <button id="shelfNew" title="新建素材篮">${icon('plus')}</button>
     <button id="shelfRename" title="重命名">${icon('pencil')}</button>
     <button id="shelfRemove" title="移除当前素材篮" ${groups.length===1?'disabled':''}>${icon('trash-2')}</button>
   </div>
   <div class="basketTools">
     <strong id="basketCount"></strong>
     <button id="basketRefresh" title="刷新原件状态" aria-label="刷新原件状态">${icon('refresh-cw')}</button>
     <button id="basketAdd">${icon('plus')}加入所选</button>
   </div>
   <p id="basketMessage" role="status"></p>
   <div id="basketRows"></div>
   <div class="designTools"><button id="layersOpen">${icon('layers')}分层试听</button><button id="projectOpen">${icon('audio-lines')}工程引用</button></div>
   <div id="basketFooter">
     <button id="basketAll">全选</button><button id="basketClear">清空</button>
     <button id="basketDrag" title="按住拖出原始文件到 DAW">${icon('grip-vertical')}<span></span></button>
   </div>
   <div id="basketConfirmBar" hidden>
     <p>清空素材篮？原始文件会保留。</p>
     <button id="basketCancel">取消</button><button id="basketConfirm">确认清空</button>
   </div>`)
   modal.className='workflow basketDialog'
   $('#shelfSelect').onchange=e=>{
     const i=+e.target.value
     switchTo([groups[i],...groups.filter((_,j)=>j!==i)])
   }
   for(const [id,action] of [['shelfNew','new'],['shelfRename','edit'],['shelfRemove','remove']])button(id,()=>editGroup(action))
   button('projectOpen',()=>design.projects())
   button('layersOpen',()=>design.layers(targets(),groups[0],changes=>{
     const layers=[...groups[0].layers.filter(x=>!changes.some(y=>y.path===x.path)),...changes]
     return persist([{...groups[0],layers},...groups.slice(1)])
   }))
   $('#basketAdd').disabled=!selected.size
   button('basketAdd',()=>add(selected))
   button('basketRefresh',refresh)
   button('basketClear',()=>confirmClear(true))
   button('basketCancel',()=>confirmClear(false))
   button('basketConfirm',()=>{
     if(!commit([]))return
     marked.clear();anchor=null;refresh()
   })
   button('basketAll',()=>{
     marked=marked.size?new Set():new Set(checked)
     anchor=null
     updateSelection()
   })
   $('#basketRows').onclick=selectRow
   $('#basketRows').ondragstart=$('#basketDrag').ondragstart=drag
   button('basketDrag',()=>message('按住橙色按钮，将原件拖到 DAW'))
   return refresh()
 }
 new MutationObserver(playbackState).observe($('#play'),{childList:true})
 button('basket',open)
 badge()
 function loadPaths(items,shelves){
   ++request
   files=unique(items)
   groups=normalize(shelves,files)
   save('shelves',groups)
   marked.clear();checked.clear()
   badge()
 }
 return {add,open,refresh,loadPaths,snapshot:()=>groups}
})()
function addToBasket(items){return basketPanel.add(items)}
function openBasket(){return basketPanel.open()}
function refreshBasket(){return basketPanel.refresh()}
