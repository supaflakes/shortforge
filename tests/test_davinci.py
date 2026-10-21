"""Tests de l'export DaVinci Resolve.

Le script Lua est exécuté avec LuaJIT (le même moteur que DaVinci Resolve),
face à une imitation de l'interface de programmation de Resolve.
"""

from pathlib import Path

import pytest

from autotranscript import davinci
from autotranscript.exporters import ExportOptions
from autotranscript.fonts import text_width
from autotranscript.transcript import Transcript, Word

lupa = pytest.importorskip("lupa.luajit21")

FUSION_CONSTRUCTORS = """
local function identity(t) return t end
for _, name in ipairs({"Composition", "TextPlus", "Input", "BezierSpline", "MediaOut", "OperatorInfo"}) do
  _G[name] = identity
end
function ordered() return identity end
"""


def make_transcript():
    words = []
    for i, token in enumerate("bonjour à tous et bienvenue anticonstitutionnellement".split()):
        words.append(Word(i * 0.5, i * 0.5 + 0.45, token))
    return Transcript("Mon « interview ».mp4", "fr", 3.0, "Test", words)


def test_cues_never_exceed_screen_width():
    style = davinci.DavinciStyle(size=0.1)
    cues = davinci.davinci_cues(make_transcript(), ExportOptions(format="srt", words_per_subtitle=4, uppercase=True), style)
    for cue in cues:
        if " " in cue.text:  # un mot seul trop long ne peut pas être coupé
            assert text_width(cue.text) * style.size <= style.usable_width
    assert "ANTICONSTITUTIONNELLEMENT" in [c.text for c in cues]


def test_comp_file_is_valid_and_contains_style():
    style = davinci.DavinciStyle(color="#FFD400", outline_color="#000000")
    text = davinci.comp_file('Il a dit "oui" \\ non', style)
    lua = lupa.LuaRuntime()
    lua.execute(FUSION_CONSTRUCTORS)
    comp = lua.execute("return " + text)
    tool = comp["Tools"]["AutoTranscriptTexte"]["Inputs"]
    assert tool["StyledText"]["Value"] == 'Il a dit "oui" \\ non'
    assert tool["Font"]["Value"] == "Open Sans" and tool["Style"]["Value"] == "Bold"
    assert abs(tool["Green1"]["Value"] - 212 / 255) < 1e-6
    keys = comp["Tools"]["AutoTranscriptTaille"]["KeyFrames"]
    assert [keys[f][1] for f in (0, 2, 4)] == pytest.approx([0.044, 0.0864, 0.08])
    assert comp["Tools"]["MediaOut1"]["Inputs"]["Input"]["SourceOp"] == "AutoTranscriptTexte"


MOCK_RESOLVE = """
calls = { appended = {}, comps = {}, tracks = 2, deleted = false, imported = 0 }
local function Item(info)
  local item = {}
  function item:GetStart() return info.recordFrame end
  function item:ImportFusionComp(path)
    local f = loadfile(path)  -- vérifie que le fichier existe
    if not f then return nil end
    table.insert(calls.comps, path)
    return {}
  end
  function item:SetClipColor() return true end
  return item
end
local carrierItem = {
  GetName = function() return "fond-transparent.png" end,
  GetClipProperty = function(_, key) return ({ FPS = "30", Frames = "150" })[key] end,
}
local bin = { GetName = function() return "Auto Transcript" end, GetClipList = function() return {} end }
local root = { GetSubFolderList = function() return {} end }
local mediaPool = {
  GetRootFolder = function() return root end,
  AddSubFolder = function() return bin end,
  GetCurrentFolder = function() return root end,
  SetCurrentFolder = function() return true end,
  ImportMedia = function(_, paths) calls.imported = calls.imported + 1; calls.carrier = paths[1]; return { carrierItem } end,
  AppendToTimeline = function(_, infos)
    local items = {}
    for _, info in ipairs(infos) do
      table.insert(calls.appended, info)
      table.insert(items, Item(info))
    end
    return items
  end,
}
local timeline = {
  GetName = function() return "Timeline 1" end,
  GetSetting = function(_, key) if key == "timelineFrameRate" then return "30" end end,
  GetStartFrame = function() return 108000 end,
  AddTrack = function() calls.tracks = calls.tracks + 1; return true end,
  GetTrackCount = function() return calls.tracks end,
  SetTrackName = function(_, _, _, name) calls.trackName = name; return true end,
  DeleteTrack = function() calls.deleted = true; return true end,
}
local project = {
  GetMediaPool = function() return mediaPool end,
  GetCurrentTimeline = function() return timeline end,
}
resolve = { GetProjectManager = function() return { GetCurrentProject = function() return project end } end }
"""


def test_resolve_script_places_every_subtitle(tmp_path: Path):
    # Dossier d'échange tel que le script le cherche sous Linux (~/.local/share/…).
    folder = tmp_path / ".local" / "share" / "auto-transcript" / "davinci"
    folder.mkdir(parents=True)
    style = davinci.DavinciStyle()
    options = ExportOptions(format="srt", words_per_subtitle=3)
    summary = davinci.send(make_transcript(), options, style, folder=folder)
    assert summary["count"] >= 2

    lua = lupa.LuaRuntime()
    lua.execute(MOCK_RESOLVE)
    lua.execute('os = { getenv = function(name) if name == "HOME" then return %s end end }'
                % davinci.lua_string(str(tmp_path)))
    lua.execute(davinci.SCRIPT_SOURCE.read_text(encoding="utf-8"))
    calls = lua.globals().calls
    appended = list(calls.appended.values())
    assert len(appended) == summary["count"]
    assert len(list(calls.comps.values())) == summary["count"]
    assert calls.trackName == "Sous-titres (Auto Transcript)"
    assert not calls.deleted and calls.imported == 1
    # Premier sous-titre à 0 s → image 108000 (début de la timeline à 01:00:00:00).
    first = appended[0]
    assert first.recordFrame == 108000 and first.trackIndex == 3 and first.startFrame == 0
    # Pas de chevauchement entre deux sous-titres.
    for a, b in zip(appended, appended[1:]):
        assert a.recordFrame + a.endFrame <= b.recordFrame


def test_script_installation(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AUTOTRANSCRIPT_RESOLVE_SCRIPTS_DIR", str(tmp_path / "Utility"))
    status = davinci.install_script()
    assert status["installed"] and (tmp_path / "Utility" / "Auto Transcript.lua").exists()


def test_transparent_png_header():
    png = davinci.transparent_png(4, 2)
    assert png.startswith(b"\x89PNG\r\n\x1a\n") and b"IHDR" in png and png.endswith(b"IEND\xaeB`\x82")


def _run_script(tmp_path: Path, patch: str = ""):
    folder = tmp_path / ".local" / "share" / "auto-transcript" / "davinci"
    folder.mkdir(parents=True)
    summary = davinci.send(make_transcript(), ExportOptions(format="srt"), davinci.DavinciStyle(), folder=folder)
    lua = lupa.LuaRuntime()
    lua.execute(MOCK_RESOLVE)
    lua.execute('os = { getenv = function(name) if name == "HOME" then return %s end end }'
                % davinci.lua_string(str(tmp_path)))
    lua.execute(patch)
    printed = []
    lua.globals().print = lambda *args: printed.append(" ".join(str(a) for a in args))
    lua.execute(davinci.SCRIPT_SOURCE.read_text(encoding="utf-8"))
    return lua.globals().calls, summary, "\n".join(printed)


def test_script_removes_track_when_titles_cannot_be_created(tmp_path: Path):
    # Imitation d'un Resolve qui refuse ImportFusionComp.
    calls, _, printed = _run_script(tmp_path, """
local append = nil
""")
    assert not calls.deleted  # cas normal d'abord

    calls, _, printed = _run_script(tmp_path / "b", """
local realAppend = resolve:GetProjectManager():GetCurrentProject():GetMediaPool().AppendToTimeline
resolve:GetProjectManager():GetCurrentProject():GetMediaPool().AppendToTimeline = function(self, infos)
  local items = realAppend(self, infos)
  for _, item in ipairs(items) do item.ImportFusionComp = function() return nil end end
  return items
end
""")
    assert calls.deleted
    assert "n'ont pas pu être créés" in printed


def test_script_falls_back_to_one_by_one_append(tmp_path: Path):
    calls, summary, printed = _run_script(tmp_path, """
local pool = resolve:GetProjectManager():GetCurrentProject():GetMediaPool()
local realAppend = pool.AppendToTimeline
pool.AppendToTimeline = function(self, infos)
  if #infos > 1 then return nil end
  return realAppend(self, infos)
end
""")
    assert len(list(calls.comps.values())) == summary["count"]
    assert "un par un" in printed


def test_single_long_word_is_shrunk_to_fit():
    style = davinci.DavinciStyle(size=0.12)
    assert davinci.fitted_size("OK", style) == 0.12
    size = davinci.fitted_size("ANTICONSTITUTIONNELLEMENT", style)
    assert size < 0.12
    assert text_width("ANTICONSTITUTIONNELLEMENT") * size == pytest.approx(style.usable_width)
