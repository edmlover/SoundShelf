'use strict'
const api=window.shelf
const $=s=>document.querySelector(s)
const input=$('#finderSearch'),results=$('#finderResults'),statusLine=$('#finderStatus')
const add=$('#finderAdd'),drag=$('#finderDrag'),empty=$('#finderEmpty')
const template=$('#finderRow').content
lucide.createIcons()
for(const node of template.querySelectorAll('[data-lucide]')){
  const key=node.dataset.lucide.split('-').map(s=>s[0].toUpperCase()+s.slice(1)).join('')
  node.replaceWith(lucide.createElement(lucide.icons[key]))
}
let rows=[],index=-1,playing=false,playId=0,queryId=0,timer,messageTimer
let gain=.48,device=null,latency=60,pending=false,playWhenReady=false
const content=()=>input.value.trim()
const formatTime=t=>!Number.isFinite(t)?'—':t<60?t.toFixed(2)+' s':Math.floor(t/60)+':'+String(Math.floor(t%60)).padStart(2,'0')
function message(text=''){
  clearTimeout(messageTimer)
  statusLine.title=statusLine.textContent=text
  statusLine.hidden=!text
  if(text)messageTimer=setTimeout(()=>message(),3500)
}
function error(e){message(String(e?.message||e).replace(/^.*Error:\s*/,''))}
function select(i){
  index=i
  add.disabled=drag.disabled=!rows[i]
  for(const [n,el] of Array.from(results.children).entries()){
    el.classList.toggle('selected',n===i)
    el.classList.toggle('playing',n===i&&playing)
    el.setAttribute('aria-selected',n===i)
  }
  const el=results.children[i]
  if(el){
    el.scrollIntoView({block:'nearest'})
    input.setAttribute('aria-activedescendant',el.id)
  }else input.removeAttribute('aria-activedescendant')
}
function resetAudio(){
  playing=false
  --playId
  results.querySelector('.playing')?.classList.remove('playing')
}
function stop(){
  playWhenReady=false
  if(!playing)return
  resetAudio()
  api.call('stop').catch(error)
}
async function listen(i,toggle=false){
  if(!rows[i])return
  if(toggle&&playing&&index===i){stop();return}
  message()
  const id=--playId
  playing=true
  select(i)
  try{
    await api.call('play',{path:rows[i].path,gain,device,latency,start:0,end:1,a:0,loop:false,playId:id})
  }catch(e){if(id===playId){resetAudio();error(e)}}
}
function beginDrag(e,i){
  e.preventDefault()
  if(!rows[i])return
  stop()
  select(i)
  api.drag([rows[i].path])
}
function rowElement(row,i){
  const el=template.firstElementChild.cloneNode(true)
  el.dataset.file=i
  el.id='hit-'+i
  el.title=row.path
  const name=row.path.split(/[\\/]/).pop()
  el.querySelector('b').textContent=name.replace(/\.[^.]+$/,'')
  el.querySelector('small').textContent=[
    name.split('.').pop().toUpperCase(),row.category,row.material!=='未定'&&row.material,row.pack
  ].filter(Boolean).join('  ·  ')
  el.querySelector('.duration').textContent=formatTime(row.seconds)
  el.querySelector('.rating').textContent=row.rating?'★ '+row.rating:''
  el.onclick=()=>{input.focus();listen(i,true)}
  el.ondragstart=e=>beginDrag(e,i)
  return el
}
function showEmpty(title,note){
  empty.hidden=false
  empty.querySelector('strong').textContent=title
  empty.querySelector('p').textContent=note
}
async function query(id,text){
  try{
    const data=await api.call('finderQuery',{text})
    if(id!==queryId)return
    if(!data)throw Error('请重新输入关键词')
    rows=data.rows
    const total=data.total??rows.length
    $('#finderCount').textContent=total.toLocaleString('zh-CN')+' 条'+(total>rows.length?' · 前 '+rows.length+' 条':'')
    if(!rows.length){
      showEmpty('没有匹配的声音','试试更短的关键词，或在资料库刷新目录索引')
      return
    }
    empty.hidden=true
    results.replaceChildren(...rows.map(rowElement))
    results.hidden=false
    results.scrollTop=0
    select(0)
    if(playWhenReady)listen(0)
  }catch(e){
    if(id!==queryId)return
    $('#finderCount').textContent=''
    showEmpty('搜索暂时不可用',String(e.message).replace(/^.*Error:\s*/,''))
  }finally{
    if(id===queryId){pending=false;playWhenReady=false}
  }
}
function search(delay=110){
  stop()
  message()
  clearTimeout(timer)
  const id=++queryId,text=content()
  rows=[]
  results.hidden=empty.hidden=true
  results.replaceChildren()
  select(-1)
  $('#finderClear').hidden=!input.value
  $('#finderWelcome').hidden=!!text
  $('#finderCount').textContent=text?'正在搜索…':''
  pending=!!text
  if(text)timer=setTimeout(()=>query(id,text),delay)
}
function closeFinder(){
  stop()
  clearTimeout(timer)
  ++queryId
  api.call('finderClose').catch(error)
}
input.oninput=e=>{if(!e.isComposing)search()}
input.oncompositionend=()=>search()
$('#finderClose').onclick=closeFinder
$('#finderClear').onclick=()=>{input.value='';input.focus();search()}
for(const chip of document.querySelectorAll('.examples button')){
  chip.onclick=()=>{input.value=chip.textContent;input.focus();search(0)}
}
drag.ondragstart=e=>beginDrag(e,index)
drag.onclick=()=>message('按住并拖动到 DAW 轨道')
add.onclick=async()=>{
  const row=rows[index]
  if(!row)return
  input.focus()
  try{
    const ok=await api.call('finderBasket',{path:row.path})
    message(ok===false?'素材篮里已有这条声音':'已加入素材篮')
  }catch(e){error(e)}
}
document.onkeydown=e=>{
  if(e.isComposing||e.keyCode===229)return
  if(e.key==='Escape'){e.preventDefault();if(!e.repeat)closeFinder();return}
  if(e.key==='Enter'&&e.target.closest('button')&&!e.ctrlKey)return
  if(!['ArrowUp','ArrowDown','Enter'].includes(e.key))return
  e.preventDefault()
  if(e.key==='Enter'&&e.ctrlKey){if(!e.repeat)add.click();return}
  if(pending){playWhenReady=true;return}
  if(!rows.length)return
  input.focus()
  if(e.key==='Enter'){
    if(!e.repeat)listen(index,true)
  }else{
    const i=Math.max(0,Math.min(rows.length-1,index+(e.key==='ArrowUp'?-1:1)))
    if(i!==index||!playing)listen(i)
  }
}
api.events(m=>{
  if(m.event==='finderOpen'){
    resetAudio()
    document.body.classList.toggle('light',m.theme==='light')
    gain=m.gain??.48;device=m.device??null;latency=m.latency??60
    input.focus();input.select();search(0)
  }else if(m.event==='ended'&&m.playId===playId)resetAudio()
  else if(m.event==='hidden')resetAudio()
  else if(m.event==='failure'){resetAudio();error(m.error)}
})
