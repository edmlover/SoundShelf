'use strict'
// The two canvases are drawn only for changes to the source, geometry or selection.
// Playback moves a composited clip edge and needle, never a new FFT or image.
const waveView=(()=>{
 const cursor=$('#waveCursor')
 let data=null,image=null,pixels=null,cuts=[],loading=false,error='',generation=0
 let automatic=false,beforeDrag=null,timer=0
 const wantsDetails=()=>inspector.mode!=='wave'||inspector.slicing
 const clamp=x=>Math.max(0,Math.min(1,x))
 const where=e=>clamp((e.clientX-canvas.getBoundingClientRect().left)/canvas.clientWidth)
 const frequency=n=>n>=1000?(n/1000).toFixed(1)+' kHz':Math.round(n)+' Hz'
 const palette=[[13,15,27],[24,28,56],[55,44,99],[117,60,136],[191,73,120],[245,106,77],[255,174,86],[255,225,145],[255,254,222]]
 const colorMap=Array.from({length:256},(_,i)=>{
   const t=i*(palette.length-1)/255,k=Math.min(Math.floor(t),palette.length-2)
   return palette[k].map((a,j)=>Math.round(a+(palette[k+1][j]-a)*(t-k)))
 })
 function decode(){
   if(image||!data)return
   const {width:w,height:h}=data
   const encoded=atob(data.spectrogram)
   pixels=new Uint8Array(w*h)
   image=document.createElement('canvas')
   image.width=w;image.height=h
   const ctx=image.getContext('2d')
   const buffer=ctx.createImageData(w,h)
   for(let x=0;x<w;x++)for(let y=0;y<h;y++){
     const i=x*h+y,pos=4*((h-y-1)*w+x)
     const color=colorMap[pixels[i]=encoded.charCodeAt(i)]
     buffer.data[pos]=color[0];buffer.data[pos+1]=color[1];buffer.data[pos+2]=color[2];buffer.data[pos+3]=255
   }
   ctx.putImageData(buffer,0,0)
 }
 function sync(){
   inspector.sync({loading,error,cuts})
 }
 function boundaries(){
   cuts=[]
   if(!inspector.slicing||!data)return
   const threshold=(100-inspector.sensitivity)*.01
   cuts.push(0)
   for(const marker of data.transients){
     if(marker.strength<threshold||marker.time-cuts.at(-1)*data.seconds<.01||marker.time>=data.seconds-.01)continue
     cuts.push(marker.time/data.seconds)
   }
   cuts.push(1)
 }
 function reset(){
   ++generation;clearTimeout(timer)
   if(loading)call('cancelSpectrum').catch(()=>{})
   data=image=pixels=null;cuts=[];loading=automatic=false;error=''
   cursor.hidden=true
   if(down!==null){down=null;call('busy',{value:false})}
   beforeDrag=null
   sync()
 }
 function request(retry=false){
   if(!wantsDetails()||!current){
     if(loading){
       ++generation;clearTimeout(timer);loading=false
       call('cancelSpectrum').catch(()=>{})
     }
     error='';boundaries();sync();return
   }
   if(loading||data||error&&!retry){boundaries();sync();return}
   const serial=++generation,path=current.path
   loading=true;error='';sync()
   // Scrolling through the browser must not start a decoder on each passing row.
   timer=setTimeout(async()=>{
     try{
       const result=await call('spectrum',{path})
       if(serial!==generation||path!==current?.path)return
       if(!result)throw Error('频谱分析中断，请重试')
       data=result
       if(!current.seconds){current.seconds=data.seconds;track()}
       boundaries()
     }catch(e){
       if(serial===generation)error=String(e.message).replace(/^.*Error:\s*/,'')
     }finally{
       if(serial===generation){loading=false;sync();render()}
     }
   },90)
 }
 function drawSpectrum(ctx,w,h){
   decode()
   ctx.imageSmoothingEnabled=true
   ctx.drawImage(image,0,13,w,h-13)
   ctx.font='10px Plex'
   let previous=0
   for(const hz of [12000,4000,1000,250]){
     const i=data.frequencies.findIndex(x=>x>=hz)
     if(i<0)continue
     const y=Math.round(h-(h-13)*(i+.5)/data.height)
     if(y<20||y-previous<16||y>h-6)continue
     previous=y
     ctx.fillStyle='#ffffff21';ctx.fillRect(0,y,w,1)
     const label=hz>=1000?hz/1000+'k':hz+' Hz'
     const size=ctx.measureText(label).width
     ctx.fillStyle='#121622ca';ctx.fillRect(w-size-9,y-7,size+9,14)
     ctx.fillStyle='#ebefff';ctx.fillText(label,w-size-5,y+3)
   }
 }
 function drawEnvelope(ctx,w,h,rgb){
   const mid=Math.round((h+13)*.5)
   ctx.fillStyle='#ffffff1f';ctx.fillRect(0,mid,w,1)
   const max=Math.max(.00001,...bars)
   const cols=Math.max(1,Math.floor(w/(opt.barWidth||(pro?2:2.7))))
   const grad=ctx.createLinearGradient(0,13,0,h)
   grad.addColorStop(0,'#ffab78');grad.addColorStop(.56,'#ff754e');grad.addColorStop(1,'#cf472d')
   if(bars.length)for(let i=0;i<cols;i++){
     let v=0,peak=Math.floor(i*bars.length/cols)
     for(let j=peak;j<(i+1)*bars.length/cols;j++)if(bars[j]>v){peak=j;v=bars[j]}
     const a=Math.max(.8,(h-16)*.48*Math.pow(v/max,opt.wavePower))
     if(rgb){
       const color=data.rgb[Math.min(data.width-1,Math.floor((peak+.5)*data.width/bars.length))]
       ctx.fillStyle=`rgb(${color[0]} ${color[1]} ${color[2]})`
     }else ctx.fillStyle=grad
     ctx.fillRect(i*w/cols,mid-a,w/cols*.76,2*a)
   }
 }
 function render(){
   const dpr=window.devicePixelRatio||1,w=canvas.clientWidth,h=canvas.clientHeight
   if(!w||!h)return
   paintWidth=w
   for(const c of [canvas,played]){
     if(c.width!==Math.round(w*dpr))c.width=Math.round(w*dpr)
     if(c.height!==Math.round(h*dpr))c.height=Math.round(h*dpr)
   }
   const spectrum=data&&inspector.mode==='spectrum',rgb=data&&inspector.mode==='rgb'
   needle.hidden=!bars.length&&!spectrum
   const ctx=canvas.getContext('2d')
   ctx.setTransform(dpr,0,0,dpr,0,0);ctx.clearRect(0,0,w,h)
   const len=current?.seconds||0
   if(spectrum)drawSpectrum(ctx,w,h)
   else drawEnvelope(ctx,w,h,rgb)
   const ticks=pro?4:10
   ctx.font='9px Plex'
   for(let n=0;n<ticks;n++){
     const x=Math.round(w*n/ticks)
     ctx.fillStyle='#ffffff12';ctx.fillRect(x,0,1,h)
     if(len>0){
       ctx.fillStyle='#a0a4b1'
       ctx.fillText(len<60?(len*n/ticks).toFixed(2):mm(len*n/ticks).slice(0,5),x+4,9)
     }
   }
   if(region){
     ctx.fillStyle='#10111b9e'
     ctx.fillRect(0,13,w*region[0],h-13);ctx.fillRect(w*region[1],13,w*(1-region[1]),h-13)
     ctx.fillStyle='#ff875024';ctx.fillRect(region[0]*w,0,(region[1]-region[0])*w,h)
   }
   let last=-10
   for(let i=1;i<cuts.length-1;i++){
     const x=Math.round(cuts[i]*w)
     if(x-last<3)continue
     last=x
     ctx.fillStyle='#8bf9de83';ctx.fillRect(x,13,1,h-13)
     ctx.fillStyle='#9bffe2';ctx.beginPath();ctx.moveTo(x-3,12);ctx.lineTo(x+4,12);ctx.lineTo(x+.5,17);ctx.fill()
   }
   if(region)for(const x of region){
     ctx.fillStyle='#ffb284';ctx.fillRect(x*w,0,1.5,h)
     ctx.fillRect(x*w-2,0,5,5)
   }
   const overlay=played.getContext('2d')
   overlay.clearRect(0,0,played.width,played.height)
   overlay.drawImage(canvas,0,0)
   // Retain spectral colors behind the playback cursor.
   overlay.globalCompositeOperation='source-atop'
   overlay.fillStyle=spectrum?'#ffe9d61c':rgb?'#fff4dc40':'#ffe8d8c9'
   overlay.fillRect(0,0,played.width,played.height)
   overlay.globalCompositeOperation='source-over'
   paintTime=-1e6;paintHead()
 }
 function sliceAt(x){
   let lo=0,hi=cuts.length-1
   while(hi-lo>1){
     const mid=(lo+hi)>>1
     if(cuts[mid]<=x)lo=mid
     else hi=mid
   }
   return lo
 }
 function selectSlice(i){
   if(!current||!inspector.slicing||!Number.isInteger(i)||i<0||i>=cuts.length-1)return
   region=[cuts[i],cuts[i+1]];position=region[0];automatic=true
   sync();prepare();render();play(true)
 }
 function clear(){
   automatic=false;region=null
   if(playing)play()
   prepare();sync();render()
 }
 function hover(e){
   if(!current?.seconds)return
   const r=canvas.getBoundingClientRect(),x=where(e)
   const labels=[mm(x*current.seconds)]
   if(cuts.length>2&&!e.shiftKey)labels.unshift('#'+(sliceAt(x)+1))
   if(inspector.mode==='spectrum'&&pixels&&e.clientY>=r.top+13){
     const y=Math.min(data.height-1,Math.floor(data.height*clamp((r.bottom-e.clientY)/(r.height-13))))
     const value=pixels[Math.min(data.width-1,Math.floor(data.width*x))*data.height+y]
     labels.push(frequency(data.frequencies[y]))
     if(!pro||r.width>440)labels.push((value?Math.round((value/255-1)*72):'≤−72')+' dB rel.')
   }
   cursor.hidden=false
   cursor.classList.toggle('right',x>.5)
   cursor.style.transform=`translateX(${x*r.width}px)`
   cursor.firstElementChild.textContent=labels.join(' · ')
 }
 canvas.onpointerdown=e=>{
   if(!current||e.button!==0||down!==null)return
   down=where(e);beforeDrag=region;canvas.setPointerCapture(e.pointerId)
   call('busy',{value:true})
 }
 canvas.onpointermove=e=>{
   hover(e)
   if(down===null)return
   const end=where(e)
   if(Math.abs(end-down)*canvas.clientWidth<4)return
   region=[down,end].sort((a,b)=>a-b);render()
 }
 canvas.onpointerleave=()=>cursor.hidden=true
 canvas.onpointerup=e=>{
   if(down===null)return
   call('busy',{value:false})
   const end=where(e),start=down,click=Math.abs(start-end)*canvas.clientWidth<4
   down=beforeDrag=null
   if(click&&cuts.length>2&&!e.shiftKey){selectSlice(sliceAt(end));return}
   automatic=false;region=click?null:[start,end].sort((a,b)=>a-b)
   position=region?.[0]??end
   if(playing)play()
   prepare();sync();render()
 }
 canvas.onpointercancel=()=>{
   if(down===null)return
   region=beforeDrag;down=beforeDrag=null;cursor.hidden=true
   call('busy',{value:false});render()
 }
 canvas.ondblclick=clear
 window.addEventListener('inspectSlice',e=>selectSlice(e.detail))
 window.addEventListener('inspectChange',e=>{
   if(e.detail==='audition'){
     if(playing)play()
     return
   }
   cursor.hidden=true
   request(e.detail==='retry')
   if(automatic&&(e.detail==='slice'||e.detail==='sensitivity')){
     // A manual selection survives a sensitivity change.
     clear()
   }else render()
 })
 return {render,reset,request,clear,get cuts(){return cuts},get ready(){return !!data},get error(){return error}}
})()
