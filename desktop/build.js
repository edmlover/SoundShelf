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
 require('./assets')
 if(!process.argv.includes('--quick')){
   execFileSync(join(root,'.venv','Scripts','pyinstaller.exe'),['--noconfirm','--console','--onedir','--name','ShelfEngine','--collect-binaries','onnxruntime','engine.py'],{cwd:root,stdio:'inherit'})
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
 mkdirSync(code,{recursive:true})
 for(const file of ['main.js','models.js','index.html','studio.js','studio.css','workflow.css','workflow.js','analysis-models.js','preload.js','mark.png','icons.js','icons.js.LICENSE','manrope.woff2','mono.woff2','mono.woff2.LICENSE','manrope.woff2.LICENSE']){
   copyFileSync(join(__dirname,file),join(code,file))
 }
 if(process.argv.includes('--test'))copyFileSync(join(__dirname,'qa.js'),join(code,'qa.js'))
 else if(existsSync(join(code,'qa.js')))unlinkSync(join(code,'qa.js'))
 writeFileSync(join(code,'package.json'),JSON.stringify({name:'soundshelf-studio',productName:'SoundShelf Studio',version,main:'main.js'}))
 console.log(dest)
}
build().catch(e=>{console.error(e);process.exitCode=1})
