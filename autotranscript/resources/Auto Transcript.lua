--[[
  Auto Transcript – sous-titres animés pour DaVinci Resolve

  Ajoute dans la timeline ouverte les sous-titres préparés par l'application
  Auto Transcript (export « DaVinci Resolve », bouton « Envoyer vers DaVinci
  Resolve »). Chaque sous-titre devient un titre Text+ déjà stylé et animé,
  placé au bon moment sur une nouvelle piste vidéo.

  Utilisation : DaVinci Resolve > menu Workspace > Scripts > Auto Transcript.
  Ce fichier est installé et mis à jour automatiquement par Auto Transcript.
]]

local FORMAT_VERSION = 1
local DATA_FILE = "sous-titres.lua"
local TRACK_NAME = "Sous-titres (Auto Transcript)"
local BIN_NAME = "Auto Transcript"

local function log(message)
  print("[Auto Transcript] " .. tostring(message))
end

local function getenv(name)
  if os and os.getenv then
    return os.getenv(name)
  end
  return nil
end

-- Dossiers où l'application dépose les sous-titres (Windows, Mac, Linux).
local function candidate_dirs()
  local dirs = {}
  local appdata = getenv("APPDATA")
  if appdata and appdata ~= "" then
    dirs[#dirs + 1] = appdata .. "\\Auto Transcript\\davinci\\"
  end
  local home = getenv("HOME")
  if home and home ~= "" then
    dirs[#dirs + 1] = home .. "/Library/Application Support/Auto Transcript/davinci/"
    dirs[#dirs + 1] = home .. "/.local/share/auto-transcript/davinci/"
  end
  return dirs
end

-- Lit la liste des sous-titres. Le fichier est exécuté sans aucun accès au
-- système (environnement vide) : il ne peut que décrire des données.
local function load_data()
  for _, dir in ipairs(candidate_dirs()) do
    local chunk = loadfile(dir .. DATA_FILE)
    if chunk then
      if setfenv then
        setfenv(chunk, {})
      end
      local ok, data = pcall(chunk)
      if ok and type(data) == "table" and type(data.cues) == "table" then
        return data
      end
      return nil, "Le fichier de sous-titres est illisible.\nRenvoyez-le depuis Auto Transcript."
    end
  end
  return nil, "Aucun sous-titre à importer.\n\nDans Auto Transcript, choisissez l'export "
    .. "« DaVinci Resolve », puis cliquez sur « Envoyer vers DaVinci Resolve »."
end

-- Petite fenêtre avec un message et des boutons. Renvoie le numéro du bouton
-- cliqué (nil si la fenêtre est fermée). Sans fenêtre possible : message dans
-- la console et on continue.
local function dialog(text, buttons)
  local ok, choice = pcall(function()
    local ui = (fu or fusion).UIManager
    local disp = bmd.UIDispatcher(ui)
    local row = {}
    for i, label in ipairs(buttons) do
      row[#row + 1] = ui:Button({ ID = "Button" .. i, Text = label })
    end
    local win = disp:AddWindow({
      ID = "AutoTranscript",
      WindowTitle = "Auto Transcript",
      Geometry = { 400, 300, 520, 230 },
    }, ui:VGroup({
      ui:Label({ ID = "Message", Text = text, WordWrap = true }),
      ui:HGroup(row),
    }))
    local clicked = nil
    for i = 1, #buttons do
      win.On["Button" .. i].Clicked = function()
        clicked = i
        disp:ExitLoop()
      end
    end
    win.On.AutoTranscript.Close = function()
      disp:ExitLoop()
    end
    win:Show()
    disp:RunLoop()
    win:Hide()
    return clicked
  end)
  if ok then
    return choice
  end
  log(text)
  return 1
end

-- Un élément renvoyé par AppendToTimeline peut être « mort » si Resolve n'a
-- pas pu le placer : ses fonctions ne renvoient alors rien.
local function is_live(item)
  if item == nil then
    return false
  end
  local ok, start = pcall(function() return item:GetStart() end)
  return ok and start ~= nil
end

-- Image transparente qui sert de support aux titres, rangée dans le
-- chutier « Auto Transcript » du Media Pool.
local function get_carrier(mediaPool, path, name)
  local root = mediaPool:GetRootFolder()
  local bin = nil
  for _, folder in ipairs(root:GetSubFolderList() or {}) do
    if folder:GetName() == BIN_NAME then
      bin = folder
    end
  end
  if not bin then
    bin = mediaPool:AddSubFolder(root, BIN_NAME)
  end
  for _, clip in ipairs((bin and bin:GetClipList()) or {}) do
    if clip:GetName() == name then
      return clip
    end
  end
  local previous = mediaPool:GetCurrentFolder()
  if bin then
    mediaPool:SetCurrentFolder(bin)
  end
  local imported = mediaPool:ImportMedia({ path })
  if previous then
    mediaPool:SetCurrentFolder(previous)
  end
  return imported and imported[1]
end

local function add_subtitles(project, timeline, data)
  local mediaPool = project:GetMediaPool()
  local carrier = get_carrier(mediaPool, data.dir .. data.carrier, data.carrier)
  if not carrier then
    return nil, "Impossible d'importer l'image support dans le Media Pool :\n" .. data.dir .. data.carrier
  end

  local fps = tonumber(timeline:GetSetting("timelineFrameRate")) or 25
  local clipFps = tonumber(carrier:GetClipProperty("FPS")) or fps
  local maxFrames = tonumber(carrier:GetClipProperty("Frames"))
  local first = timeline:GetStartFrame()
  log(string.format("Timeline à %s images/s, début à l'image %s ; image support : %s images à %s images/s.",
    tostring(fps), tostring(first), tostring(maxFrames), tostring(clipFps)))

  timeline:AddTrack("video")
  local track = timeline:GetTrackCount("video")
  pcall(function() timeline:SetTrackName("video", track, TRACK_NAME) end)

  -- Place de chaque sous-titre, en images (sans chevauchement).
  local infos, cueAtFrame = {}, {}
  local previousEnd = -1
  for _, cue in ipairs(data.cues) do
    local s = math.floor(cue[1] * fps + 0.5)
    local e = math.floor(cue[2] * fps + 0.5)
    if s < previousEnd then
      s = previousEnd
    end
    if e <= s then
      e = s + 1
    end
    local length = math.max(1, math.floor((e - s) / fps * clipFps + 0.5))
    if maxFrames and maxFrames > 1 and length > maxFrames then
      length = maxFrames
      e = s + math.max(1, math.floor(length / clipFps * fps + 0.5))
    end
    infos[#infos + 1] = {
      mediaPoolItem = carrier,
      mediaType = 1,
      startFrame = 0,
      endFrame = length,
      recordFrame = first + s,
      trackIndex = track,
    }
    cueAtFrame[first + s] = cue
    previousEnd = e
  end

  local items = mediaPool:AppendToTimeline(infos)
  if type(items) ~= "table" or #items == 0 then
    log("Ajout groupé refusé, ajout un par un.")
    items = {}
    for _, info in ipairs(infos) do
      local added = mediaPool:AppendToTimeline({ info })
      if type(added) == "table" and added[1] then
        items[#items + 1] = added[1]
      end
    end
  end

  -- Chaque élément reçoit son titre Text+ (fichier .comp préparé par l'application).
  local done, failed, firstError = 0, 0, nil
  for index, item in ipairs(items) do
    if is_live(item) then
      local cue = cueAtFrame[item:GetStart()]
      if cue then
        local ok, comp = pcall(function() return item:ImportFusionComp(data.dir .. cue[3]) end)
        if ok and comp then
          done = done + 1
          pcall(function() item:SetClipColor("Yellow") end)
        else
          failed = failed + 1
          firstError = firstError or tostring(comp)
        end
      end
    end
    if index % 25 == 0 then
      log(string.format("%d / %d sous-titres…", index, #infos))
    end
  end

  if done == 0 then
    pcall(function() timeline:DeleteTrack("video", track) end)
    return nil, "Les sous-titres n'ont pas pu être créés.\n"
      .. string.format("Éléments placés : %d sur %d. Erreur : %s", #items, #infos, tostring(firstError))
      .. "\n\nOuvrez Workspace > Console pour le détail et envoyez-le au développeur."
  end

  local message = string.format("%d sous-titres ajoutés sur la piste V%d (« %s »).", done, track, TRACK_NAME)
  local missing = #infos - done
  if missing > 0 then
    message = message .. string.format("\n\nAttention : %d sous-titres n'ont pas pu être ajoutés "
      .. "(détail dans Workspace > Console).", missing)
    log(string.format("Placés : %d, titres créés : %d, échecs : %d, première erreur : %s",
      #items, done, failed, tostring(firstError)))
  end
  return message
end

local function main()
  local app = resolve or (Resolve and Resolve())
  if not app then
    log("DaVinci Resolve est introuvable.")
    return
  end
  pcall(function() log("DaVinci Resolve " .. tostring(app:GetVersionString())) end)
  local project = app:GetProjectManager():GetCurrentProject()
  local timeline = project and project:GetCurrentTimeline()
  if not timeline then
    dialog("Ouvrez d'abord la timeline de votre vidéo, puis relancez Auto Transcript.", { "OK" })
    return
  end

  local data, err = load_data()
  if not data then
    dialog(err, { "OK" })
    return
  end
  if data.version ~= FORMAT_VERSION then
    dialog("Ce script et l'application Auto Transcript n'ont pas la même version.\n"
      .. "Relancez Auto Transcript pour mettre le script à jour.", { "OK" })
    return
  end

  local question = string.format(
    "Ajouter %d sous-titres de « %s » (préparés le %s) à la timeline « %s » ?\n\n"
      .. "Ils seront placés sur une nouvelle piste vidéo, à partir du début de la timeline.",
    #data.cues, tostring(data.source), tostring(data.created), tostring(timeline:GetName()))
  if dialog(question, { "Ajouter", "Annuler" }) ~= 1 then
    return
  end

  local ok, message, failure = pcall(add_subtitles, project, timeline, data)
  if not ok then
    log(message)
    dialog("Une erreur s'est produite :\n" .. tostring(message), { "OK" })
  elseif not message then
    log(failure)
    dialog(failure, { "OK" })
  else
    log(message)
    dialog(message, { "OK" })
  end
end

main()
