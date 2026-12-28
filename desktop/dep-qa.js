const fs=require('node:fs'),assert=require('node:assert/strict')
module.exports=async({win,app,rpc,dialog})=>{
 const wc=win.webContents,errors=[]
 const js=code=>wc.executeJavaScript(code),wait=t=>new Promise(r=>setTimeout(r,t))
 const log=s=>fs.appendFileSync('dep-check.txt',s+'\n')
 const until=async s=>{
   for(let i=0;i<130;i++){if(await js(s))return;await wait(50)}
   throw Error(s+' / '+await js("$('#toast').innerText+' / '+$('#content').innerText.slice(0,450)"))
 }
 const shot=async name=>{
   await wait(190)
   const img=await wc.capturePage()
   fs.writeFileSync(name+'.png',img.resize({width:win.getContentSize()[0]}).toPNG())
 }
 const fit=async()=>assert.deepEqual(await js(`['#content','#depList','#depView','#projectView','#depControls','#sources','#resultsTop','#musicNow','#drag','.tabs','.track'].filter(s=>{
   const el=$(s);if(!el)return false
   const r=el.getBoundingClientRect()
   return r.width&&(r.left<-.5||r.right>innerWidth+.5||el.scrollWidth>el.clientWidth+2)
 })`),[])
 const click=s=>js(`$(${JSON.stringify(s)}).click()`)
 const close=async()=>{await js("dismiss()");await wait(90)}
 wc.on('console-message',d=>{if(/Uncaught|ReferenceError|SyntaxError/.test(d.message))errors.push(d.message)})
 try{
   if(!win.isVisible())win.show()
   await until('ready&&current?.id&&bars.length&&paths.length===4')
   const path=require('node:path'),home=path.dirname(process.env.SOUNDSHELF_DATA)
   dialog.showOpenDialog=async(win,opt)=>({canceled:false,filePaths:[path.join(home,opt.title.includes('归档')?'Export':'Media')]})
   await js("volume(0);design.projects()")
   await until("!!$('[data-deps]')")
   await click('[data-deps]');await until("!!$('#depResolve')")
   await click('#depResolve');await until("!!$('#depUnique')")
   await click('#depUnique')
   assert.equal(await js("$$('#depList select').length"),2)
   await fit();await shot('depReview')
   await click('#depSave');await until("!!$('#depArchive')")
   await click('#depArchive');await until("$('#depNotice').innerText.includes('已归档 2')")
   await fit();await shot('depArchive')
   await click('#depBack');await until("!!$('#flImport')")
   await click('#flImport');await until("!!$('#depUnique')")
   await click('#depUnique');await fit();await shot('depFL')
   await click('#depSave');await until("!!$('#depArchive')")
   await click('#depBack');await until("$$('[data-deps]').length===2")
   await fit();await shot('depProjects')
   await close()
   await click('#production');await until("pro&&!switching")
   if(await js('!prefs.pin'))await click('#pin')
   await wait(250);win.setSize(302,650);await wait(230)
   await js('design.projects()')
   await until("$$('[data-deps]').length===2")
   await fit();await shot('depSmall')
   await click('[data-deps]');await until("!!$('#depArchive')")
   await fit();await shot('depNarrow')
   win.setSize(302,439);await wait(180);await fit()
   assert.deepEqual(errors,[])
   log('REAPER snapshot, renames, FL export directory, archive and narrow panel OK')
   log('UI OK')
 }catch(e){
   log('QA FAIL '+e.stack+' / '+JSON.stringify(errors))
   await shot('depFailure')
 }finally{app.quit()}
}
