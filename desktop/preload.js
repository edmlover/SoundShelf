const {contextBridge,ipcRenderer}=require('electron')
contextBridge.exposeInMainWorld('shelf',{
  call:(method,args)=>ipcRenderer.invoke('call',method,args),
  drag:paths=>ipcRenderer.send('drag',paths),
  layout:cb=>ipcRenderer.on('layout',(_,m)=>cb(m)),
  events:cb=>ipcRenderer.on('engine',(_,m)=>cb(m))
})
