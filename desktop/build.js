// Portable Windows build. Electron and its local analysis sidecar stay separate.
const {cpSync,mkdirSync,copyFileSync,existsSync,writeFileSync,unlinkSync,renameSync}=require('node:fs')
const {resolve,join,dirname}=require('node:path')
const {execFileSync}=require('node:child_process')
const root=resolve(__dirname,'..')
const dest=join(root,'dist',process.argv.includes('--stage')?'SoundShelf Preview':'SoundShelf Studio')
const src=dirname(require('electron'))
const engine=join(dest,'resources','engine')
const code=join(dest,'resources','app')
const version=require('./package.json').version
async function build(){
 process.chdir(__dirname)
 require('./assets')
 if(!process.argv.includes('--quick')){
   execFileSync(join(root,'.venv','Scripts','pyinstaller.exe'),['--noconfirm','--console','--onedir','--name','ShelfEngine','--collect-binaries','onnxruntime',
     '--add-binary','native_stretch/preview.dll;native_stretch','--add-data','native_stretch/LICENSES.txt;native_stretch','engine.py'],{cwd:root,stdio:'inherit'})
   cpSync(src,dest,{recursive:true})
   if(existsSync(join(dest,'resources','default_app.asar')))unlinkSync(join(dest,'resources','default_app.asar'))
   cpSync(join(root,'dist','ShelfEngine'),engine,{recursive:true})
   mkdirSync(join(engine,'models'),{recursive:true})
   for(const f of ['labels.npz','clap_audio.onnx'])copyFileSync(join(root,'models',f),join(engine,'models',f))
   const exe=join(dest,'SoundShelf Studio.exe')
   renameSync(join(dest,'electron.exe'),exe)
   const {rcedit}=await import('rcedit')
   await rcedit(exe,{icon:resolve('mark.ico'),'product-version':version,'file-version':version,'version-string':{
     ProductName:'SoundShelf Studio',FileDescription:'SoundShelf Studio',OriginalFilename:'SoundShelf Studio.exe',InternalName:'SoundShelf Studio',CompanyName:'SoundShelf'}})
 }
 copyFileSync(join(root,'clap2_worker.py'),join(engine,'clap2_worker.py'))
 cpSync(join(root,'models','clap2-labels'),join(engine,'models','clap2-labels'),{recursive:true})
 cpSync(join(root,'models','discovery'),join(engine,'models','discovery'),{recursive:true})
 mkdirSync(code,{recursive:true})
 for(const file of ['main.js','models.js','index.html','studio.js','studio.css','workflow.css','workflow.js','analysis-models.js','preload.js','mark.png','icons.js','icons.js.LICENSE','manrope.woff2','mono.woff2','mono.woff2.LICENSE','manrope.woff2.LICENSE',
   'basket.js','basket.css','handoff.css','finder.html','finder.js','finder.css','libraries.js','libraries.css','discovery.js','discovery.css',
   'waveform.js','inspector.js','inspector.css','feedback.js','feedback.css','personal.js','personal.css','music.js','music.css','music-panel.js','music-panel.css','design.js','design.css','SoundShelf_REAPER.lua','dependencies.js','dependencies.css']){
   copyFileSync(join(__dirname,file),join(code,file))
 }
 for(const test of ['qa.js','migration-qa.js','discovery-qa.js','inspector-qa.js','personal-qa.js','music-qa.js','design-qa.js','dep-qa.js']){
   if(process.argv.includes('--test'))copyFileSync(join(__dirname,test),join(code,test))
   else if(existsSync(join(code,test)))unlinkSync(join(code,test))
 }
 writeFileSync(join(code,'package.json'),JSON.stringify({name:'soundshelf-studio',productName:'SoundShelf Studio',version,main:'main.js'}))
 console.log(dest)
}
build().catch(e=>{console.error(e);process.exitCode=1})
