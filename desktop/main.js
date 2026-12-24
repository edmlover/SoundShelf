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
  fs.mkdirSync(join(app.getPath('temp'),'SoundShelf-qa'),{recursive:true})
  app.setPath('userData',join(app.getPath('temp'),'SoundShelf-qa'))
}
let tray
const prefsPath=join(app.getPath('userData'),qa?'qa.json':'window.json')
let prefs={mode:'library',dock:true,pin:false,edge:true,width:374}
try{if(!qa) Object.assign(prefs,JSON.parse(fs.readFileSync(prefsPath,'utf8')))}catch{}
let win,child,seq=0,closing=false,busy=false,dragging=false,shortcut=false
let leave=0,edgeSince=0,grace=0,edgeReady=true,resizeTimer,changing=false,awaitPanel=false
const pending=new Map(),allowed=new Set(),dirs=new Set()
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
  return {...prefs,shortcut,max:win.isMaximized()}
}
function setMode(mode){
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
  win.setMinimumSize(pro()?302:880,pro()?438:635)
  win.setMaximumSize(pro()?760:12000,12000)
  win.setBounds(box)
  if(pro())win.setAlwaysOnTop(true,'screen-saver')
  else{
    win.setAlwaysOnTop(!!prefs.libraryPin)
    if(prefs.libraryMax)win.maximize()
  }
  setTimeout(()=>changing=false,180)
  send('layout',state())
  grace=Date.now()+1300
}
function remember(){
  if(changing||!win||win.isDestroyed()||win.isMaximized()||win.isMinimized()||!win.isVisible())return
  const b=win.getBounds()
  prefs.display=screen.getDisplayMatching(b).id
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
  if(win.isVisible()&&!win.isMinimized()&&pro()) hide()
  else if(!pro()&&win.isFocused()) win.minimize()
  else reveal()
}
function hover(pointer){
  if(!win||win.isDestroyed()||!pro()||busy||dragging||win.isMinimized()||changing)return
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
const collator=new Intl.Collator('zh-CN',{numeric:true,sensitivity:'base'})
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
  busy=true
  try{
    const {filePaths,canceled}=await dialog.showOpenDialog(win,{title:'连接本地素材目录',properties:['openDirectory']})
    if(canceled)return null
    const path=filePaths[0]
    dirs.add(path)
    return path
  }finally{busy=false;grace=Date.now()+1200}
}
const methods=new Set(['roots','summary','query','item','update','job','cancel','play','stop','volume','loop','wave','clip','add','remove','history','devices','pause','resume'])
methods.add('estimate')
ipcMain.handle('call',async(e,method,p={})=>{
  if(closing)return null
  if(e.sender!==win.webContents)throw Error('无效窗口')
  switch(method){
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
      const key=p.hotkey
      if(key!==prefs.hotkey&&['Alt+Shift+S','Ctrl+Alt+S','Ctrl+Shift+Space','Alt+Shift+B'].includes(key)){
        const prev=prefs.hotkey||'Alt+Shift+S'
        if(key!==prev){
          if(!globalShortcut.register(key,toggle))throw Error('快捷键已被占用，请换一组')
          globalShortcut.unregister(prev)
          shortcut=true
        }
        prefs.hotkey=key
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
  if(['play','wave','item','clip'].includes(method)&&!allowed.has(p.path)){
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
  if(method==='clip')allowed.add(result)
  return result
})
ipcMain.on('drag',async(e,paths)=>{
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
      {label:'打开资料库',click:()=>{setMode('library');reveal()}},
      {label:'打开制作模式',click:()=>{setMode('production');reveal()}},
      {type:'separator'},{label:'退出 SoundShelf',click:()=>win.close()}
    ]))
    shortcut=globalShortcut.register(prefs.hotkey||'Alt+Shift+S',toggle)
    arrange()
    win.once('ready-to-show',()=>{reveal();if(qa)require('./qa')({win,rpc,directory,hover,hide,reveal,app,screen,prefs,endDrag})})
    win.loadFile(join(__dirname,'index.html'))
    setInterval(hover,75)
  })
  app.on('will-quit',()=>{modelLibrary.close();tray?.destroy();globalShortcut.unregisterAll()})
}
