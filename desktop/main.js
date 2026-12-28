const {app,BrowserWindow,ipcMain,screen,globalShortcut,dialog,shell,nativeImage,Menu,Tray} = require('electron')
const {join,dirname,extname,basename,resolve}=require('node:path')
const fs=require('node:fs'), readline=require('node:readline')
const {spawn}=require('node:child_process')
const {ModelLibrary}=require('./models')
const dev=!app.isPackaged
const qa=process.argv.includes('--shelf-test')&&!!process.env.SOUNDSHELF_DATA&&
  basename(process.env.SOUNDSHELF_DATA)==='qa-data'&&fs.existsSync(join(__dirname,'qa.js'))
const home=dev?dirname(__dirname):join(process.resourcesPath,'engine')
if(qa){
  const testHome=process.env.SOUNDSHELF_MIGRATION_QA||process.env.SOUNDSHELF_DISCOVERY_QA||process.env.SOUNDSHELF_INSPECT_QA||process.env.SOUNDSHELF_DEP_QA||process.env.SOUNDSHELF_DESIGN_QA||process.env.SOUNDSHELF_MUSIC_QA||process.env.SOUNDSHELF_PERSONAL_QA?join(process.env.SOUNDSHELF_DATA,'test-profile'):join(app.getPath('temp'),'SoundShelf-qa')
  fs.mkdirSync(testHome,{recursive:true})
  app.setPath('userData',testHome)
}
let tray
const prefsPath=join(app.getPath('userData'),qa?'qa.json':'window.json')
let prefs={mode:'library',dock:true,pin:false,edge:true,width:374,finderKey:'Ctrl+Alt+F'}
if(qa&&process.env.SOUNDSHELF_START_PANEL)prefs.mode='production'
try{if(!qa) Object.assign(prefs,JSON.parse(fs.readFileSync(prefsPath,'utf8')))}catch{}
let win,child,seq=0,closing=false,busy=false,dragging=false,shortcut=false
let finder, finderShortcut=false, finderAudio=false, finderDragging=false, finderOpening=false
let finderOptions={theme:'dark',gain:.48,latency:60,device:null}
const finderFiles=new Set(),receipts=new Map()
const finderKeys=['Ctrl+Alt+F','Alt+Shift+F','Ctrl+Shift+J','Ctrl+Alt+Space','']
let leave=0,edgeSince=0,grace=0,edgeReady=true,resizeTimer,changing=false,awaitPanel=false
let arrangedBox,arrangeTimer
const pending=new Map(),allowed=new Set(),dirs=new Set(),picked=new Set()
const clipSources=new Map()
let personalId=0
function recordDrag(paths){
  const originals=[...new Set(paths.map(p=>clipSources.get(p)||p))]
  rpc('recordBehavior',{kind:'drags',paths:originals}).catch(()=>{})
}
let maintaining=false
const send=(event,data)=>{ if(win&&!win.isDestroyed()) win.webContents.send(event,data) }
const modelLibrary=new ModelLibrary(app.getPath('userData'),dev?home:resolve(process.resourcesPath,'..','..','..'),
  home,m=>send('engine',m))
function save(){
  if(!qa) fs.writeFileSync(prefsPath,JSON.stringify(prefs))
}
function rpc(method,data={}){
  return new Promise((res,rej)=>{
    if(!child?.stdin.writable) return rej(Error('本地引擎已关闭'))
    pending.set(++seq,{res,rej})
    child.stdin.write(JSON.stringify({seq,method,data})+'\n')
  })
}
function start(){
  child=spawn(dev?join(home,'.venv','Scripts','python.exe'):join(home,'ShelfEngine.exe'),
      dev?['-X','utf8','-u',join(home,'engine.py')]:[],{windowsHide:true,cwd:home,stdio:'pipe'})
  child.stderr.on('data',s=>fs.appendFileSync(join(app.getPath('userData'),'engine.log'),s))
  child.on('exit',()=>{
    for(const promise of pending.values()) promise.rej(Error('引擎已停止'))
    pending.clear()
    if(!closing) send('engine',{event:'failure',error:'引擎已停止，请重启 SoundShelf'})
  })
  readline.createInterface({input:child.stdout}).on('line',line=>{
    let m
    try{m=JSON.parse(line)}catch{return}
    if(m.event){
      if(closing)return
      if(finderAudio&&['position','ended','failure'].includes(m.event)){
        if(finder&&!finder.isDestroyed())finder.webContents.send('engine',m)
        return
      }
      send('engine',m)
      return
    }
    const waiter=pending.get(m.seq)
    if(!waiter)return
    pending.delete(m.seq)
    if(m.error)waiter.rej(Error(m.error))
    else waiter.res(m.result)
  })
}

const pro=()=>prefs.mode==='production'
function currentDisplay(){
  return screen.getAllDisplays().find(d=>d.id===prefs.display)||screen.getPrimaryDisplay()
}
function state(){
  return {...prefs,shortcut,finderShortcut,max:win.isMaximized(),version:app.getVersion()}
}
function setMode(mode){
  if(maintaining)return state()
  if(!['library','production'].includes(mode)||mode===prefs.mode)return state()
  remember()
  if(!pro())prefs.libraryMax=win.isMaximized()
  prefs.mode=mode
  save()
  arrange()
  // The button in the library can be far away from the new edge panel.
  awaitPanel=pro()
  return state()
}
function arrange(){
  changing=true
  if(win.isMaximized())win.unmaximize()
  const area=currentDisplay().workArea
  const clamp=(n,l,h)=>Math.max(l,Math.min(n,h))
  let box
  if(pro()&&prefs.dock){
    box={...area,width:clamp(prefs.width,302,Math.min(720,area.width))}
  }else{
    const last=pro()?prefs.float:prefs.library
    const width=Math.min(area.width,last?.width||(pro()?392:1270))
    const height=Math.min(area.height,last?.height||(pro()?760:850))
    box={width,height,x:clamp(last?.x??Math.round(area.x+(area.width-width)/2),area.x,area.x+area.width-width),
      y:clamp(last?.y??Math.round(area.y+(area.height-height)/2),area.y,area.y+area.height-height)}
  }
  if(!pro())win.setMaximumSize(12000,12000)
  win.setMinimumSize(pro()?302:880,pro()?438:635)
  if(pro())win.setMaximumSize(760,12000)
  win.setBounds(box)
  arrangedBox=box
  if(pro())win.setAlwaysOnTop(true,'screen-saver')
  else{
    win.setAlwaysOnTop(!!prefs.libraryPin)
    if(prefs.libraryMax)win.maximize()
  }
  clearTimeout(arrangeTimer)
  arrangeTimer=setTimeout(()=>changing=false,180)
  send('layout',state())
  grace=Date.now()+1300
}
function remember(){
  if(changing||!win||win.isDestroyed()||win.isMaximized()||win.isMinimized()||!win.isVisible())return
  const b=win.getBounds()
  prefs.display=screen.getDisplayMatching(b).id
  // Frameless windows expose the exact viewport size without the invisible resize border.
  const [width,height]=win.getContentSize()
  b.width=width
  b.height=height
  // Fractional DPI can add a pixel on each setBounds/getBounds round trip.
  for(const key of ['x','y','width','height']){
    if(arrangedBox&&Math.abs(b[key]-arrangedBox[key])<=2)b[key]=arrangedBox[key]
  }
  if(!pro()) prefs.library=b
  else if(prefs.dock){
    if(Math.abs(prefs.width-b.width)>2)prefs.width=Math.min(720,b.width)
  }
  else prefs.float=b
  save()
}
function hide(){
  if(dragging||busy||!pro())return
  awaitPanel=false
  leave=edgeSince=0
  edgeReady=false
  win.hide()
  rpc('stop').catch(()=>{})
  send('engine',{event:'hidden'})
}
function reveal(focus=true){
  if(win.isMinimized())win.restore()
  grace=Date.now()+900
  leave=edgeSince=0
  if(focus){win.show();win.focus()}
  else win.showInactive()
  if(pro()&&!win.isAlwaysOnTop())win.setAlwaysOnTop(true,'screen-saver')
}
function toggle(){
  closeFinder()
  if(win.isVisible()&&!win.isMinimized()&&pro()) hide()
  else if(!pro()&&win.isFocused()) win.minimize()
  else reveal()
}
function hover(pointer){
  if(!win||win.isDestroyed()||!pro()||busy||dragging||win.isMinimized()||changing||finder?.isVisible())return
  const p=pointer||screen.getCursorScreenPoint(),now=Date.now()
  if(!win.isVisible()){
    const a=currentDisplay().workArea
    const near=p.x>=a.x&&p.x<a.x+(prefs.edgeSize||3)&&p.y>a.y+a.height*.23&&p.y<a.y+a.height*.77
    if(!near){edgeSince=0;edgeReady=true}
    if(near&&prefs.edge&&edgeReady){
      if(!edgeSince)edgeSince=now
      if(now-edgeSince>(prefs.showDelay??320))reveal(false)
    }
    return
  }
  const b=win.getBounds()
  const inside=p.x>=b.x-5&&p.x<=b.x+b.width+5&&p.y>=b.y-5&&p.y<=b.y+b.height+5
  if(inside||!win.isFocused())awaitPanel=false
  if(inside||awaitPanel||prefs.pin||now<grace){leave=0;return}
  if(!leave)leave=now
  if(now-leave>(prefs.hideDelay??570)&&!busy) hide()
}
function endDrag(){
  if(!dragging)return
  dragging=false
  if(closing||win.isDestroyed())return
  // FL Studio can raise its Playlist above a pinned source after an OLE drop.
  // Only the pinned panel should return after the drop.
  const restorePanel=pro()&&prefs.pin&&win.isVisible()
  if(restorePanel)win.hide()
  else if(pro()&&!prefs.pin)hide()
  win.setOpacity(1)
  win.setIgnoreMouseEvents(false)
  if(restorePanel){
    win.showInactive()
    win.setAlwaysOnTop(true,'screen-saver')
    setTimeout(()=>{
      if(closing||dragging||!pro()||!prefs.pin||win.isDestroyed()||!win.isVisible())return
      if(!win.isAlwaysOnTop()){
        win.show()
        win.focus()
        win.setAlwaysOnTop(true,'screen-saver')
      }
    },350)
  }
  grace=Date.now()+750
}
const iconPath=join(__dirname,'mark.png')
const audioExt=/^\.(wav|wave|aif|aiff|aifc|flac|ogg|mp3|caf|w64|opus|rf64)$/i
let reference='',discoveryId=0
async function authorizeReference(file){
  if(!file||!audioExt.test(extname(file)))throw Error('请选择一条本地音频文件')
  const real=await fs.promises.realpath(file)
  if(!audioExt.test(extname(real))||!(await fs.promises.stat(real)).isFile())throw Error('请选择有效的音频文件')
  return reference=real
}
ipcMain.handle('referenceDrop',(e,path)=>{
  if(e.sender!==win.webContents)throw Error('无效窗口')
  return authorizeReference(path)
})
async function discover(p){
  const id=++discoveryId
  const path=p.path||''
  if(path&&path!==reference&&!allowed.has(path)&&!(await validatedPaths([path])).length)throw Error('请重新选择参考声音')
  if(id!==discoveryId)return {cancelled:true}
  const clamp=(n,max)=>Math.min(max,Math.max(0,Math.round(+n)||0))
  const query={path,text:String(p.text||'').slice(0,201),model:p.model||'clap',threads:clamp(p.threads,12)||1,
    transient:clamp(p.transient,100),spectrum:clamp(p.spectrum,100)}
  let data=await rpc('discover',query)
  if(data.needsRuntime&&id===discoveryId){
    send('engine',{event:'discoveryProgress',phase:'核对本机模型与运行环境'})
    const verified=await modelLibrary.parameters(query,true,query.model)
    if(id===discoveryId)data=await rpc('discover',verified)
  }
  if(id!==discoveryId)return {cancelled:true}
  data.rows?.forEach(row=>allowed.add(row.path))
  return data
}
const collator=new Intl.Collator('zh-CN',{numeric:true,sensitivity:'base'})
async function validatedPaths(paths){
  if(!Array.isArray(paths)||paths.length>100)throw Error('一次最多校验 100 条')
  const roots=(await rpc('roots')).map(r=>r.path.replace(/[\\/]+$/,'').toLowerCase()+'\\')
  const within=file=>roots.some(root=>file.toLowerCase().startsWith(root))
  const valid=await Promise.all(paths.map(async file=>{
    if(typeof file!=='string'||!within(file)||!audioExt.test(extname(file)))return
    try{
      const real=await fs.promises.realpath(file)
      if(within(real)&&audioExt.test(extname(real))&&(await fs.promises.stat(real)).isFile()){
        allowed.add(file)
        return file
      }
    }catch{}
  }))
  return valid.filter(Boolean)
}
function closeFinder(){
  if(!finder||finder.isDestroyed())return
  if(finderAudio){finderAudio=false;rpc('stop').catch(()=>{})}
  if(finder.isVisible())finder.hide()
  grace=Date.now()+650
}
async function toggleFinder(){
  if(closing||dragging||finderDragging||finderOpening||maintaining)return
  if(finder?.isVisible())return closeFinder()
  finderOpening=true
  try{
    if(!finder){
      finder=new BrowserWindow({width:620,height:432,show:false,frame:false,resizable:false,
        skipTaskbar:true,alwaysOnTop:true,backgroundColor:'#1d1e23',icon:iconPath,
        webPreferences:{preload:join(__dirname,'preload.js'),contextIsolation:true,sandbox:true,nodeIntegration:false,spellcheck:false}})
      finder.webContents.setWindowOpenHandler(()=>({action:'deny'}))
      finder.webContents.on('will-navigate',e=>e.preventDefault())
      finder.on('blur',()=>{if(!finderDragging)closeFinder()})
      finder.on('close',e=>{if(!closing){e.preventDefault();closeFinder()}})
      finder.on('closed',()=>{finder=null})
      await finder.loadFile(join(__dirname,'finder.html'))
    }
    if(closing||!finder)return
    const a=screen.getDisplayNearestPoint(screen.getCursorScreenPoint()).workArea
    const width=Math.min(620,a.width),height=Math.min(432,a.height)
    finder.setBounds({x:a.x+Math.round((a.width-width)/2),y:a.y+Math.round((a.height-height)*.34),width,height})
    finder.setAlwaysOnTop(true,'screen-saver')
    finder.show();finder.focus()
    finder.webContents.send('engine',{event:'finderOpen',...finderOptions})
  }catch(err){
    finder?.destroy()
    send('engine',{event:'failure',error:'无法打开快速搜索 · '+err.message})
  }finally{finderOpening=false}
}
async function finderCall(method,p){
  if(method==='finderClose')return closeFinder()
  if(!finder.isVisible())return
  if(method==='finderQuery'){
    const data=await rpc(method,{text:String(p.text||'').slice(0,512)})
    if(data){
      finderFiles.clear()
      data.rows.forEach(row=>finderFiles.add(row.path))
    }
    return data||{rows:[],total:0}
  }
  if(method==='stop'){
    if(finderAudio){finderAudio=false;return rpc('stop')}
    return
  }
  if(!finderFiles.has(p.path))throw Error('请从搜索结果中选择声音')
  if(method==='play'){
    finderAudio=true
    send('engine',{event:'finderPlayback'})
    return rpc('play',{...finderOptions,start:0,end:1,a:0,path:p.path,loop:false,playId:p.playId})
  }
  if(method==='finderBasket'){
    if(!(await validatedPaths([p.path])).length)throw Error('原件不可用，请检查硬盘')
    return new Promise((resolve,reject)=>{
      const id=++seq
      const timeout=setTimeout(()=>{receipts.delete(id);reject(Error('未收到素材篮响应'))},3000)
      receipts.set(id,value=>{clearTimeout(timeout);resolve(value)})
      send('engine',{event:'basketRequest',path:p.path,id})
    })
  }
  throw Error('未知操作')
}
async function directory(path){
  if(!dirs.has(path))throw Error('请选择库内目录')
  const entries=await fs.promises.readdir(path,{withFileTypes:true})
  return entries.flatMap(e=>{
    const dir=e.isDirectory()
    if(!dir&&(!e.isFile()||!audioExt.test(extname(e.name))))return []
    const file=join(path,e.name)
    ;(dir?dirs:allowed).add(file)
    return [{dir,name:e.name,path:file}]
  }).sort((a,b)=>Number(b.dir)-Number(a.dir)||collator.compare(a.name,b.name))
}
async function pick(){
  const wasBusy=busy
  busy=true
  try{
    const {filePaths,canceled}=await dialog.showOpenDialog(win,{title:'连接本地素材目录',properties:['openDirectory']})
    if(canceled)return null
    const path=filePaths[0]
    dirs.add(path)
    picked.add(path)
    return path
  }finally{busy=wasBusy;grace=Date.now()+1200}
}
const maintenanceMethods=new Set(['depPreview','depApply','depArchive','movePreview','moveApply','backupCatalog','restoreCatalog','duplicateReport','fingerprint'])
const methods=new Set(['roots','summary','query','item','update','job','cancel','play','stop','volume','loop','wave','clip','add','remove','history','devices','pause','resume'])
methods.add('musicInfo')
methods.add('musicSave')
methods.add('musicCount')
methods.add('estimate')
methods.add('spectrum')
methods.add('cancelSpectrum')
ipcMain.handle('call',async(e,method,p={})=>{
  if(closing)return null
  if(e.sender===finder?.webContents)return finderCall(method,p)
  if(e.sender!==win.webContents)throw Error('无效窗口')
  if(maintenanceMethods.has(method)){
    if(maintaining||dragging||finderDragging)throw Error('请等待当前操作完成')
    if(method.startsWith('move')&&(!picked.has(p.new)||!dirs.has(p.old)))throw Error('请重新选择素材目录')
    maintaining=true
    closeFinder()
    try{
      if(method==='depPreview'||method==='depArchive'){
        const archive=method==='depArchive'
        const chosen=await dialog.showOpenDialog(win,{title:archive?'选择存放新归档的目录':p.code?'选择 REAPER 工程的媒体目录':'选择 FL 导出的 Project data files 目录',properties:archive?['openDirectory','createDirectory']:['openDirectory']})
        if(chosen.canceled||!chosen.filePaths.length)return {cancelled:true}
        p={code:p.code,directory:chosen.filePaths[0]}
      }
      const result=await rpc(method,p)
      if(method==='depArchive'&&!qa)shell.showItemInFolder(join(result.path,'manifest.json'))
      if(method==='movePreview')picked.add(result.new)
      if(method==='moveApply'||method==='restoreCatalog'){
        dirs.clear();allowed.clear();picked.clear();finderFiles.clear();clipSources.clear()
      }
      return result
    }finally{maintaining=false}
  }
  switch(method){
    case 'transfer':case 'waveCache':case 'stopMaintenance':return rpc(method,p)
    case 'cancelPersonal':personalId++;return rpc(method)
    case 'personalState':case 'saveVote':case 'quality':{
      const id=method==='quality'?++personalId:personalId
      if(p.path&&!allowed.has(p.path)&&!(await validatedPaths([p.path])).length)throw Error('请重新选择库内音频')
      if(method==='quality'){
        await rpc('item',{path:p.path})
        if(id!==personalId)return {cancelled:true}
      }
      return rpc(method,{path:p.path,vote:p.vote})
    }
    case 'qualityBatch':{
      if(!Array.isArray(p.paths)||!p.paths.length)throw Error('请重新选择库内音频')
      const id=++personalId
      const missing=p.paths.filter(path=>!allowed.has(path))
      for(let i=0;i<missing.length;i+=100){
        const group=missing.slice(i,i+100)
        if((await validatedPaths(group)).length!==group.length)throw Error('请检查所选声音是否均在已连接的库内')
        if(id!==personalId)return {cancelled:true}
      }
      return rpc(method,{paths:[...new Set(p.paths)]})
    }
    case 'recommend':{
      ++personalId
      const result=await rpc(method,{scene:p.scene,model:p.model})
      result.rows?.forEach(row=>allowed.add(row.path))
      return result
    }
    case 'changeLearning':return rpc(method,{behavior:p.behavior,reset:p.reset})
    case 'learnBasket':return rpc('recordBehavior',{kind:'baskets',paths:p.paths.filter(x=>allowed.has(x)||finderFiles.has(x))})
    case 'referencePick':{
      const pick=await dialog.showOpenDialog(win,{title:'选择参考声音',properties:['openFile'],
        filters:[{name:'音频文件',extensions:'wav wave aif aiff aifc flac ogg mp3 caf w64 opus rf64'.split(' ')}]})
      return pick.canceled?null:authorizeReference(pick.filePaths[0])
    }
    case 'discover':return discover(p)
    case 'cancelDiscovery':discoveryId++;return rpc(method)
    case 'libraries':{
      const data=await rpc(method)
      data.roots.forEach(x=>dirs.add(x.path))
      return data
    }
    case 'finderOptions':
      finderOptions={theme:p.theme,gain:p.gain,latency:p.latency,device:p.device};return
    case 'finderOpen':return toggleFinder()
    case 'basketCheck':return validatedPaths(p.paths)
    case 'basketReceipt':receipts.get(p.id)?.(p.added);receipts.delete(p.id);return
    case 'play':finderAudio=false;break
    case 'layout': return state()
    case 'models': return modelLibrary.info()
    case 'modelProbe':
      await modelLibrary.probe(!!p.force)
      return modelLibrary.info()
    case 'modelSelect': return modelLibrary.select(p.model,p.device)
    case 'modelDownload': return modelLibrary.startDownload(p.key)
    case 'modelCancelDownload': return modelLibrary.cancelDownload(p.key)
    case 'modelWarm':
      return rpc('warm',await modelLibrary.parameters({type:'analyze',threads:p.threads},true))
    case 'modelLink':
    case 'modelRuntime':{
      const linking=method==='modelLink'
      const wasBusy=busy
      busy=true
      try{
        const {canceled,filePaths}=await dialog.showOpenDialog(win,{
          title:linking?'连接已有 CLAP2 模型目录':'选择安装了 OpenCLIP 的 python.exe',
          properties:[linking?'openDirectory':'openFile'],
          ...(linking?{}:{filters:[{name:'Python',extensions:['exe']}]}),
        })
        if(canceled)return null
        return linking?await modelLibrary.link(filePaths[0]):await modelLibrary.selectRuntime(filePaths[0])
      }finally{busy=wasBusy;grace=Date.now()+1200}
    }
    case 'settings':{
      const newFinder=finderKeys.includes(p.finderKey)?p.finderKey:prefs.finderKey
      const changingFinder=newFinder!==prefs.finderKey
      if(changingFinder&&newFinder&&!globalShortcut.register(newFinder,toggleFinder))throw Error('快速搜索快捷键已被占用')
      const key=p.hotkey
      if(key!==prefs.hotkey&&['Alt+Shift+S','Ctrl+Alt+S','Ctrl+Shift+Space','Alt+Shift+B'].includes(key)){
        const prev=prefs.hotkey||'Alt+Shift+S'
        if(key!==prev){
          if(!globalShortcut.register(key,toggle)){
            if(changingFinder&&newFinder)globalShortcut.unregister(newFinder)
            throw Error('快捷键已被占用，请换一组')
          }
          globalShortcut.unregister(prev)
          shortcut=true
        }
        prefs.hotkey=key
      }
      if(changingFinder){
        if(finderShortcut)globalShortcut.unregister(prefs.finderKey)
        finderShortcut=!!newFinder
        prefs.finderKey=newFinder
      }
      prefs.showDelay=Math.min(2000,Math.max(80,+p.showDelay||320))
      prefs.hideDelay=Math.min(6000,Math.max(150,+p.hideDelay||570))
      prefs.edgeSize=Math.min(12,Math.max(1,+p.edgeSize||3))
      prefs.edge=!!p.edge
      save()
      send('layout',state())
      return state()
    }
    case 'activity': grace=Date.now()+1600;return
    case 'mode':return setMode(p.mode)
    case 'pin':
      if(pro()){
        prefs.pin=!prefs.pin
        if(!win.isAlwaysOnTop())win.setAlwaysOnTop(true,'screen-saver')
      }else{
        prefs.libraryPin=!prefs.libraryPin
        win.setAlwaysOnTop(prefs.libraryPin)
      }
      save();return state()
    case 'dock':
      remember();prefs.dock=!prefs.dock;save();arrange();return state()
    case 'edge': prefs.edge=!prefs.edge;save();return state()
    case 'hide': hide();return
    case 'min':win.minimize();return
    case 'max':if(!pro())win.isMaximized()?win.unmaximize():win.maximize();return
    case 'close':win.close();return
    case 'busy':busy=!!p.value;grace=Date.now()+900;return
    case 'depInspect':case 'projectState':case 'projectOptions':case 'projectFiles':return rpc(method,p)
    case 'reaperAction':{
      const file=join(__dirname,'SoundShelf_REAPER.lua')
      if(!qa)shell.showItemInFolder(file)
      return file
    }
    case 'layerMix':{
      if(!Array.isArray(p.layers)||!p.layers.length||p.layers.length>8)throw Error('请选择 1–8 条声音')
      const files=p.layers.map(x=>x.path)
      if((await validatedPaths(files)).length!==files.length)throw Error('请检查所选素材是否在线')
      const result=await rpc('layerMix',{layers:p.layers,mode:p.mode})
      for(const file of result.paths)allowed.add(file)
      return result
    }
    case 'musicHints':return rpc('musicHints',{paths:p.paths.slice(0,250).filter(x=>allowed.has(x))})
    case 'folder':return directory(p.path)
    case 'pick':return pick()
    case 'reveal':
      if(allowed.has(p.path))shell.showItemInFolder(p.path)
      return
    case 'clips':
      return shell.openPath(process.env.SOUNDSHELF_DATA||join(app.getPath('appData'),'..','Local','SoundShelf'))
  }
  if(['job','estimate'].includes(method)&&p.paths?.some(path=>!allowed.has(path)))throw Error('请重新选中音频')
  if(!methods.has(method))throw Error('未知操作')
  if(['play','wave','spectrum','item','clip','musicInfo','musicSave'].includes(method)&&!allowed.has(p.path)){
    const real=await fs.promises.realpath(p.path)
    const roots=await rpc('roots')
    if(!audioExt.test(extname(real))||!roots.some(r=>real.toLowerCase().startsWith(join(r.path,'.').replace(/[\\/]+$/,'').toLowerCase()+'\\')))throw Error('请重新选择库内音频')
    allowed.add(p.path)
  }
  if(['add','remove'].includes(method)&&!dirs.has(p.path))throw Error('请重新选择目录')
  const analysis=method==='estimate'||method==='job'&&p.type==='analyze'
  const result=await rpc(method,analysis?await modelLibrary.parameters(p,method==='job'):p)
  if(method==='roots')result.forEach(x=>dirs.add(x.path))
  if(method==='query')result?.rows.forEach(x=>allowed.add(x.path))
  if(method==='clip'){allowed.add(result);clipSources.set(result,p.path)}
  return result
})
ipcMain.on('drag',async(e,paths)=>{
  if(e.sender===finder?.webContents){
    if(!finder.isVisible()||finderDragging||dragging||paths.length!==1||!finderFiles.has(paths[0]))return
    finderDragging=true
    try{
      const pressed=await rpc('drag')
      finder.setIgnoreMouseEvents(true);finder.setOpacity(0)
      if(pressed&&!qa){
        recordDrag(paths)
        e.sender.startDrag({file:paths[0],icon:nativeImage.createFromPath(iconPath).resize({width:36})})
      }
    }catch(err){send('engine',{event:'failure',error:err.message})}
    finally{
      finderDragging=false
      closeFinder()
      if(finder){finder.setOpacity(1);finder.setIgnoreMouseEvents(false)}
    }
    return
  }
  if(e.sender!==win.webContents||dragging||!paths.length||paths.some(p=>!allowed.has(p)))return
  dragging=true
  try{
    const pressed=await rpc('drag')
    if(pro()){
      win.setIgnoreMouseEvents(true)
      win.setOpacity(0)
    }
    if(!pressed||qa)return
    // On Windows the native OLE drag loop ends on release or Esc.
    recordDrag(paths)
    e.sender.startDrag({file:paths[0],files:paths,icon:nativeImage.createFromPath(iconPath).resize({width:36})})
  }catch(err){send('engine',{event:'failure',error:err.message})}
  finally{endDrag()}
})
if(!app.requestSingleInstanceLock())app.quit()
else{
  app.on('second-instance',()=>{if(win)reveal()})
  app.whenReady().then(()=>{
    app.setAppUserModelId('SoundShelf.Studio')
    Menu.setApplicationMenu(null)
    start()
    let checking=false
    const syncProjects=async()=>{
      if(checking||maintaining||closing)return
      checking=true
      try{
        if(await rpc('projectSync'))send('engine',{event:'projectsChanged'})
      }catch(e){if(!closing&&!maintaining)send('engine',{event:'projectError',error:e.message})}
      finally{checking=false}
    }
    const poll=setInterval(syncProjects,4500)
    app.once('will-quit',()=>clearInterval(poll))
    syncProjects()
    win=new BrowserWindow({frame:false,show:false,backgroundColor:'#1d1e23',icon:iconPath,
      webPreferences:{preload:join(__dirname,'preload.js'),contextIsolation:true,sandbox:true,nodeIntegration:false,spellcheck:false}})
    win.webContents.setWindowOpenHandler(()=>({action:'deny'}))
    win.webContents.on('will-navigate',e=>e.preventDefault())
    win.webContents.session.setPermissionRequestHandler((wc,perm,done)=>done(false))
    win.on('will-move',e=>{if(pro()&&prefs.dock)e.preventDefault()})
    for(const event of ['maximize','unmaximize'])win.on(event,()=>{
      if(!pro()&&!changing){prefs.libraryMax=event==='maximize';save()}
    })
    win.on('will-resize',(e,b,meta)=>{
      if(pro()&&prefs.dock&&meta.edge!=='right')e.preventDefault()
    })
    for(const event of ['resize','move'])win.on(event,()=>{clearTimeout(resizeTimer);resizeTimer=setTimeout(remember,260)})
    win.on('close',()=>{remember();closing=true})
    win.on('closed',()=>{child?.stdin.end();app.quit()})
    screen.on('display-removed',arrange)
    screen.on('display-metrics-changed',arrange)
    tray=new Tray(nativeImage.createFromPath(iconPath).resize({width:24}))
    tray.setToolTip('SoundShelf · 单击唤回')
    tray.on('click',()=>reveal())
    tray.setContextMenu(Menu.buildFromTemplate([
      {label:'快速搜索',click:toggleFinder},
      {label:'打开资料库',click:()=>{setMode('library');reveal()}},
      {label:'打开制作模式',click:()=>{setMode('production');reveal()}},
      {type:'separator'},{label:'退出 SoundShelf',click:()=>win.close()}
    ]))
    shortcut=globalShortcut.register(prefs.hotkey||'Alt+Shift+S',toggle)
    finderShortcut=!!prefs.finderKey&&globalShortcut.register(prefs.finderKey,toggleFinder)
    arrange()
    win.once('ready-to-show',()=>{
      awaitPanel=pro()
      reveal()
      if(qa){
        if(process.env.SOUNDSHELF_DEP_QA)require('./dep-qa')({win,app,rpc,dialog})
        else if(process.env.SOUNDSHELF_DESIGN_QA)require('./design-qa')({win,app,rpc})
        else if(process.env.SOUNDSHELF_MUSIC_QA)require('./music-qa')({win,app,rpc})
        else if(process.env.SOUNDSHELF_PERSONAL_QA)require('./personal-qa')({win,app,rpc})
        else if(process.env.SOUNDSHELF_INSPECT_QA)require('./inspector-qa')({win,app,rpc})
        else if(process.env.SOUNDSHELF_DISCOVERY_QA)require('./discovery-qa')({win,app,dialog})
        else if(process.env.SOUNDSHELF_MIGRATION_QA)require('./migration-qa')({win,app,dialog})
        else require('./qa')({win,rpc,directory,hover,hide,reveal,app,screen,prefs,endDrag,getFinder:()=>finder})
      }
    })
    win.loadFile(join(__dirname,'index.html'))
    setInterval(hover,75)
  })
  app.on('will-quit',()=>{modelLibrary.close();tray?.destroy();globalShortcut.unregisterAll()})
}
