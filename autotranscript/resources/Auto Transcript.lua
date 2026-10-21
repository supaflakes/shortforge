--[[
  Auto Transcript – sous-titres pour DaVinci Resolve

  Ajoute dans la timeline ouverte les sous-titres préparés par l'application
  Auto Transcript (export « DaVinci Resolve », bouton « Envoyer vers DaVinci
  Resolve »), selon le mode choisi dans l'application :
    - vrais sous-titres : le fichier .srt est placé sur une nouvelle piste de
      sous-titres (style et animation à régler ensuite dans DaVinci) ;
    - titres animés : chaque sous-titre devient un titre Text+ déjà stylé et
      animé, placé au bon moment sur une nouvelle piste vidéo.

  Utilisation : DaVinci Resolve > menu Workspace > Scripts > Auto Transcript.
  Ce fichier est installé et mis à jour automatiquement par Auto Transcript.
]]

local FORMAT_VERSION = 2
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

-- Fichier rangé dans le chutier « Auto Transcript » du Media Pool (importé
-- une seule fois s'il y est déjà).
local function import_into_bin(mediaPool, path, name)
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

local function frame_rate(timeline)
  return tonumber(timeline:GetSetting("timelineFrameRate")) or 25
end

local function start_of(item)
  local ok, start = pcall(function() return item:GetStart() end)
  if ok then
    return tonumber(start)
  end
  return nil
end

-- Éléments présents sur une piste, triés dans l'ordre de la timeline.
local function track_items(timeline, kind, track)
  local ok, list = pcall(function() return timeline:GetItemListInTrack(kind, track) end)
  local items = {}
  for _, item in ipairs((ok and type(list) == "table" and list) or {}) do
    if start_of(item) then
      items[#items + 1] = item
    end
  end
  table.sort(items, function(a, b) return start_of(a) < start_of(b) end)
  return items
end

local function delete_items(timeline, items)
  if #items > 0 then
    pcall(function() timeline:DeleteClips(items, false) end)
  end
end

----------------------------------------------------------------------------
-- Vrais sous-titres : le fichier .srt sur une piste de sous-titres
----------------------------------------------------------------------------

local function manual_steps(data)
  return "Vous pouvez les ajouter à la main : dans le Media Pool, chutier « " .. BIN_NAME
    .. " », faites glisser le fichier « " .. tostring(data.srt)
    .. " » sur la timeline, tout au début (là où commence votre vidéo)."
end

local function add_real_subtitles(project, timeline, data)
  local mediaPool = project:GetMediaPool()
  local clip = import_into_bin(mediaPool, data.dir .. data.srt, data.srt)
  if not clip then
    return nil, "Impossible d'importer le fichier de sous-titres dans le Media Pool :\n" .. data.dir .. data.srt
  end

  local fps = frame_rate(timeline)
  local first = timeline:GetStartFrame()
  -- Où doit tomber le premier sous-titre (la vidéo commence au début de la timeline).
  local expected = first + math.floor(data.cues[1][1] * fps + 0.5)
  local frames = tonumber(clip:GetClipProperty("Frames"))
  log(string.format("Timeline à %s images/s, début à l'image %s ; premier sous-titre attendu à l'image %s ; "
    .. "fichier de sous-titres : %s images.", tostring(fps), tostring(first), tostring(expected), tostring(frames)))

  timeline:AddTrack("subtitle")
  local track = timeline:GetTrackCount("subtitle")
  pcall(function() timeline:SetTrackName("subtitle", track, TRACK_NAME) end)

  -- Place le fichier à partir de l'image « record » et renvoie les sous-titres
  -- obtenus sur la piste. Plusieurs façons de demander, selon la version de Resolve.
  local function place(record)
    local variants = {}
    if frames and frames > 0 then
      variants[#variants + 1] = { mediaPoolItem = clip, startFrame = 0, endFrame = frames,
        trackIndex = track, recordFrame = record }
    end
    variants[#variants + 1] = { mediaPoolItem = clip, trackIndex = track, recordFrame = record }
    for _, info in ipairs(variants) do
      local ok, added = pcall(function() return mediaPool:AppendToTimeline({ info }) end)
      local items = track_items(timeline, "subtitle", track)
      if #items > 0 then
        return items
      end
      if ok and type(added) == "table" and #added > 0 then
        log("Les sous-titres ont été placés sur une autre piste : retirés.")
        delete_items(timeline, added)
        return {}
      end
    end
    return {}
  end

  local items = place(first)
  local got = items[1] and start_of(items[1])
  -- Resolve peut décaler le fichier (selon sa façon de compter le début du
  -- .srt) : on mesure l'écart et on recommence une fois en le corrigeant.
  if got and math.abs(got - expected) > 1 and first - (got - expected) >= 0 then
    log(string.format("Premier sous-titre placé à l'image %d au lieu de %d : nouvel essai corrigé.", got, expected))
    delete_items(timeline, items)
    items = place(first - (got - expected))
    got = items[1] and start_of(items[1])
  end

  if not got or math.abs(got - expected) > 1 then
    delete_items(timeline, items)
    pcall(function() timeline:DeleteTrack("subtitle", track) end)
    if not got then
      return nil, "DaVinci Resolve n'a pas accepté de placer les sous-titres sur la timeline.\n\n" .. manual_steps(data)
    end
    log(string.format("Premier sous-titre toujours placé à l'image %d au lieu de %d.", got, expected))
    return nil, "DaVinci Resolve n'a pas placé les sous-titres au bon moment, ils ont donc été retirés.\n\n"
      .. manual_steps(data)
  end

  if #items ~= #data.cues then
    log(string.format("%d sous-titres sur la piste pour %d préparés.", #items, #data.cues))
  end
  return string.format("%d sous-titres ajoutés sur la piste de sous-titres ST%d (« %s »).\n\n"
    .. "Style (police, taille, couleurs, contour) : cliquez sur un sous-titre, puis Inspector > Track.\n"
    .. "Animation (DaVinci Resolve 20) : Effects > Titles > Animated, faites glisser un effet "
    .. "sur l'en-tête de la piste de sous-titres.", #items, track, TRACK_NAME)
end

----------------------------------------------------------------------------
-- Titres animés : un titre Text+ par sous-titre, sur une piste vidéo
----------------------------------------------------------------------------

local function add_titles(project, timeline, data)
  local mediaPool = project:GetMediaPool()
  local carrier = import_into_bin(mediaPool, data.dir .. data.carrier, data.carrier)
  if not carrier then
    return nil, "Impossible d'importer l'image support dans le Media Pool :\n" .. data.dir .. data.carrier
  end

  local fps = frame_rate(timeline)
  local clipFps = tonumber(carrier:GetClipProperty("FPS")) or fps
  local maxFrames = tonumber(carrier:GetClipProperty("Frames"))
  local first = timeline:GetStartFrame()
  log(string.format("Timeline à %s images/s, début à l'image %s ; image support : %s images à %s images/s.",
    tostring(fps), tostring(first), tostring(maxFrames), tostring(clipFps)))

  timeline:AddTrack("video")
  local track = timeline:GetTrackCount("video")
  pcall(function() timeline:SetTrackName("video", track, TRACK_NAME) end)

  -- Place de chaque sous-titre, en images (sans chevauchement).
  local infos, cueOfInfo = {}, {}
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
    cueOfInfo[#infos] = cue
    previousEnd = e
  end

  local added = mediaPool:AppendToTimeline(infos)
  if type(added) ~= "table" or #added == 0 then
    log("Ajout groupé refusé, ajout un par un.")
    for _, info in ipairs(infos) do
      pcall(function() mediaPool:AppendToTimeline({ info }) end)
    end
  end

  -- Chaque élément de la piste reçoit son titre Text+ (fichier .comp préparé
  -- par l'application). Les éléments sont associés aux sous-titres dans
  -- l'ordre de la timeline, et non par leur image de début : Resolve peut les
  -- placer une image plus tôt ou plus tard que demandé.
  local items = track_items(timeline, "video", track)
  if #items == 0 and type(added) == "table" then
    for _, item in ipairs(added) do
      if start_of(item) then
        items[#items + 1] = item
      end
    end
    table.sort(items, function(a, b) return start_of(a) < start_of(b) end)
  end
  if #items ~= #infos then
    log(string.format("Éléments placés : %d sur %d.", #items, #infos))
  end

  local done, failed, firstError = 0, 0, nil
  local j = 1
  for index, item in ipairs(items) do
    if #items ~= #infos then
      -- Un élément manque : on prend le sous-titre prévu le plus près.
      local start = start_of(item)
      while infos[j + 1] and math.abs(infos[j + 1].recordFrame - start) < math.abs(infos[j].recordFrame - start) do
        j = j + 1
      end
    end
    local cue = cueOfInfo[j]
    j = j + 1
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

  if #data.cues == 0 then
    dialog("Aucun sous-titre à importer : la transcription est vide.", { "OK" })
    return
  end
  local titles = data.mode == "titles"
  local question = string.format(
    "Ajouter %d sous-titres de « %s » (préparés le %s) à la timeline « %s » ?\n\n"
      .. "Ils seront placés sur une nouvelle piste %s, à partir du début de la timeline.",
    #data.cues, tostring(data.source), tostring(data.created), tostring(timeline:GetName()),
    titles and "vidéo (titres animés)" or "de sous-titres")
  if dialog(question, { "Ajouter", "Annuler" }) ~= 1 then
    return
  end

  local ok, message, failure = pcall(titles and add_titles or add_real_subtitles, project, timeline, data)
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
