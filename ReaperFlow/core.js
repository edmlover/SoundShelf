'use strict'
const Flow=(()=>{
 const defaults={contains:'',minimum:80,skipMute:true,before:5,after:120,prefix:'SFX',start:1,sourceName:true}
 const limits={minimum:3600000,before:60000,after:60000,start:999999}
 function validate(input){
   const out={}
   for(const [k,v] of Object.entries(defaults)){
     const x=input?.[k]
     if(typeof x!==typeof v ||
       (typeof x==='string'&&(/[\x00-\x1f\x7f]/.test(x)||x.length>(k==='prefix'?40:64)))||
       (typeof x==='number'&&(!Number.isSafeInteger(x)||x<0||x>limits[k])))
       throw Error('参数无效，请检查输入范围')
     out[k]=x
   }
   return out
 }
 function manifest(input){
   if(input?.schema!=='soundshelf.media.v1'||!Array.isArray(input.media))throw Error('请选择 SoundShelf 素材归档中的 manifest.json')
   let position=0
   return input.media.map(x=>{
     if(!x||typeof x.name!=='string')throw Error('归档缺少文件名')
     const duration=typeof x.seconds==='number'&&Number.isFinite(x.seconds)&&x.seconds>0?x.seconds:null
     const r={name:x.name,position,duration}
     position+=duration||0
     return r
   })
 }
 function run(input,rows){
   const c=validate(input)
   let seq=c.start
   return [...rows].sort((a,b)=>a.position-b.position).map(row=>{
     const {name,duration,position,muted}=row
     const reason=!name?'无活动 Take':!duration?'时长未知':c.skipMute&&muted?'条目静音':
        duration*1000<c.minimum?'时长不足':!name.includes(c.contains)?'名称不匹配':''
     if(reason)return {name,reason}
     const parts=[c.prefix,c.sourceName?name.replace(/\.[^./\\]+$/,''):'',String(seq++).padStart(3,'0')]
     return {name,label:parts.filter(Boolean).join('_').replace(/[<>:"/\\|?*\x00-\x1f]/g,'_'),
        a:Math.max(0,position-c.before/1000),b:position+duration+c.after/1000}
   })
 }
 function lua(config){
   const c=validate(config)
   const q=JSON.stringify
   return `-- @description ReaperFlow | Preview selected item regions (read only)
-- @version 0.1
local r = reaper
local prefix, term = ${q(c.prefix)}, ${q(c.contains)}
local index = ${c.start}
local count = r.CountSelectedMediaItems(0)
local rows = {}
local function safe(s)
  return (s:gsub('[<>:"/|?*%c]', '_'):gsub(string.char(92),'_'))
end
for i=0,count-1 do
  local item=r.GetSelectedMediaItem(0,i)
  local take=r.GetActiveTake(item)
  local name=take and r.GetTakeName(take) or ''
  local pos=r.GetMediaItemInfo_Value(item,'D_POSITION')
  local dur=r.GetMediaItemInfo_Value(item,'D_LENGTH')
  local muted=r.GetMediaItemInfo_Value(item,'B_MUTE')~=0
  if name~='' and dur>0 and dur*1000>=${c.minimum} and not (${c.skipMute} and muted)
     and name:find(term,1,true) then
    rows[#rows+1]={name=name,pos=pos,dur=dur,order=i}
  end
end
table.sort(rows,function(a,b) if a.pos==b.pos then return a.order<b.order end return a.pos<b.pos end)
local result={string.format("ReaperFlow   %d / %d",#rows,count)}
for _,row in ipairs(rows) do
  local title={}
  if prefix~='' then title[#title+1]=prefix end
  local base=row.name:gsub('%.[^%./'..string.char(92)..']+$','')
  if ${c.sourceName} and base~='' then title[#title+1]=base end
  title[#title+1]=string.format('%03d',index)
  local a=math.max(0,row.pos-${c.before}/1000)
  local b=row.pos+row.dur+${c.after}/1000
  result[#result+1]=string.format('%.3f - %.3f   %s',a,b,safe(table.concat(title,'_')))
  index=index+1
end
r.ShowConsoleMsg(table.concat(result,'\\n')..'\\n')
`
 }
 return {defaults,validate,manifest,run,lua}
})()
if(typeof module!=='undefined')module.exports=Flow
