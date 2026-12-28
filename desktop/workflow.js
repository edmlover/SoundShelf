'use strict'
const localKeys={modeKey:'Tab',focusKey:'Ctrl+F',addKey:'Ctrl+B',basketKey:'Ctrl+Shift+B',analyzeKey:'Ctrl+Enter'}
const defaults={...localKeys,theme:'dark',fps:0,latency:60,device:null,barWidth:0,wavePower:.72,recents:100,searchDelay:130,compact:false,covers:true,motion:true,profile:'first',threads:4,caution:1}
defaults.waveCache=96
defaults.panelThreads=0
let opt={...defaults,...get('workflow',{})}
const modelThreads=()=>pro&&opt.panelThreads?Math.min(opt.threads,opt.panelThreads):opt.threads
loop=get('loop',false)
function shareFinderOptions(){
 call('finderOptions',{theme:document.body.classList.contains('dark')?'dark':'light',gain,device:opt.device,latency:opt.latency})
}
function applyTheme(){
 document.body.classList.toggle('dark',opt.theme==='dark'||(opt.theme==='classic'&&pro))
 shareFinderOptions()
}
function applyOptions(){
 applyTheme()
 call('waveCache',{limit:opt.waveCache})
 document.body.classList.toggle('compact',opt.compact)
 document.body.classList.toggle('plain',!opt.covers)
 document.body.classList.toggle('still',!opt.motion)
 $('#loop').classList.toggle('on',loop)
 $('#auto').classList.toggle('on',auto)
 draw();syncQuick()
}
function mergeRow(target,row){
 const details={}
 for(const k of ['seconds','rate','channels','encoding'])if(!row[k]&&target[k])details[k]=target[k]
 Object.assign(target,row,details)
}
const active=new Map()
const stages={running:'进行中',paused:'已暂停',queued:'排队中',done:'已完成',partial:'部分失败',failed:'失败',stopped:'已停止',interrupted:'已中断'}
const profiles={first:'首段',spread:'分段',dense:'多段',continuous:'连续 30 秒'}
const currentProfile=()=>opt.profile==='continuous'&&modelState.model==='clap'?'first':opt.profile
const elapsed=n=>n==null?'—':n<60?Math.ceil(n)+' 秒':n<3600?Math.ceil(n/60)+' 分钟':(n/3600).toFixed(1)+' 小时'
const dateLabel=n=>new Date(n*1000).toLocaleString('zh-CN',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false})
let latest=null,historyTimer,historySeq=0
function syncQuick(){
 $('#quick').disabled=!selected.size
 $('#quick').title=(selected.size===1?'分析 '+attr([...selected][0]):'分析所选 '+selected.size+' 条')+' · '+modelLabel(modelState.model)+' · '+opt.analyzeKey
 $('#quick span').textContent=selected.size>1?'分析 '+num(selected.size)+' 条':'分析所选'
}
function footerJobs(){
 const t=active.values().next().value
 $('#jobs b').hidden=!active.size;$('#jobs b').textContent=active.size
 $('#progress').hidden=!t
 $('#lastJob').hidden=!!t||!latest
 if(t){
   const eta=taskTiming(t)
   $('#progressLink span').textContent=stages[t.state]+' '+num(t.done)+(t.total?' / '+num(t.total):'')
     +(t.eta&&t.state==='running'?'　'+eta:'')+'　'+(t.detail||t.title)
   $('#progressLink').title=[t.detail||t.title,t.kind==='analyze'&&modelLabel(t.model)+' · '+deviceLabel(t.device),eta].filter(Boolean).join(' · ')
   $('#progress meter').value=t.done/Math.max(t.total,1)
   $('#progress meter').hidden=!t.total
   $('#hold').disabled=t.state==='queued'
   $('#hold').textContent=t.state==='paused'?'继续':'暂停'
 }else if(latest){
   $('#lastJob').textContent=stages[latest.state]+' · '+(latest.done?num(latest.done)+' 条 · ':'')+(latest.detail||latest.title)+'  ›'
   $('#lastJob').title='打开分析中心 · '+latest.title
 }
 if(modal.open&&$('#running'))renderActive()
}
function taskEvent(m){
 if(m.event==='complete'){
   active.delete(m.id);latest=m
   if(modal.open&&$('#jobInfo')){
     $('#jobInfo').textContent=stages[m.state]+' · '+(m.errors?m.errors+' 条失败 · ':'')+(m.state==='failed'||!m.done?m.detail||m.title:m.title)
   }
   if(m.kind==='scan'){
     treeMap.clear();refresh().then(()=>render(true))
   }
   if(!modal.open)notify(stages[m.state]+' · '+(m.errors?m.errors+' 条失败 · ':'')+(!m.done||m.state==='failed'?m.detail||m.title:m.title))
 }else active.set(m.id,m)
 if(m.event==='analyzed'){
   const r=m.row
   for(const k of ['category','material']){
     if(r[k]&&meta[k]&&!meta[k].includes(r[k])){
       meta[k].push(r[k]);$('#'+k).add(new Option(r[k]))
     }
   }
   meta.done+=(r.state===1?1:0)-(m.previous===1?1:0)
   const i=paths.findIndex(x=>x.path===r.path)
   if(i>=0){
     Object.assign(paths[i],r)
     const el=list.querySelector(`.row[data-file="${i}"]`)
     if(el)el.outerHTML=fileRow(paths[i],i)
   }
   if(current?.path===r.path){mergeRow(current,r);track()}
   if(!pro)$('#count').textContent=`${num(total)} 条声音　·　CLAP ${num(meta.done)} / ${num(meta.total)}`
 }
 footerJobs()
 if(modal.open&&$('#running')&&m.event!=='progress'&&!historyTimer){
   historyTimer=setTimeout(()=>{historyTimer=0;loadHistory()},500)
 }
}
async function restoreJobs(){
 const data=await call('history',{})
 if(!latest)latest=data.runs.find(t=>t.ended)
 for(const t of data.active)if(!active.has(t.id))active.set(t.id,t)
 footerJobs()
}
async function run(p){
 const inCenter=modal.open&&!!$('#running')
 if(!inCenter&&modal.open)dismiss()
 if(inCenter&&p.type==='analyze'&&modelState.model!=='clap')$('#jobInfo').textContent='正在检查本地模型…'
 try{
   const v=await call('job',{...p,threads:modelThreads(),profile:currentProfile(),caution:opt.caution})
   if(latest?.id===v.id&&!v.duplicate)return v
   const msg=v.duplicate?'这个任务已经在队列中':'已加入队列 · '+(p.title||'分析声音')
   if(inCenter&&$('#jobInfo'))$('#jobInfo').textContent=msg
   else if(v.duplicate||active.has(v.id))notify(msg)
   return v
 }catch(e){
   if(inCenter&&$('#jobInfo'))$('#jobInfo').textContent=e.message
   else notify(e.message)
 }
}
async function analyzePaths(files){
 if(!files.length)return notify('请先选中声音')
 if(files.some(path=>offlineFile({path})))return notify('所选声音包含离线素材，请在素材库管理中重连')
 if(historyTab()){
   try{for(const path of files)await call('item',{path})}
   catch(e){if(modal.open&&$('#jobInfo'))$('#jobInfo').textContent=e.message;else notify(e.message);return}
 }
 return run({type:'analyze',paths:files,title:files.length===1?attr(files[0]):'所选 '+files.length+' 条声音'})
}
function analyzeSelection(){return analyzePaths([...selected])}
button('quick',analyzeSelection)
button('jobs',()=>jobs())
button('progressLink',()=>jobs())
button('lastJob',()=>jobs(latest?.id))
function controlTask(id,cmd){
 const t=active.get(id)
 if(t)return call(cmd|| (t.state==='paused'?'resume':'pause'),{id})
}
function taskTiming(task){
 if(task.state==='paused'||!['analyze','music'].includes(task.kind))return ''
 if(task.eta>0)return '剩余约 '+durationLabel(task.eta)
 const predicted=task.predicted
 return predicted?.total ? '预计 '+estimateRange(predicted)+(predicted.startup?' ＋ 首次加载':''):''
}
button('hold',()=>controlTask(active.keys().next().value))
button('cancel',()=>controlTask(active.keys().next().value,'cancel'))
function renderActive(){
 const area=$('#running')
 area.hidden=!active.size
 // Keep the buttons stable while file names change under the pointer.
 for(const el of [...area.children])if(!active.has(el.dataset.key))el.remove()
 for(const t of active.values()){
   let el=area.querySelector(`[data-key="${t.id}"]`)
   if(!el){
     el=document.createElement('div');el.dataset.key=t.id
     el.innerHTML='<div class="taskLine"><b></b><button class="pauseJob"></button><button class="stopJob">停止</button></div><div class="taskName"></div><div class="bar"><i></i></div><small></small>'
     el.querySelector('.stopJob').onclick=()=>controlTask(t.id,'cancel')
     el.querySelector('.pauseJob').onclick=()=>controlTask(t.id)
     area.append(el)
   }
   el.querySelector('b').textContent=stages[t.state]+' · '+t.title
   el.querySelector('.taskName').textContent=t.detail||'等待开始'
   el.querySelector('i').style.width=(100*t.done/Math.max(1,t.total))+'%'
   el.querySelector('.bar').hidden=!t.total
   el.querySelector('small').textContent=[num(t.done)+(t.total?' / '+num(t.total):' 条'),t.errors+' 失败',
     t.kind==='analyze'&&modelLabel(t.model)+' · '+deviceLabel(t.device),taskTiming(t)].filter(Boolean).join('　')
   el.querySelector('.pauseJob').hidden=t.state==='queued'
   el.querySelector('.pauseJob').textContent=t.state==='paused'?'继续':'暂停'
 }
}
let logPage=0,runFilter=''
async function loadHistory(){
 if(!modal.open||!$('#running'))return
 const seq=++historySeq
 const data=await call('history',{id:runFilter,errors:$('#onlyErrors').checked,term:$('#logQuery').value.trim(),offset:logPage*40})
 if(seq!==historySeq||!modal.open||!$('#running'))return
 const select=$('#runs')
 if(document.activeElement!==select||!select.options.length){
   select.innerHTML='<option value="">全部任务</option>'+data.runs.map(t=>`<option value="${t.id}">${dateLabel(t.created)}　${stages[t.state]} · ${esc(t.title)}</option>`).join('')
   select.value=runFilter
 }
 const t=data.runs.find(t=>t.id===runFilter)
 $('#runSummary').textContent=t?[stages[t.state],t.kind==='analyze'&&`${modelLabel(t.model)} · ${deviceLabel(t.device)} · ${profiles[t.profile]} · ${t.threads} 线程`,num(t.done)+' 条',t.errors+' 失败',t.ended&&'用时 '+elapsed(t.ended-t.created),t.detail].filter(Boolean).join('　'):'按完成时间倒序显示 · 点击文件名试听，右侧可重新分析'
 $('#logs').innerHTML=data.items.map((x,i)=>{
   const desc=x.error||(x.model==='music'?'音乐识别 · '+x.label:[x.label||'分类待确认',x.material?'候选 '+x.material:x.candidates?'待确认 '+x.candidates:'',x.windows?x.windows+' 段':'无有效片段',modelLabel(x.model),x.warning].filter(Boolean).join(' · '))
   return `<div class="record"><button data-audition="${i}" title="${esc(x.path)}&#10;${esc(desc)}">${icon(x.error?'triangle-alert':'play')}<span><b>${esc(attr(x.path))}</b><small class="${x.error?'warn':''}">${esc(desc)}</small></span></button><time>${dateLabel(x.at)}</time><button title="重新分析" data-retry="${i}">${icon('rotate-cw')}</button></div>`
 }).join('')||'<p class="none">这里还没有匹配的分析记录</p>'
 $('#logs').onclick=async e=>{
   const btn=e.target.closest('button')
   if(!btn)return
   try{
     const x=data.items[btn.dataset.audition??btn.dataset.retry]
     const r=await call('item',{path:x.path})
     if(btn.dataset.retry!=null)await (x.model==='music'?MusicJobs.batch([r.path]):analyzePaths([r.path]))
     else {dismiss();choose(-1,true,r)}
   }catch(e){$('#jobInfo').textContent=e.message}
 }
 $('#logBack').disabled=!logPage
 $('#logNext').disabled=!data.more
 $('#logPage').textContent='第 '+(logPage+1)+' 页'
}
function jobs(id=''){
 logPage=0;runFilter=id
 const s=scope()
 const filtered=!browsing()&&!historyTab()&&!ref&&s.order!=='taste'&&(!s.status||s.status==='todo')&&(s.kind||s.pack||s.category||s.material||s.text||s.favorites||s.status||s.music)
 pop('分析中心',`<div class="analysisPlan">
 <div class="actions"><button id="planModel">${icon('cpu')}${modelLabel(modelState.model)} · ${deviceLabel(activeDevice())}${icon('chevron-down')}</button>
 <button id="params">${profiles[currentProfile()]} · ${modelThreads()} 线程 ${icon('sliders-horizontal')}</button></div>
 <div id="planEstimate" aria-live="polite"><span>选中素材后即可估算耗时</span></div>
 </div>
 <div class="actions"><button id="mfChosen" ${selected.size?'':'disabled'} title="识别所选的 BPM、调性和采样类型">${icon('music-2')}音乐识别</button><button id="chosen" class="primary" ${selected.size?'':'disabled'}>${icon('audio-lines')}分析所选 · ${selected.size}</button>
 ${filtered?'<button id="pendingFilter">筛选内待分析…</button>':''}<button id="pendingAll">全库待分析…</button></div>
 <p id="jobInfo" role="status"></p><div id="running"></div>
 <div class="logTools"><strong>分析记录</strong><label><input type="checkbox" id="onlyErrors"> 仅失败</label></div>
 <div class="logFilters"><select id="runs"></select><input id="logQuery" placeholder="搜索文件名或路径"></div>
 <p id="runSummary"></p><div id="logs"></div>
 <div class="actions pages"><button id="logBack">上一页</button><small id="logPage"></small><button id="logNext">下一页</button></div>`)
 modal.className='workflow center'
 renderActive()
 button('mfChosen',()=>MusicJobs.batch([...selected]))
 button('chosen',analyzeSelection)
 button('planModel',()=>openModels(()=>jobs(runFilter)))
 button('params',()=>settings(1))
 button('pendingAll',()=>previewAnalysis({title:'全库待分析'},'全库待分析','开始全库分析'))
 if(filtered)button('pendingFilter',()=>previewAnalysis({scope:s,title:'筛选内待分析 · '+[s.text,s.kind,s.pack,s.category,s.material,s.favorites&&'精选'].filter(Boolean).join(' ')},'筛选内待分析','开始分析'))
 if(id&&(active.get(id)||latest)?.kind==='music'){
   $('#planEstimate').textContent='音乐识别使用本机 CPU。完成两条后按实际速度估算剩余时间。'
 }else if(selected.size)previewAnalysis({paths:[...selected]},'CLAP · 所选声音')
 $('#runs').onchange=e=>{runFilter=e.target.value;logPage=0;$('#logs').scrollTop=0;loadHistory()}
 
 $('#onlyErrors').onchange=()=>{logPage=0;loadHistory()}
 $('#logQuery').oninput=()=>{logPage=0;clearTimeout(historyTimer);historyTimer=setTimeout(()=>{historyTimer=0;loadHistory()},160)}
 button('logBack',()=>{logPage--;loadHistory();$('#logs').scrollTop=0})
 button('logNext',()=>{logPage++;loadHistory();$('#logs').scrollTop=0})
 loadHistory()
}

const settingTabs=['试听与波形','声音分析','制作模式','浏览与索引','快捷键']
const initialPanel={hotkey:'Alt+Shift+S',finderKey:'Ctrl+Alt+F',edge:true,showDelay:320,hideDelay:570,edgeSize:3}
async function settings(tabIndex=0){
 const form={...opt,...initialPanel,auto,loop,gain:Math.round(gain*100)}
 for(const k in initialPanel)form[k]=prefs[k]??initialPanel[k]
 let devices=[]
 pop('工作流设置 · v'+prefs.version,'<p>正在读取音频设备…</p>')
 modal.className='workflow options'
 try{devices=await call('devices')}catch{}
 if(!modal.open||!modal.classList.contains('options'))return
 if(form.device!==null&&!devices.some(x=>x.id===form.device))form.device=null
 const field=(key,title,items,note='')=>{
   const input=key==='gain'?`<div class="gainField"><input data-opt="gain" type="range" min="0" max="100" value="${form.gain}"><output>${form.gain}%</output></div>`:items===true?`<input data-opt="${key}" type="checkbox" ${form[key]?'checked':''}>`:
   `<select data-opt="${key}">${items.map(x=>{const [v,label]=Array.isArray(x)?x:[x,x];return `<option value="${esc(JSON.stringify(v))}" ${form[key]===v?'selected':''}>${esc(label)}</option>`}).join('')}</select>`
   return `<label class="field"><span>${title}${note?' <small>'+note+'</small>':''}</span>${input}</label>`
 }
 const ms=(...a)=>a.map(x=>[x,x+' ms'])
 const tabs=()=>[
  field('device','输出设备',[[null,'系统默认'],...devices.map(x=>[x.id,x.host+' · '+x.name+' · '+x.rate/1000+' kHz'])],'下次试听生效')+
  field('latency','请求缓冲',ms(15,30,45,60,90,120,200,300),'爆音时调大，实际值由驱动决定')+
  field('gain','试听音量')+
  field('auto','切换时自动试听',true)+field('loop','循环播放选区或整条',true)+
  field('fps','播放指针刷新',[[0,'跟随显示器'],[120,'上限 120 Hz'],[60,'上限 60 Hz'],[30,'上限 30 Hz']])+
  field('barWidth','波形密度',[[0,'自动'],[1,'细密'],[2,'标准'],[4,'宽条']])+
  field('wavePower','弱信号显示',[[.45,'增强'],[.72,'均衡'],[1,'线性']],'仅改变波形显示'),
  '<div class="actions"><button id="manageModels">'+icon('cpu')+modelLabel(modelState.model)+' · '+deviceLabel(activeDevice())+'　模型管理</button></div>'+
  '<p>整条做技术检查。下方策略决定模型听哪些片段。</p>'+
  field('profile','长音取样',[['first','首段 · 1 段'],['spread','分段 · 最多 3 段'],['dense','多段 · 最多 5 段'],
    ...(modelState.model==='clap'?[]:[['continuous','连续 · 最多 30 秒']])],'分段时每段最多 10 秒')+
  field('threads','模型 CPU 线程',[1,2,3,4,6,8,10,12],'工程负载高时建议 1–2 线程')+
  field('caution','候选判定',[[.6,'宽松 · ×0.6'],[1,'标准 · ×1'],[1.5,'谨慎 · ×1.5'],[2,'严格 · ×2']],'提高分差门槛会留下更多待确认结果')+
  '<p>参数仅影响新任务。右键声音或按 '+form.analyzeKey+' 可重新分析。结果保留在本机，可在分析中心查阅。</p>',
  field('edge','屏幕左缘中段唤回',true)+
  field('edgeSize','感应宽度',[1,2,3,4,6,8,12].map(x=>[x,x+' px']))+
  field('showDelay','边缘停留时间',ms(80,150,220,320,500,800,1200,2000))+
  field('hideDelay','移出后自动收起',ms(150,300,450,570,800,1200,2000,4000,6000),'取消图钉固定后生效')+
  field('panelThreads','制作时分析线程上限',[[0,'跟随声音分析'],[1,'1 线程'],[2,'2 线程'],[4,'4 线程']],'仅限制在制作模式新建的模型任务，已提交任务保持原配置')+
  '<p>顶部橙色按钮标出当前模式。点左侧「返回资料库」或按 '+form.modeKey+' 切换。点「自动收起」可固定面板，拖动文件到 DAW 时面板会临时让位。</p>',
  field('theme','界面配色',[['dark','统一深色'],['light','统一浅色'],['classic','浅色资料库 · 深色制作']])+
  field('compact','紧凑行高',true)+field('covers','显示素材包封面',true)+field('motion','界面过渡动画',true,'不影响播放指针')+
  field('searchDelay','输入后开始搜索',ms(0,60,130,220,350,500))+
  field('recents','最近试听上限',[30,60,100,200,500],'缩小时会清理更早的试听记录')+
  field('waveCache','波形内存缓存',[[0,'关闭'],24,48,96,192,384,512],'打开时另缓存最多 12 条频谱和切片，退出时释放')+
  '<div class="actions"><button id="openFolders">'+icon('hard-drive')+'素材库管理 · 迁移与备份</button><button id="clearWaves">清空波形缓存</button></div><button id="preferenceOptions">'+icon('heart')+'个人偏好 · 行为学习与重置</button><p>'+form.focusKey+' 搜索　·　空格试听　·　↑ ↓ 切换　·　1–5 评分　·　0 清除评分</p>',
  field('finderKey','全局快速搜索',['Ctrl+Alt+F','Alt+Shift+F','Ctrl+Shift+J','Ctrl+Alt+Space',['','关闭'] ],
     prefs.finderKey&&!prefs.finderShortcut?'此键已被占用，请更换':'在 DAW 中也可使用')+
  field('hotkey','全局唤回 / 隐藏',['Alt+Shift+S','Ctrl+Alt+S','Ctrl+Shift+Space','Alt+Shift+B'],prefs.shortcut?'':'当前不可用')+
  '<p>以下快捷键只在主窗口生效。打开快速搜索浮窗后，按 Ctrl+Enter 加入素材篮，按 Esc 关闭。</p>'+
  field('modeKey','切换模式',['Tab','F2','F3','F4'])+
  field('focusKey','聚焦搜索框',['Ctrl+F','Ctrl+K','F3','F6'])+
  field('addKey','加入素材篮',['Ctrl+B','Ctrl+D','Ctrl+Enter','F7'])+
  field('basketKey','打开素材篮',['Ctrl+Shift+B','Ctrl+B','Ctrl+J','F8'])+
  field('analyzeKey','分析所选',['Ctrl+Enter','Ctrl+Shift+Enter','Ctrl+J','F9'])+
  '<div class="actions"><button id="resetKeys">恢复默认快捷键</button></div>'
 ]
 function panel(){
   $('#settingPane').innerHTML=tabs()[tabIndex]
   $('#settingPane').scrollTop=0
   $$('[data-section]').forEach(b=>b.classList.toggle('selectedTab',+b.dataset.section===tabIndex))
   if($('#openFolders'))button('openFolders',folders)
   if($('#preferenceOptions'))button('preferenceOptions',()=>openPersonal(null,'settings'))
   if($('#clearWaves'))button('clearWaves',async()=>{await call('waveCache',{limit:opt.waveCache,clear:true});$('#settingNote').textContent='已清空波形内存缓存，原件和分析结果保留'})
   if($('#manageModels'))button('manageModels',()=>openModels(()=>settings(1)))
   if($('#resetKeys'))button('resetKeys',()=>{
     Object.assign(form,localKeys,{hotkey:initialPanel.hotkey,finderKey:initialPanel.finderKey})
     panel();$('#settingNote').textContent='点击应用设置后恢复默认快捷键'
   })
 }
 $('#content').innerHTML=`<div class="settingTabs">${settingTabs.map((s,i)=>`<button data-section="${i}">${s}</button>`).join('')}</div>
 <div class="actions presets"><small>快速预设</small><button data-preset="music">音乐采样</button><button data-preset="fx">音效设计</button><button data-preset="light">低负载</button></div>
 <div id="settingPane"></div><p id="settingNote"></p>
 <div class="actions bottom"><button id="defaultSettings">恢复默认</button><button id="discard">取消</button><button class="primary" id="apply">应用设置</button></div>`
 $('#settingPane').oninput=e=>{
   if(e.target.dataset.opt==='gain')$('.gainField output').textContent=e.target.value+'%'
 }
 $('#settingPane').onchange=e=>{
   const el=e.target
   if(el.dataset.opt)form[el.dataset.opt]=el.type==='checkbox'?el.checked:JSON.parse(el.value)
 }
 $$('[data-section]').forEach(b=>b.onclick=()=>{tabIndex=+b.dataset.section;panel()})
 $$('[data-preset]').forEach(b=>b.onclick=()=>{
   const preset=b.dataset.preset
   const [values,tip]={
    music:[{loop:true,auto:true,threads:2,profile:'first',compact:true},'循环、自动试听、首段、2 线程、紧凑列表'],
    fx:[{loop:false,auto:true,threads:4,profile:'spread',wavePower:.45},'单次、自动试听、分段、4 线程、弱信号增强'],
    light:[{fps:60,threads:1,profile:'first',latency:120,motion:false},'60 Hz、1 线程、首段、120 ms 缓冲、关闭过渡']
   }[preset]
   Object.assign(form,values);panel();$('#settingNote').textContent='待应用 · '+tip
 })
 button('defaultSettings',()=>{
   Object.assign(form,defaults,initialPanel,{auto:true,gain:48,loop:false})
   panel();$('#settingNote').textContent='点击应用后恢复默认，保留素材目录、评分和分析记录'
 })
 button('discard',dismiss)
 button('apply',async()=>{
   try{
     const bindings=Object.keys(localKeys).map(k=>form[k])
     const conflict=bindings.find((s,i)=>bindings.indexOf(s)!==i)
     if(conflict)throw Error('快捷键 '+conflict+' 重复，请为每个操作选择不同按键')
     if(!form.edge&&!prefs.shortcut&&form.hotkey===(prefs.hotkey||initialPanel.hotkey))throw Error('快捷键已占用，请换一组或保留边缘唤回')
     syncLayout(await call('settings',form))
     for(const k in defaults)opt[k]=form[k]
     save('workflow',opt)
     auto=form.auto;loop=form.loop
     save('auto',auto);save('loop',loop);call('loop',{loop})
     volume(form.gain/100);save('gain',gain)
     recent=recent.slice(0,opt.recents);save('recent',recent)
     applyOptions();syncLayout(prefs);dismiss()
     if(historyTab()||browsing())render(true)
     notify('设置已保存')
   }catch(e){$('#settingNote').textContent=e.message}
 })
 panel()
}
