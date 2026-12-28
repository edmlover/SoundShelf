'use strict'
let libraryBusy=false
const diskIcon=()=>icon('hard-drive')
const offlineFile=r=>roots.some(x=>x.online===false&&(r.root===x.path||
 r.path?.toLowerCase().startsWith(x.path.toLowerCase().replace(/[\\]+$/,'')+'\\')))
const diskState=()=>({recent,open:[...open],basket:get('basket',[]),shelves:basketPanel.snapshot()})
const diskSize=n=>n<1048576?Math.ceil(n/1024)+' KB':(n/1048576).toFixed(1)+' MB'

function updateDiskBadge(){
 const offline=roots.filter(r=>r.online===false).length
 $('#libraryManager span').textContent=offline?offline+' 个库离线 · 管理':'素材库管理'
 $('#libraryManager').classList.toggle('on',!!offline)
}
async function useTransfer(){
 const todo=await call('transfer')
 if(!todo)return
 const state=todo.state
 for(const key of ['basket','open','recent'])save(key,state[key])
 basketPanel.loadPaths(state.basket,state.shelves)
 open=new Set(state.open)
 recent=state.recent
 await call('transfer',{ack:todo.token})
}
async function reloadCatalog(){
 stop();++stamp;++clipVersion;++requestNo
 clearTimeout(debounce)
 current=null;selected.clear();treeMap.clear();bars=[];position=0;region=null;clip=null
 syncFeedback();syncMusicTrack(null)
 waveView.reset()
 views.library={};views.production={};coverIndex=0
 $('#trackname').textContent='选择声音';$('#details').textContent='';$('#rating').innerHTML=''
 $('#locateCurrent').hidden=true
 $('#duration').textContent='00:00.00'
 latest=null
 await useTransfer()
 await refresh()
 reset();draw()
 await restoreJobs()
}
function libraryPage(title,html){
 pop(title,html)
 modal.className='workflow diskDialog'
}
function diskBack(){return '<button id="diskBack">'+icon('arrow-left')+'素材库管理</button>'}
function returnDisk(){button('diskBack',()=>folders())}
function diskError(e){
 libraryPage('操作未完成',`<p class="warn">${esc(String(e.message||e).replace(/^.*Error:\s*/,''))}</p>
 <div class="actions">${diskBack()}</div>`)
 returnDisk()
}
async function folders(message=''){
 if(libraryBusy)return
 libraryPage('素材库管理','<p id="diskRead">正在检测已连接目录…</p>')
 const loading=$('#diskRead')
 try{
  const data=await call('libraries')
  if(!modal.open||$('#diskRead')!==loading)return
  const changed=roots.some(x=>!data.roots.some(y=>x.path===y.path&&x.online===y.online))
  roots=data.roots
  updateDiskBadge()
  if(changed){
   treeMap.clear()
   if(current&&offlineFile(current)){stop();clip=null}
   else if(current&&!clip)prepare()
   render(true)
  }
  const count=roots.filter(r=>r.online).length
  libraryPage('素材库管理',`<div class="actions diskTools">
    <button id="diskAdd">${icon('folder-plus')}添加目录</button>
    <button id="diskDetect">${icon('refresh-cw')}重新检测</button>
    <button id="diskScan">刷新在线索引</button>
    <button id="diskBackups">${icon('archive')}备份与恢复</button>
  </div>
  ${typeof message==='string'&&message?'<p class="diskSuccess">'+esc(message)+'</p>':''}
  <div class="diskCaption"><strong>素材目录</strong><small>${count} 在线 · ${roots.length-count} 离线</small></div>
  <div id="diskRoots">${roots.map((r,i)=>`<article class="diskCard">
   <div class="diskTitle">${diskIcon()}<b>${esc(attr(r.path)||r.path)}</b><small class="diskState ${r.online?'':'absent'}">${r.online?'在线':'离线'}</small></div>
   <div class="diskPath">${esc(r.path)}</div>
   <p>${esc(r.kind)}　${num(r.total)} 条索引　·　已分析 ${num(r.analyzed)}　·　手动标记 ${num(r.edited)}${r.missing?'　·　缺失 '+num(r.missing):''}</p>
   <div class="actions">
    <button data-move="${i}" class="diskMove">${icon('folder-symlink')}更改位置</button>
    <button data-scan="${i}" ${r.online?'':'disabled'}>增量刷新</button>
    <button data-fingerprint="${i}" ${r.online&&r.valuable>r.keyed?'':'disabled'} title="已保存 ${num(r.keyed)} / ${num(r.valuable)} 条">迁移指纹 ${num(r.keyed)} / ${num(r.valuable)}</button>
    <button data-duplicates="${i}" ${r.online?'':'disabled'}>检查重复</button>
    <button data-unlink="${i}" title="从索引移除">${icon('unlink')}</button>
   </div></article>`).join('')||'<p>添加一个素材根目录即可开始。</p>'}</div>
  <p>搬盘前可生成迁移指纹。移动后点原目录的「更改位置」。路径未变时，接回硬盘后点「重新检测」。</p>
  <div class="actions diskFoot"><button id="diskStore">${icon('folder')}打开数据目录</button>
  <button id="diskJobs">分析中心</button><button id="diskEdge">${prefs.edge?'关闭':'开启'}边缘唤回</button></div>`)
  button('diskAdd',add)
  button('diskStore',()=>call('clips'))
  button('diskDetect',()=>folders('连接状态已更新，未扫描文件'))
  button('diskScan',()=>run({type:'scan'}))
  $('#diskScan').disabled=!count
  button('diskBackups',()=>backupPage(data.backups))
  button('diskJobs',()=>jobs())
  button('diskEdge',async()=>{
    if(!prefs.shortcut&&prefs.edge)return folders('全局快捷键被占用，请保留边缘唤回')
    syncLayout(await call('edge'));folders()
  })
  $$('[data-move]').forEach(b=>b.onclick=()=>chooseLocation(roots[b.dataset.move]))
  $$('[data-scan]').forEach(b=>b.onclick=()=>run({type:'scan',root:roots[b.dataset.scan].path}))
  $$('[data-duplicates]').forEach(b=>b.onclick=()=>reportDuplicates(roots[b.dataset.duplicates]))
  $$('[data-fingerprint]').forEach(b=>b.onclick=()=>saveFingerprints(roots[b.dataset.fingerprint]))
  $$('[data-unlink]').forEach(b=>b.onclick=()=>confirmRemove(roots[b.dataset.unlink]))
 }catch(e){diskError(e)}
}
button('libraryManager',()=>folders())
modal.addEventListener('cancel',e=>{if(libraryBusy)e.preventDefault()})
api.events(m=>{
 if(m.event!=='libraryProgress'||!$('#diskProgress'))return
 $('#diskProgress').textContent=m.total?'已核对 '+num(m.done)+' / '+num(m.total):'正在备份并更新索引…'
 const bar=$('#diskBar')
 if(m.total){bar.max=m.total;bar.value=m.done}
 else bar.removeAttribute('value')
})
async function maintenance(method,p,title,done){
 if(libraryBusy)return
 const cancellable=['movePreview','moveApply','duplicateReport','fingerprint'].includes(method)
 libraryBusy=true
 $('#dismiss').disabled=true
 libraryPage(title,`<progress id="diskBar"></progress><p id="diskProgress">正在准备…</p>
  ${cancellable?'<div class="actions"><button id="diskCancel">取消</button></div>':''}`)
 if(cancellable)button('diskCancel',()=>{$('#diskCancel').disabled=true;call('stopMaintenance')})
 let result
 try{
   if(['moveApply','restoreCatalog'].includes(method))stop()
   result=await call(method,p)
   if(['moveApply','restoreCatalog'].includes(method))await reloadCatalog()
 }catch(e){diskError(e);return}
 finally{libraryBusy=false;$('#dismiss').disabled=false}
 done(result)
}
async function chooseLocation(r){
 const dest=await call('pick')
 if(!dest)return
 const params={old:r.path,new:dest}
 const preview=()=>maintenance('movePreview',params,'核对已收录文件',plan=>{
   params.new=plan.new
   const risk=plan.missing+plan.changed>0||!plan.total
   libraryPage('更改素材库位置',`<div class="diskRoute">
    <small>原位置</small><strong>${esc(plan.old)}</strong>
    <small>新位置</small><strong>${esc(plan.new)}</strong>
   </div>
   <div class="diskStats">${[['可沿用',plan.same],['有变化',plan.changed],['未找到',plan.missing]].map(([label,n])=>`<div><b>${num(n)}</b><small>${label}</small></div>`).join('')}</div>
   <p>按相对路径、文件大小和修改时间核对。可直接使用 ${num(plan.kept)} 条已有分析，${num(plan.recheck)} 条旧分析将失效。保留评分、标签和手工修正。未找到的文件保留记录，暂时隐藏。</p>
   ${plan.timeOnly?`<p class="warn">${num(plan.timeOnly)} 条大小相同但时间不同。${params.verify?'未能确认内容相同。':r.keyed?'可使用已保存的迁移指纹核对。':r.online?'可读取两边文件进行内容核对。':'没有迁移指纹且原位置离线，暂时无法核对内容。'}</p>`:''}
   ${params.verify?`<p>已通过内容核对保留 ${num(plan.verified)} 条。</p>`:''}
   ${plan.examples.length?`<details><summary>查看差异样例</summary>${plan.examples.map(x=>`<p>${x.status==='missing'?'未找到':'有变化'} · ${esc(x.path)}</p>`).join('')}</details>`:''}
   ${!plan.canApply?'<p class="warn">没有找到相对路径和大小均匹配的文件。请选择与原目录同一层级的文件夹。</p>':
     risk?'<label class="diskConsent"><input type="checkbox" id="diskAgree">我已核对目标目录和差异，确认更改位置</label>':''}
   <p>确认后先备份整个索引，只更新本机记录。不会移动音频、启动分析或修改 DAW 工程。</p>
   <div class="actions">${diskBack()}<button id="diskPick">重新选择</button>
   ${plan.timeOnly&&(r.online||r.keyed)&&!params.verify?'<button id="diskVerify">核对时间变化文件的内容</button>':''}
   <button class="primary" id="diskApply" ${!plan.canApply||risk?'disabled':''}>备份并更改位置</button></div>`)
   returnDisk()
   button('diskPick',()=>chooseLocation(r))
   if($('#diskVerify'))button('diskVerify',()=>{params.verify=true;preview()})
   if($('#diskAgree'))$('#diskAgree').onchange=e=>$('#diskApply').disabled=!e.target.checked
   button('diskApply',()=>maintenance('moveApply',{...params,token:plan.token,state:diskState()},'再次核对并备份',result=>{
    folders('已更改位置，沿用 '+num(result.kept)+' 条分析。自动备份已保存到 Backups。')
   }))
 })
 preview()
}
function backupPage(files){
 libraryPage('备份与恢复',`<div class="actions">${diskBack()}<button id="diskBackup" class="primary">立即备份</button></div>
 <p>包含全部素材库的路径、索引、向量、评分、分析记录、素材篮、最近试听和展开的目录。不含音频、导出的片段、模型权重或设备设置。备份保存在本机数据目录的 Backups 文件夹。</p>
 <div class="diskSnapshots">${files.map((f,i)=>`<div class="diskItem"><div><b>${esc(new Date(f.at*1000).toLocaleString())} · ${diskSize(f.size)}</b><small>${esc(f.name)}</small></div>
 <button data-restore="${i}">恢复…</button></div>`).join('')||'<p>还没有备份。</p>'}</div>`)
 returnDisk()
 button('diskBackup',()=>maintenance('backupCatalog',{state:diskState()},'备份本机索引',name=>folders('已备份 · '+name)))
 $$('[data-restore]').forEach(b=>b.onclick=()=>{
   const name=files[b.dataset.restore].name
   libraryPage('恢复整个索引',`<p>${esc(name)}</p><p class="warn">所有目录、评分、标签、分析记录、素材篮和最近试听都将回到这个时间点。当前索引会先单独备份。音频文件的位置不会改变。</p>
    <div class="actions"><button id="restoreCancel">取消</button><button id="restoreApply" class="primary">备份当前并恢复</button></div>`)
   button('restoreCancel',()=>backupPage(files))
   button('restoreApply',()=>maintenance('restoreCatalog',{name,state:diskState()},'备份当前索引并恢复',()=>folders('已恢复整个索引。若文件位置已改变，请重新定位。')))
 })
}
function saveFingerprints(r){
 libraryPage('生成迁移指纹',`<p>${esc(r.path)}</p><p>将读取 ${num(r.valuable-r.keyed)} 个已分析、已评分或有手工标记的文件，保存 SHA-256 指纹。即使复制后修改时间变了、原盘已离线，也能在新位置核对同路径、同大小的文件。</p>
 <p>此操作需要完整读取这些文件，可能耗时较长。可以中途停止并保留已完成的指纹。保留修改时间的普通搬盘可跳过此步。</p>
 <div class="actions">${diskBack()}<button class="primary" id="diskFingerprint">开始生成</button></div>`)
 returnDisk()
 button('diskFingerprint',()=>maintenance('fingerprint',{old:r.path},'生成迁移指纹',x=>folders('已生成 '+num(x.done)+' 条指纹，跳过 '+num(x.skipped)+' 条已变化或不可用的文件。')))
}
function reportDuplicates(r){
 libraryPage('检查重复文件',`<p>${esc(r.path)}</p><p>仅对该目录中大小相同的非空索引文件读取完整内容并比较 SHA-256。大库可能耗时较长，可以随时停止。只生成报告，不删除、合并文件。</p>
 <div class="actions">${diskBack()}<button class="primary" id="checkDuplicates">开始检查</button></div>`)
 returnDisk()
 button('checkDuplicates',()=>maintenance('duplicateReport',{old:r.path},'检查重复文件',report=>{
  libraryPage('重复文件报告',`<div class="actions">${diskBack()}</div><p>候选 ${num(report.candidates)} 条，跳过 ${num(report.skipped)} 条不可读或已变化的文件。发现 ${num(report.count)} 组相同内容。最多列出 100 组，每组 16 条。</p>
  <div class="diskSnapshots">${report.groups.map(g=>`<details><summary>${num(g.count)} 份 · ${diskSize(g.size)} · ${esc(attr(g.paths[0]))}</summary>${g.paths.map(path=>`<p>${esc(path)}</p>`).join('')}</details>`).join('')}</div>`)
  returnDisk()
 }))
}
function confirmRemove(r){
 libraryPage('从本机索引移除',`<p>${esc(r.path)}</p><p class="warn">将移除这个目录的本地索引、评分、手工修正和向量。不会删除原件。如果只是更换硬盘或路径，请使用「更改位置」。</p>
 <div class="actions">${diskBack()}<button id="moveInstead">更改位置</button><button id="remove" class="warn">确认移除索引</button></div>`)
 returnDisk()
 button('moveInstead',()=>chooseLocation(r))
 button('remove',async()=>{try{await call('remove',{path:r.path});await reloadCatalog();folders()}catch(e){diskError(e)}})
}
