-- @description ReaperFlow | Preview selected item regions (read only)
-- @version 0.1
local r = reaper
local prefix, term = "SFX", ""
local index = 1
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
  if name~='' and dur>0 and dur*1000>=80 and not (true and muted)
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
  if true and base~='' then title[#title+1]=base end
  title[#title+1]=string.format('%03d',index)
  local a=math.max(0,row.pos-5/1000)
  local b=row.pos+row.dur+120/1000
  result[#result+1]=string.format('%.3f - %.3f   %s',a,b,safe(table.concat(title,'_')))
  index=index+1
end
r.ShowConsoleMsg(table.concat(result,'\n')..'\n')
