'use strict'
const $=q=>document.querySelector(q), all=q=>Array.from(document.querySelectorAll(q))
const sample=[
 {name:'Door_Wood_Close.wav',position:0,duration:.827},
 {name:'Latch_Click.wav',position:1.1,duration:.056},
 {name:'Debris_Short.wav',position:1.55,duration:.63},
 {name:'Hinge_Squeak.wav',position:2.4,duration:1.28,muted:true},
 {name:'Metal_Impact.wav',position:4.1,duration:1.584}]
let rows=sample,source='示例条目',mode
const say=msg=>$('#message').textContent=msg
function panel(i){
 all('[data-step]').forEach((b,j)=>{b.classList.toggle('active',i===j);b.setAttribute('aria-pressed',i===j)})
 all('[data-pane]').forEach((p,j)=>p.hidden=i!==j)
 $('#stepNumber').textContent='0'+(i+1)+' / 04'
}
all('[data-step]').forEach((b,i)=>b.onclick=()=>panel(i))
function read(){
 return Flow.validate(Object.fromEntries(Object.keys(Flow.defaults).map(k=>{
   const el=$('#'+k)
   return [k,el.type==='checkbox'?el.checked:el.type==='number'?el.valueAsNumber:el.value]
 })))
}
function fill(c){
 for(const [k,v] of Object.entries(Flow.validate(c))){
   const el=$('#'+k)
   if(typeof v==='boolean')el.checked=v
   else el.value=v
 }
 update()
}
function update(){
 try{
   const c=read()
   const parts=Flow.run(c,rows)
   const valid=parts.filter(x=>!x.reason)
   $('#matches').textContent=valid.length+' 个区域'
   $('#skipped').textContent='跳过 '+(rows.length-valid.length)+' 条'
   $('#sourceKind').textContent=source+' · '+rows.length
   $('#inputName').textContent=rows===sample?'本地示例数据':source+' · 按清单顺序接排'
   $('#rule').textContent='≥ '+c.minimum+' ms'+(c.skipMute?' · 忽略静音':'')
   $('#window').textContent='−'+c.before+' / +'+c.after+' ms'
   $('#pattern').textContent=valid[0]?.label||c.prefix||'按序编号'
   const table=$('tbody')
   table.replaceChildren()
   for(const r of parts.slice(0,300)){
     const tr=table.insertRow(),td=tr.insertCell()
     tr.className=r.reason?'skip':''
     td.textContent=r.label||r.name
     if(r.label){
       const hint=document.createElement('small')
       hint.textContent=r.name;td.append(hint)
     }
     tr.insertCell().textContent=r.reason||r.a.toFixed(3)+' → '+r.b.toFixed(3)
   }
   $('#lua').disabled=$('#save').disabled=false
   say(parts.length>300?'预览只展示前 300 行。':'只读预演 · 导出脚本不会新建区域或更改工程。')
 }catch(e){say(e.message);$('#lua').disabled=$('#save').disabled=true}
}
$('#settings').oninput=update
$('#restore').onclick=()=>fill(Flow.defaults)
$('#demo').onclick=()=>{source='示例条目';rows=sample;update()}
$('#import').onclick=()=>panel(0)
function pick(next){mode=next;$('#openFile').value='';$('#openFile').click()}
$('#load').onclick=()=>pick('flow')
$('#manifest').onclick=()=>pick('manifest')
$('#openFile').onchange=async e=>{
 const f=e.target.files[0]
 if(!f)return
 try{
   if(f.size>16*1024*1024)throw Error('请选择小于 16 MB 的 JSON 文件')
   const parsed=JSON.parse(await f.text())
   if(mode==='flow'){
     if(parsed?.schema!=='reaperflow.preview.v1')throw Error('流程版本不匹配')
     fill(parsed.settings)
   }else{
     rows=Flow.manifest(parsed);source=String(parsed.name||'素材归档')
     update()
   }
 }catch(e){say(e.message)}
}
function download(name,text){
 const a=document.createElement('a'),url=URL.createObjectURL(new Blob([text],{type:'application/octet-stream'}))
 a.download=name;a.href=url;a.click()
 setTimeout(()=>URL.revokeObjectURL(url),30000)
}
$('#lua').onclick=()=>download('ReaperFlow_Preview.lua',Flow.lua(read()))
$('#save').onclick=()=>download('Region_Preview.json',JSON.stringify({schema:'reaperflow.preview.v1',settings:read()},null,2))
fill(Flow.defaults)
