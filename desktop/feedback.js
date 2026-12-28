'use strict'

// Share feedback between the browser and the recommendation dialog without
// replacing the browser's selection, playback or current page.
const technicalLabels={clean:'未见异常',review:'建议复听',risk:'有风险',unknown:'待检查'}
function qualityMark(row){
 const flag=row.techGrade?['risk','review'].includes(row.techGrade):row.warning||row.state===-1
 const good=row.techGrade==='clean'||!row.techGrade&&row.state===1
 const glyph=icon(flag?'triangle-alert':good?'circle-check':'audio-lines',flag?'flag':good?'checked':'')
 const label=Number.isFinite(row.techScore)?'完整检查 '+row.techScore+' 分 · '+technicalLabels[row.techGrade]:'技术检查'
 return `<span class="technicalIcon" title="${esc(label)}">${glyph}</span>`+
    (row.vote?icon(row.vote>0?'heart':'thumbs-down',row.vote>0?'likedMark':'mutedMark'):'')
}
function syncFeedback(){
 const available=current?.id&&!offlineFile(current)
 for(const [id,v,label] of [['voteUp',1,'喜欢'],['voteDown',-1,'少推荐']]){
   const b=$('#'+id),on=current?.vote===v
   b.disabled=!available
   b.setAttribute('aria-pressed',on)
   b.title=(on?'撤销':'')+label+' · 不改星级'
 }
 const check=$('#qualityNow')
 check.disabled=!available
 const full=Number.isFinite(current?.techScore)
 check.dataset.grade=current?.techGrade||'unknown'
 check.querySelector('span').textContent=full?'技术 '+current.techScore:'技术检查'
 check.title=(full?'完整检查 '+current.techScore+' 分':'技术检查')+' · '+(technicalLabels[check.dataset.grade]||'待检查')
}
function reflectFeedback(path,values,redraw=true){
 if(current?.path===path){Object.assign(current,values);syncFeedback()}
 const i=paths.findIndex(r=>r.path===path)
 if(i<0)return
 Object.assign(paths[i],values)
 if(!redraw)return
 const el=list.querySelector(`.row[data-file="${i}"] .file`)
 if(el){
   el.querySelectorAll('.technicalIcon,.likedMark,.mutedMark').forEach(x=>x.remove())
   el.querySelector('b')?.insertAdjacentHTML('beforebegin',qualityMark(paths[i]))
 }
}
async function saveVote(path,vote){
 const value=await call('saveVote',{path,vote})
 reflectFeedback(path,{vote:value})
 return value
}
async function changeLearning(change){
 const info=await call('changeLearning',change)
 if(change.reset){
   for(const row of paths)row.vote=0
   if(current)current.vote=0
   list.querySelectorAll('.likedMark,.mutedMark').forEach(el=>el.remove())
   syncFeedback()
   if(['liked','disliked'].includes($('#status').value))render(true)
 }
 return info
}
async function reactToCurrent(value){
 if(!current?.id)return
 const path=current.path
 const vote=await saveVote(path,current.vote===value?0:value)
 notify((vote===1?'喜欢':vote===-1?'少推荐':'已撤销偏好')+' · '+attr(path))
}
button('voteUp',()=>reactToCurrent(1))
button('voteDown',()=>reactToCurrent(-1))
button('forYou',()=>openPersonal())
button('forYouMini',()=>openPersonal())
button('qualityNow',()=>{if(current)openPersonal(current)})
window.addEventListener('qualityChecked',({detail:{path,quality}})=>{
 reflectFeedback(path,{techScore:quality.score,techGrade:quality.grade})
})
syncFeedback()

// Full checks run only on an explicit selection. A cancelled batch retains the
// reports already committed and never cancels the CLAP queue.
let pendingChecks=null
api.events(m=>{
 if(m.event!=='personalProgress'||!pendingChecks||!$('#batchProgress'))return
 const progress=$('#batchProgress')
 progress.max=m.total||1;progress.value=m.done
 $('#batchCounter').textContent=`已检查 ${Math.floor(m.done)} / ${m.total}${pendingChecks.stopping?' · 正在停止':''}`
})
function cancelChecks(){
 if(!pendingChecks||pendingChecks.stopping)return
 pendingChecks.stopping=true
 call('cancelPersonal').catch(e=>notify(e.message))
}
modal.addEventListener('close',()=>{if(!modal.open)cancelChecks()})
async function batchQuality(targets){
 if(pendingChecks)return
 pop('批量技术检查',`<div id="batchQuality">
  <b id="batchCounter">准备检查 ${targets.length} 条</b><progress id="batchProgress"></progress>
  <p>只读原件，不改变星级。停止后保留已经完成的检查。</p>
  <div id="batchResults"></div><button id="batchStop">停止检查</button></div>`)
 const task=pendingChecks={stopping:false}
 const panel=$('#batchQuality')
 button('batchStop',()=>{cancelChecks();$('#batchStop').disabled=true})
 try{
   const result=await call('qualityBatch',{paths:targets})
   if(result.cancelled){
     if(panel.isConnected&&modal.open)$('#batchCounter').textContent='已停止，已完成的报告保留在本机'
     if(!browsing()&&!historyTab())render(true)
     return
   }
   const reports=new Map(result.rows.map(x=>[x.path,x]))
   for(const [i,r] of paths.entries()){
     const entry=reports.get(r.path)
     if(!entry||entry.error)continue
     Object.assign(r,{techGrade:entry.grade,techScore:entry.score})
     if(current?.path===r.path){current.techGrade=entry.grade;current.techScore=entry.score;syncFeedback()}
     const el=list.querySelector(`.row[data-file="${i}"] .technicalIcon`)
     if(el)el.firstElementChild.outerHTML=icon(entry.grade==='clean'?'circle-check':'triangle-alert',entry.grade==='clean'?'checked':'flag')
     if(el)el.title='完整检查 '+entry.score+' 分 · '+technicalLabels[entry.grade]
   }
   if(!modal.open||!panel.isConnected)return
   const failed=result.rows.filter(x=>x.error).length
   const warn=result.rows.filter(x=>!x.error&&x.grade!=='clean').length
   $('#batchCounter').textContent=`完成 ${result.rows.length-failed} 条 · 需复听 ${warn} 条 · 失败 ${failed} 条`
   $('#batchResults').innerHTML=result.rows.map((x,i)=>`<button data-report="${i}" title="${esc(x.error||x.path)}"><span>${esc(attr(x.path))}</span><small>${esc(x.error||technicalLabels[x.grade]+' · '+x.score)}</small></button>`).join('')
   $('#batchResults').onclick=e=>{
     const el=e.target.closest('[data-report]')
     if(el)openPersonal(result.rows[+el.dataset.report])
   }
 }catch(e){if(panel.isConnected)$('#batchCounter').textContent=e.message}
 finally{
   pendingChecks=null
   if(panel.isConnected){
     $('#batchProgress').hidden=true
     $('#batchStop').textContent='完成'
     $('#batchStop').disabled=false
     button('batchStop',dismiss)
   }
 }
}
