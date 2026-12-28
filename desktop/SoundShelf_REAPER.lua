-- @description SoundShelf - sync saved audio item references in this project
-- @version 1.0
-- Read-only project access. Start once per project tab. Close tab or stop action to exit.
local r = reaper
local project, original = r.EnumProjects(-1, "")
local dir = (os.getenv("SOUNDSHELF_DATA") or (os.getenv("LOCALAPPDATA") .. "\\SoundShelf")) .. "\\ReaperInbox\\"
local function permission()
  local f = io.open(dir .. "enabled", "r")
  if not f then return nil end
  local stamp = tonumber(f:read("*l"))
  f:close()
  return stamp and math.abs(os.time() - stamp) <= 25
end
local function warn(reason) r.ShowMessageBox(reason, "SoundShelf", 0) end
if not original or original == "" then warn("请先保存 REAPER 工程。") return end
if not permission() then warn("请先打开 SoundShelf 的工程引用功能，再运行本动作。") return end
local function sourcePath(item)
  if r.GetMediaItemInfo_Value(item,"B_MUTE") ~= 0 or
     r.GetMediaItemInfo_Value(item,"D_LENGTH") <= 0 or
     r.GetMediaItemInfo_Value(item,"D_VOL") <= 0 then return end
  local track = r.GetMediaItemTrack(item)
  while track do
    if r.GetMediaTrackInfo_Value(track,"B_MUTE") ~= 0 then return end
    track = r.GetParentTrack(track)
  end
  local take = r.GetActiveTake(item)
  if not take or r.TakeIsMIDI(take) or r.GetMediaItemTakeInfo_Value(take,"D_VOL")==0 then return end
  local src = r.GetMediaItemTake_Source(take)
  while src do
    local parent = r.GetMediaSourceParent(src)
    if not parent or parent==src then break end
    src=parent
  end
  if src then return r.GetMediaSourceFileName(src) end
end
local function publish(name)
  local counts = {}
  for i=0,r.CountMediaItems(project)-1 do
    local p=sourcePath(r.GetMediaItem(project,i))
    if p and #p>0 then counts[p]=(counts[p] or 0)+1 end
  end
  local path=dir .. r.genGuid(""):gsub("[^a-zA-Z0-9]","") .. ".shelf"
  local f=assert(io.open(path..".part","wb"))
  assert(f:write("SS1\t", name, "\n"))
  for p,n in pairs(counts) do assert(f:write(tostring(n),"\t",p,"\n")) end
  assert(f:close())
  assert(os.rename(path..".part",path))
end
local last,dirty,deadline=nil,true,0
local function tick()
  local now=r.time_precise()
  if now>=deadline then
    deadline=now+2
    if not permission() or not r.ValidatePtr(project,"ReaProject*") then return end
    local active,name=r.EnumProjects(-1, "")
    if active==project then
      if name~=original then warn("工程另存为后，请重新运行 SoundShelf 动作。") return end
      local rev=r.GetProjectStateChangeCount(project)
      if r.IsProjectDirty(project)~=0 then dirty=true
      elseif dirty or rev~=last then
        local ok,err=pcall(publish,name)
        if not ok then warn(tostring(err)) return end
        last,dirty=rev,false
      end
    end
  end
  r.defer(tick)
end
tick()
