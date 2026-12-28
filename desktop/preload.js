const {contextBridge,ipcRenderer,webUtils}=require('electron')
contextBridge.exposeInMainWorld('shelf',{
  call:(method,args)=>ipcRenderer.invoke('call',method,args),
  referenceDrop:file=>ipcRenderer.invoke('referenceDrop',webUtils.getPathForFile(file)),
  drag:paths=>ipcRenderer.send('drag',paths),
  layout:cb=>ipcRenderer.on('layout',(_,m)=>cb(m)),
  events:cb=>ipcRenderer.on('engine',(_,m)=>cb(m))
})
