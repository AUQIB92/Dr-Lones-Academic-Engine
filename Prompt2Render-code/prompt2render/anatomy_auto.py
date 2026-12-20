"""Context-aware /anatomy figures for shortforge Shorts and long-form sections.

Instead of one fixed station line, every video gets a figure designed for its own content:

  1. context   what the video says: title, beats (time + narration), aspect (9:16 Short or 16:9 section)
  2. design    LLM brief: the real physical object that best explains THIS idea (a bench of capacitor
               cups for DRAM, a sorting rack for bubble sort, a lock-and-key bench for TLS...), its parts,
               what moves on every beat, the readout text and a palette, plus a station-line fallback
  3. figure    LLM writes a build module against the anatomy iso kit (kit.md + the DRAM figure as the
               worked example). It must define window.__at(t), a deterministic pose for time t.
  4. gates     node build runs; headless Chrome poses every beat with no page error; stills are not
               blank, change between beats, and a vision pass checks for overlaps / clipping / empty
               frames. Failures go back to the LLM (3 tries).
  5. fallback  any failure -> the machine engine's station line (layout + kinds from the brief),
               sized for the aspect, driven by the same beat clock. Never blocks a build.

Everything is cached in <work>/ by a hash of the context. A hand-written <work>/figure.mjs wins
(edit the generated one, keep it, and the next build renders it as is).

    plate(ctx, work, out_mp4)          -> mp4 at the aspect's size, ctx["dur"] (+ tail) long
    context_from_short(spec)           -> ctx for a shortforge spec (9:16, 6 s brand tail)
    context_from_sentences(...)        -> ctx for a long-form section (16:9)
Env: P2R_ANATOMY_DYNAMIC=0 turns it off, P2R_ANATOMY_MODEL picks the model (else P2R_SCENE_MODEL).
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

VERSION = "anatomy-auto-1"
HERE = Path(__file__).resolve().parent
FRAMES = HERE / "machine" / "frames.mjs"
STATION = HERE / "machine" / "station_line.mjs"
EXAMPLE = HERE.parent / "shortforge" / "anatomy" / "dram" / "build.mjs"
FPS = 30
KINDS = ("cabinet", "lens", "chamber", "sieve", "vault", "press", "tray")
LAYOUTS = ("line", "loop", "stack", "hub")
# where the figure may draw, per aspect (the rest is covered by the overlay panel / captions)
ASPECT = {
    "9:16": {"w": 1080, "h": 1920, "fig": [30, 330, 1050, 1250], "readout": 226, "sub": 286, "font": 44},
    "16:9": {"w": 1920, "h": 1080, "fig": [120, 150, 1800, 1000], "readout": 40, "sub": 98, "font": 40},
}


def enabled() -> bool:
    return os.environ.get("P2R_ANATOMY_DYNAMIC", "1") not in ("0", "off", "false")


def kit_dir() -> Path:
    return Path(os.environ.get("P2R_MACHINE_KIT", Path.home() / ".claude/skills/anatomy"))


def _sha(*parts) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(json.dumps(p, sort_keys=True, default=str).encode())
    return h.hexdigest()[:16]


def _say(msg: str) -> None:
    print("  anatomy: " + msg, flush=True)


# ------------------------------------------------------------- context ------

def context_from_short(spec: dict, tail: float = 6.0) -> dict:
    sc = spec.get("scene", {}).get("anatomy")
    hint = sc.get("hint", "") if isinstance(sc, dict) else ""
    beats = [{"t0": s["t0"], "t1": s["t1"], "tag": s.get("tag", ""), "title": s.get("title", ""),
              "say": s.get("say") or s.get("text", ""), "text": s.get("text", ""),
              "color": s.get("color", "")} for s in spec["stages"]]
    return {"kind": "short", "aspect": "9:16", "title": spec.get("title") or (beats[0]["title"] if beats else spec["id"]),
            "series": spec.get("series", ""), "hint": hint, "beats": beats,
            "dur": float(spec["duration"]), "tail": tail, "quiz": (spec.get("quiz") or {}).get("q", "")}


def context_from_sentences(title: str, sents: list[dict], dur: float, hint: str = "") -> dict:
    beats = []
    for i, s in enumerate(sents):
        t0 = float(s.get("start", 0.0))
        t1 = float(sents[i + 1].get("start", dur)) if i + 1 < len(sents) else dur
        beats.append({"t0": round(t0, 2), "t1": round(t1, 2), "tag": "", "title": "", "say": s.get("text", ""), "text": ""})
    return {"kind": "section", "aspect": "16:9", "title": title, "series": "", "hint": hint, "beats": beats,
            "dur": float(dur), "tail": 0.0, "quiz": ""}


# -------------------------------------------------------------- design ------

DESIGN = """You are the art director of an explainer video drawn as ONE crafted isometric figure
(the /anatomy style: a real physical object built from many small precise solid parts, calm eased
motion, a live readout line above it). Design the figure for THIS video. The object must be a
physical metaphor that fits the idea itself, not a generic conveyor:
  - DRAM refresh -> a bench of glass capacitor cups with a gantry and sense dials
  - bubble sort  -> a rack of weighted bars swapped by a pick-and-place arm
  - TLS          -> a two-sided lock bench with key blanks and a padlock press
  - hash table   -> a cabinet of numbered drawers fed by a hashing funnel
  - CPU pipeline -> a 5-station stamping line; recursion -> nested trays on a lift
Only use a plain station line when the idea really is a one-way pipeline.

Video ({kind}, {aspect}): {title}
{series}{hint}
Beats (seconds: narration):
{beats}

Return JSON:
{{"idea": "<the one thing a viewer must understand>",
 "object": "<the physical object, 1 sentence>",
 "why": "<why this object teaches the idea>",
 "parts": [{{"name": "...", "role": "what it stands for", "looks_like": "shape, size, material tone"}}],
 "beats": [{{"t0": <s>, "t1": <s>, "motion": "what moves and how (eased)", "readout": "<= 30 chars, big line",
            "sub": "<= 52 chars, small line", "focus": "part name in focus"}}],
 "accent": "#rrggbb", "palette": ["#rrggbb", "..."],
 "station": {{"layout": "line|loop|stack|hub", "stations": [{{"kind": "cabinet|lens|chamber|sieve|vault|press|tray",
             "name": "<=10 chars", "engrave": "<=8 chars", "beat": <beat index where it activates>}}]}}}}
Rules: one entry in "beats" per input beat, same times; 4-12 parts; numbers and values only from the
narration; "station" is a fallback with 2-7 stations (stack <= 5, loop/hub >= 3), beat indices increasing."""


def _llm(prompt: str, max_tokens: int, json_object: bool = False, image: str | None = None, label: str = "anatomy") -> str:
    from . import cfg, llm
    cfg.load_env()                               # shortforge calls in without the CLI having loaded .env
    env = "P2R_ANATOMY_MODEL" if os.environ.get("P2R_ANATOMY_MODEL") else "P2R_SCENE_MODEL"
    return llm.complete(prompt, max_tokens=max_tokens, model_env=env, json_object=json_object,
                        image_base64=image, label=label)


def _json(raw: str) -> dict:
    return json.loads(raw[raw.find("{"): raw.rfind("}") + 1])


def check_brief(b: dict, ctx: dict) -> dict:
    nb = len(ctx["beats"])
    if len(b.get("beats", [])) != nb:
        raise ValueError(f"need exactly {nb} beats, got {len(b.get('beats', []))}")
    for i, (x, src) in enumerate(zip(b["beats"], ctx["beats"])):
        x["t0"], x["t1"] = src["t0"], src["t1"]
        x["readout"] = str(x.get("readout", ""))[:34]
        x["sub"] = str(x.get("sub", ""))[:60]
    st = b.get("station") or {}
    lay = st.get("layout") if st.get("layout") in LAYOUTS else "line"
    stations = [s for s in st.get("stations", []) if isinstance(s, dict)][:7]
    for s in stations:
        s["kind"] = s.get("kind") if s.get("kind") in KINDS else "chamber"
        s["name"] = str(s.get("name", s["kind"]))[:10]
        s["engrave"] = str(s.get("engrave", "") or "")[:8]
        s["beat"] = min(nb - 1, max(0, int(s.get("beat", 0))))
    if len(stations) < 2:
        raise ValueError("station fallback needs 2-7 stations")
    if lay == "stack" and len(stations) > 5:
        lay = "line"
    if lay in ("loop", "hub") and len(stations) < 3:
        lay = "line"
    b["station"] = {"layout": lay, "stations": stations}
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(b.get("accent", ""))):
        b["accent"] = "#3d8bff"
    b["palette"] = [c for c in b.get("palette", []) if re.fullmatch(r"#[0-9a-fA-F]{6}", str(c))][:7] or [b["accent"]]
    return b


def design(ctx: dict, work: Path) -> dict:
    hand = work / "brief.json"
    beats = "\n".join(f"{i}. [{b['t0']:.1f}-{b['t1']:.1f}] {b['tag'] + ': ' if b['tag'] else ''}{b['say']}"
                      for i, b in enumerate(ctx["beats"]))
    prompt = DESIGN.format(kind=ctx["kind"], aspect=ctx["aspect"], title=ctx["title"], beats=beats,
                           series=f"Series: {ctx['series']}\n" if ctx["series"] else "",
                           hint=f"Director's note: {ctx['hint']}\n" if ctx["hint"] else "")
    key = _sha(VERSION, prompt)
    if hand.exists():
        old = json.loads(hand.read_text())
        if old.get("_key") in (key, "hand"):
            return old
    err = ""
    for _ in range(3):
        try:
            b = check_brief(_json(_llm(prompt + err, 4000, json_object=True, label="anatomy-design")), ctx)
            break
        except (ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
            err = f"\n\nYour previous answer was rejected: {exc}. Fix it."
    else:
        raise RuntimeError("no valid anatomy brief" + err)
    b["_key"] = key
    work.mkdir(parents=True, exist_ok=True)
    hand.write_text(json.dumps(b, indent=1, ensure_ascii=False))
    _say(f"design: {b.get('object', '')[:90]}")
    return b


# -------------------------------------------------------------- figure ------

CODE = """Write the build module for this isometric /anatomy figure. It is a Node ES module run as
`node figure.mjs <out.html>`; it writes ONE self-contained HTML page.

CONTRACT (the build is rejected otherwise):
- Load the kit exactly like this:
    const KIT = process.env.ANATOMY_KIT;
    const k = await import(KIT + "/kit/iso-kit.mjs");
    const {{ kitScript }} = await import(KIT + "/scripts/inline-kit.mjs");
  and write the page with writeFileSync(process.argv[2], html).
- Page is exactly {w}x{h} px, background #04060b, overflow hidden, dark theme (class "iso", data-theme="dark").
- The figure (the <svg>) sits inside the box x {fx0}..{fx1}, y {fy0}..{fy1} px; nothing important outside it.
- Two text lines: #readout (top {ro}px, ~{font}px bold mono, centred) and #sub (top {sb}px, ~26px, muted),
  set from the beat table on every frame.
- window.__at(t) (t in seconds, 0..{end}) must pose the EXACT frame for t: deterministic, no Date, no
  requestAnimationFrame loops, no Math.random (use a seeded generator), simulate from 0 if state is needed
  (see the DRAM example). Call window.__at(0) at the end of the page script.
- Every beat must look different from the one before (the part in focus moves, lights, fills, swaps...).
- Text in the figure: short engraved labels only (kit faceTextSvg), never overlapping parts or each other.
- Follow the kit rules (painter's order back to front, four-tone shading, ss() easing) as in kit.md.
- Escape "</script" inside the inlined script as the example does.

FIGURE BRIEF:
{brief}

BEAT TABLE (t0, t1, readout, sub):
{table}

KIT REFERENCE (kit.md):
{kitmd}

WORKED EXAMPLE (a DRAM bench, 1080x1920 Short; copy its structure, not its object):
```js
{example}
```
Answer with the complete module in ONE ```js fenced block and nothing else."""


def _code_prompt(ctx: dict, brief: dict) -> str:
    a = ASPECT[ctx["aspect"]]
    fx0, fy0, fx1, fy1 = a["fig"]
    table = "\n".join(f"{b['t0']}, {b['t1']}, {b['readout']!r}, {b['sub']!r}" for b in brief["beats"])
    slim = {k: v for k, v in brief.items() if k not in ("station", "_key")}
    return CODE.format(w=a["w"], h=a["h"], fx0=fx0, fx1=fx1, fy0=fy0, fy1=fy1, ro=a["readout"], sb=a["sub"], font=a["font"],
                       end=ctx["dur"] + ctx["tail"], brief=json.dumps(slim, indent=1, ensure_ascii=False), table=table,
                       kitmd=(kit_dir() / "references" / "kit.md").read_text(), example=EXAMPLE.read_text())


def _node(*args, timeout=300, env=None) -> str:
    r = subprocess.run(["node", *map(str, args)], capture_output=True, text=True, timeout=timeout,
                       env=dict(os.environ, ANATOMY_KIT=str(kit_dir()), **(env or {})))
    if r.returncode:
        raise RuntimeError((r.stderr or r.stdout).strip()[-1500:])
    return r.stdout


def _enforce(ctx: dict, page: Path) -> None:
    """Layout is not left to the model: the figure svg is fitted (aspect kept) into the safe box and the
    two text lines are kept inside the frame, whatever sizes the generated page used."""
    a = ASPECT[ctx["aspect"]]
    fx0, fy0, fx1, fy1 = a["fig"]
    css = f"""<style id="p2r-fit">
html,body{{margin:0!important;width:{a['w']}px!important;height:{a['h']}px!important;overflow:hidden!important}}
svg.iso-svg{{position:fixed!important;left:{fx0}px!important;top:{fy0}px!important;width:{fx1 - fx0}px!important;
 height:{fy1 - fy0}px!important;max-width:none!important;max-height:none!important;z-index:2;transform-origin:50% 55%}}
body{{background:#03050a!important}}
#p2r-bg{{position:fixed;left:0;top:0;width:{a['w']}px;height:{a['h']}px;z-index:0;pointer-events:none}}
#p2r-fx{{position:fixed;left:0;top:0;width:{a['w']}px;height:{a['h']}px;z-index:3;pointer-events:none;mix-blend-mode:screen}}
#readout,#sub{{position:fixed!important;left:40px!important;right:40px!important;width:auto!important;text-align:center!important;
 white-space:normal!important;overflow-wrap:anywhere;z-index:9}}
#readout{{top:{a['readout']}px!important;font-size:{a['font']}px!important;line-height:1.15}}
#sub{{top:{a['sub'] + 8}px!important;font-size:26px!important}}
</style>"""
    times = [round((b["t0"] + b["t1"]) / 2, 2) for b in ctx["beats"]] + [0]
    js = f"""<script id="p2r-fitjs">
(()=>{{const fit=()=>{{const svg=document.querySelector("svg.iso-svg")||document.querySelector("svg");
 if(!svg||!window.__at||window.__p2rFit)return;window.__p2rFit=1;svg.classList.add("iso-svg");
 let x0=1e9,y0=1e9,x1=-1e9,y1=-1e9;for(const t of {json.dumps(times)}){{window.__at(t);
  for(const g of svg.children){{if(!g.getBBox)continue;let b;try{{b=g.getBBox()}}catch(e){{continue}}
   if(!b.width&&!b.height)continue;x0=Math.min(x0,b.x);y0=Math.min(y0,b.y);x1=Math.max(x1,b.x+b.width);y1=Math.max(y1,b.y+b.height);}}}}
 if(x1>x0){{const p=0.04*Math.max(x1-x0,y1-y0);svg.setAttribute("viewBox",[x0-p,y0-p,x1-x0+2*p,y1-y0+2*p].join(" "));
  svg.setAttribute("preserveAspectRatio","xMidYMid meet");svg.removeAttribute("width");svg.removeAttribute("height");}}
 window.__at(0);}};
 const at0=window.__at;if(at0)fit();else addEventListener("load",fit);
 const iv=setInterval(()=>{{if(window.__at){{fit();clearInterval(iv);}}}},20);}})();
</script>"""
    js += _cinema(ctx)
    html = page.read_text()
    html = re.sub(r'<style id="p2r-fit">.*?</style>', "", html, flags=re.S)
    html = re.sub(r'<script id="p2r-cinema">.*?</script>', "", html, flags=re.S)
    html = re.sub(r'<script id="p2r-fitjs">.*?</script>', "", html, flags=re.S)
    html = html.replace("</head>", css + "</head>", 1) if "</head>" in html else css + html
    i = html.rfind("</body>")                   # the last one: inlined scripts can contain the string too
    page.write_text(html[:i] + js + html[i:] if i >= 0 else html + js)


STAGE_HEX = {"red": "#ff4d5e", "blue": "#4db8ff", "green": "#39ffa0", "amber": "#ffa21a", "violet": "#b58cff",
             "white": "#cfe3ff", "cyan": "#38d9ff"}
CYCLE = ["#4db8ff", "#b58cff", "#39ffa0", "#ffa21a", "#ff4d5e", "#38d9ff"]


def _cinema(ctx: dict) -> str:
    """The thumbnail look on every frame, deterministic in t: stage-coloured parts + bloom, a drifting aurora
    with bokeh and dust behind, a light sweep and a pulse on every beat change, a slow camera push."""
    a = ASPECT[ctx["aspect"]]
    beats = [[b["t0"], STAGE_HEX.get(b.get("color", ""), CYCLE[i % len(CYCLE)])] for i, b in enumerate(ctx["beats"])]
    return f"""<script id="p2r-cinema">
(()=>{{const W={a['w']},H={a['h']},B={json.dumps(beats)},END={ctx['dur'] + ctx['tail']};
const hex=c=>[1,3,5].map(i=>parseInt(c.slice(i,i+2),16));
const ss=(a,b,t)=>{{t=Math.min(1,Math.max(0,(t-a)/(b-a)));return t*t*(3-2*t)}};
const rng=(n)=>{{let x=Math.sin(n*127.1+311.7)*43758.5453;return x-Math.floor(x)}};
const bg=document.createElement("canvas");bg.id="p2r-bg";bg.width=W;bg.height=H;
const fx=document.createElement("canvas");fx.id="p2r-fx";fx.width=W;fx.height=H;
document.body.prepend(bg);document.body.append(fx);
const g=bg.getContext("2d"),f=fx.getContext("2d");
function col(t){{let i=0;B.forEach((b,j)=>{{if(b[0]<=t)i=j}});const a=hex(B[i][1]);
 const n=B[i+1];if(!n)return [a,i,t-B[i][0]];const u=ss(n[0]-0.6,n[0]+0.2,t),b=hex(n[1]);
 return [a.map((v,k)=>v+(b[k]-v)*u),i,t-B[i][0]];}}
const rgb=(c,a=1)=>`rgba(${{c[0]|0}},${{c[1]|0}},${{c[2]|0}},${{a}})`;
const mixb=(c,p)=>rgb(c.map(v=>v*p));
function paint(t){{
 const [c,i,since]=col(t), c2=hex(B[(i+1)%B.length][1]);
 // aurora + bokeh background
 g.clearRect(0,0,W,H);g.fillStyle="#03050a";g.fillRect(0,0,W,H);
 const blobs=[[0.25+0.08*Math.sin(t*0.21),0.30+0.05*Math.cos(t*0.17),0.75,c,0.32],
  [0.78+0.07*Math.cos(t*0.19),0.52+0.06*Math.sin(t*0.23),0.70,c2,0.20],
  [0.50+0.10*Math.sin(t*0.13+1),0.85,0.9,c,0.12]];
 for(const [x,y,r,cc,al] of blobs){{const R=r*Math.max(W,H);const gr=g.createRadialGradient(x*W,y*H,0,x*W,y*H,R);
  gr.addColorStop(0,rgb(cc,al));gr.addColorStop(1,rgb(cc,0));g.fillStyle=gr;g.fillRect(0,0,W,H);}}
 for(let k=0;k<26;k++){{const sp=0.004+0.01*rng(k+9),x=((rng(k)+t*sp)%1)*W,y=((rng(k+50)-t*sp*0.6)%1+1)%1*H,
  r=6+26*rng(k+90),al=0.05+0.10*rng(k+7)*(0.6+0.4*Math.sin(t*0.8+k));
  const gr=g.createRadialGradient(x,y,0,x,y,r);gr.addColorStop(0,rgb(k%3?c:c2,al));gr.addColorStop(1,rgb(c,0));g.fillStyle=gr;g.beginPath();g.arc(x,y,r,0,7);g.fill();}}
 const vg=g.createRadialGradient(W/2,H*0.45,Math.min(W,H)*0.3,W/2,H*0.45,Math.max(W,H)*0.75);
 vg.addColorStop(0,"rgba(0,0,0,0)");vg.addColorStop(1,"rgba(0,0,0,0.7)");g.fillStyle=vg;g.fillRect(0,0,W,H);
 for(const [x0,y0,x1,y1] of [[0,0,W*0.16,0],[W,0,W*0.84,0],[0,0,0,H*0.1],[0,H,0,H*0.7]]){{const e=g.createLinearGradient(x0,y0,x1,y1);
  e.addColorStop(0,"#03050a");e.addColorStop(1,"rgba(3,5,10,0)");g.fillStyle=e;g.fillRect(0,0,W,H);}}
 // figure: tint the kit tones with the stage colour, bloom, slow camera push + drift
 const svg=document.querySelector("svg.iso-svg");if(!svg)return;const S=svg.style;
 S.setProperty("--anatomy-hi",rgb(c));S.setProperty("--anatomy-lit",rgb(c.map(v=>v+(255-v)*0.35)));
 S.setProperty("--anatomy-dot",rgb(c));S.setProperty("--anatomy-mid",mixb(c,0.62));S.setProperty("--anatomy-lo",mixb(c,0.40));
 S.setProperty("--anatomy-faint",mixb(c,0.24));S.setProperty("--anatomy-top",mixb(c,0.22));S.setProperty("--anatomy-face",mixb(c,0.15));
 S.setProperty("--anatomy-lit-top",mixb(c,0.34));S.setProperty("--anatomy-lit-shade",mixb(c,0.26));
 ["0","1","2","3"].forEach((k,j)=>S.setProperty("--anatomy-shade-"+k,mixb(c,0.07+0.04*j)));
 const pulse=Math.exp(-Math.max(0,since)*2.2)*(i>0||t>0.3?1:0), breathe=0.5+0.5*Math.sin(t*1.6);
 S.filter=`drop-shadow(0 0 ${{10+8*breathe+30*pulse}}px ${{rgb(c,0.45+0.4*pulse)}}) drop-shadow(0 0 2px ${{rgb(c,0.6)}}) saturate(1.25)`;
 const push=1+0.06*ss(0,END,t), dx=10*Math.sin(t*0.23), dy=8*Math.sin(t*0.31+1);
 S.transform=`translate(${{dx}}px,${{dy}}px) scale(${{push*(1+0.02*pulse)}})`;
 // light sweep on every beat change + floating dust over the figure
 f.clearRect(0,0,W,H);
 if(since<1.4&&(i>0||t>0.3)){{const u=since/1.4,x=-0.3*W+u*1.6*W;const gr=f.createLinearGradient(x-220,0,x+220,H*0.2);
  gr.addColorStop(0,rgb(c,0));gr.addColorStop(0.5,rgb(c,0.16*(1-u)));gr.addColorStop(1,rgb(c,0));f.fillStyle=gr;f.fillRect(0,0,W,H);}}
 for(let k=0;k<40;k++){{const x=((rng(k+200)+0.01*t*(0.5+rng(k)))%1)*W,y=(((rng(k+300)-0.02*t*(0.4+rng(k+1)))%1)+1)%1*H;
  f.fillStyle=rgb(c.map(v=>v+(255-v)*0.5),0.25+0.35*Math.max(0,Math.sin(t*2+k)));f.fillRect(x,y,2,2);}}
 for(const id of ["readout"]){{const e=document.getElementById(id);if(e)e.style.textShadow=`0 0 24px ${{rgb(c,0.8)}}`,e.style.color=rgb(c.map(v=>v+(255-v)*0.6));}}
}}
const wrap=()=>{{if(!window.__at||window.__p2rCine)return false;window.__p2rCine=1;const at=window.__at;
 window.__at=function(t){{const r=at(t);paint(t);return r}};window.__at(0);return true}};
const iv=setInterval(()=>{{if(window.__p2rFit&&wrap())clearInterval(iv)}},20);}})();
</script>"""


def _stills(ctx: dict, page: Path, out: Path) -> list[Path]:
    a = ASPECT[ctx["aspect"]]
    times = [round(min(b["t1"] - 0.2, b["t0"] + 0.75 * (b["t1"] - b["t0"])), 2) for b in ctx["beats"]]
    shutil.rmtree(out, ignore_errors=True)
    _node(FRAMES, page, out, "--w", a["w"], "--h", a["h"], "--times", ",".join(map(str, times)), timeout=240)
    return [out / f"t_{t}.jpg" for t in times]


def _gate(ctx: dict, stills: list[Path], brief: dict | None = None) -> tuple[bool, str, bytes]:
    """blank / frozen / wrong-readout checks; returns (ok, problem, contact-sheet jpeg)."""
    from PIL import Image, ImageChops, ImageStat
    rj = stills[0].parent / "readouts.json" if stills else None
    if brief and rj and rj.exists():
        seen = list(json.loads(rj.read_text()).values())
        norm = lambda x: re.sub(r"[^a-z0-9]", "", str(x).lower())
        bad = [f"beat {i} at its time shows {got!r}, the table says {b['readout']!r}"
               for i, (got, b) in enumerate(zip(seen, brief["beats"])) if norm(b["readout"]) and norm(got) != norm(b["readout"])]
        if bad:
            return False, "readout out of sync with the beat table (use t0/t1 from the table exactly): " + "; ".join(bad[:3]), b""
    ims = [Image.open(p).convert("L") for p in stills]
    for i, im in enumerate(ims):
        if ImageStat.Stat(im).stddev[0] < 6:
            return False, f"beat {i} renders an empty / blank frame", b""
    frozen = [i for i in range(1, len(ims)) if ImageStat.Stat(ImageChops.difference(ims[i], ims[i - 1])).mean[0] < 0.4]
    if len(frozen) > len(ims) // 2:
        return False, f"beats {frozen} look identical to the previous beat: nothing moves", b""
    th = [Image.open(p).convert("RGB") for p in stills]
    w = 300 if ctx["aspect"] == "9:16" else 480
    th = [im.resize((w, int(im.height * w / im.width))) for im in th]
    sheet = Image.new("RGB", (w * len(th), th[0].height))
    for i, im in enumerate(th):
        sheet.paste(im, (i * w, 0))
    buf = io.BytesIO()
    sheet.save(buf, "JPEG", quality=80)
    return True, "", buf.getvalue()


REVIEW = """These are {n} frames (one per beat, left to right) of an isometric explainer figure:
{object}. Beats: {beats}.
Reject only real defects: text overlapping text or parts, text cut off by the frame, an empty or
mostly black frame, parts floating or drawn in the wrong order (back over front), the figure much
too small, or a beat where the described change is not visible.
Return JSON {{"ok": true|false, "problems": ["..."]}}."""


def _review(ctx: dict, brief: dict, sheet: bytes) -> tuple[bool, str]:
    if os.environ.get("P2R_ANATOMY_REVIEW", "1") in ("0", "off"):
        return True, ""
    beats = "; ".join(f"{i}: {b['motion'][:80]}" for i, b in enumerate(brief["beats"]))
    try:
        raw = _llm(REVIEW.format(n=len(ctx["beats"]), object=brief.get("object", ""), beats=beats), 1500,
                   json_object=True, image=base64.b64encode(sheet).decode(), label="anatomy-review")
        r = _json(raw)
    except Exception as exc:                      # a broken reviewer never blocks the figure
        _say(f"review skipped ({exc})")
        return True, ""
    return bool(r.get("ok", True)), "; ".join(map(str, r.get("problems", [])))[:800]


def figure(ctx: dict, brief: dict, work: Path) -> Path:
    """LLM-written figure page, gated. Returns the html path."""
    src, page = work / "figure.mjs", work / "figure.html"
    hand = work / "figure.hand"                  # touch this to keep a hand-edited figure.mjs
    key = _sha(VERSION, brief.get("_key"), ctx["aspect"], ctx["dur"], ctx["tail"])
    stamp = work / "figure.key"
    if src.exists() and (hand.exists() or (stamp.exists() and stamp.read_text() == key)):
        _node(src, page)
        _enforce(ctx, page)
        return page
    prompt, err = _code_prompt(ctx, brief), ""
    for attempt in range(3):
        raw = _llm(prompt + err, 30000, label="anatomy-figure")
        m = re.search(r"```(?:js|javascript|mjs)?\s*\n(.*?)```", raw, re.S)
        code = (m.group(1) if m else raw).strip()
        src.write_text(code)
        try:
            _node(src, page)
            _enforce(ctx, page)
            stills = _stills(ctx, page, work / "check")
            ok, why, sheet = _gate(ctx, stills, brief)
            if ok:
                ok, why = _review(ctx, brief, sheet)
            if ok:
                stamp.write_text(key)
                (work / "check.jpg").write_bytes(sheet)
                _say(f"figure ok (try {attempt + 1})")
                return page
        except (RuntimeError, subprocess.TimeoutExpired, OSError) as exc:
            why = str(exc)
        _say(f"figure try {attempt + 1} rejected: {why[:160]}")
        err = (f"\n\nYour previous module was rejected:\n{why}\nHere it is; fix it and return the whole module.\n"
               f"```js\n{code}\n```")
    raise RuntimeError("figure failed its gates: " + why[:300])


# ------------------------------------------------------------ fallback ------

def station_page(ctx: dict, brief: dict, work: Path) -> Path:
    """The machine engine's station line, sized for the aspect and driven by the beat clock."""
    a = ASPECT[ctx["aspect"]]
    st = brief["station"]
    fx0, fy0, fx1, fy1 = a["fig"]
    fw, fh = fx1 - fx0, fy1 - fy0
    spec = {"layout": st["layout"], "plate": "", "colors": (brief["palette"] * 7)[:7],
            "size": [900, int(900 * fh / fw)] if st["layout"] == "stack" else None,
            "stations": [{k: s[k] for k in ("kind", "name", "engrave")} for s in st["stations"]]}
    if not spec["size"]:
        spec.pop("size")
    (work / "station.json").write_text(json.dumps(spec))
    _node(STATION, work / "station.json", work / "station_raw.html")
    acts = [ctx["beats"][s["beat"]]["t0"] + 0.4 for s in st["stations"]]
    read = [[b["t0"], b["readout"], b["sub"]] for b in brief["beats"]]
    css = f"""<style>
html,body{{margin:0;width:{a['w']}px;height:{a['h']}px;overflow:hidden;background:#000!important}}
.iso-plate,.iso-stage{{margin:0!important;padding:0!important;max-width:none!important;width:auto!important}}
.iso-stage svg{{position:absolute;left:{fx0}px;top:{fy0}px;width:{fw}px!important;height:{fh}px!important;max-width:none!important}}
#readout,#sub{{position:absolute;left:0;right:0;text-align:center;font-family:ui-monospace,"SF Mono",Menlo,monospace;letter-spacing:.06em;z-index:5}}
#readout{{top:{a['readout']}px;font-size:{a['font']}px;font-weight:700;color:#e9f1ff;text-shadow:0 0 24px {brief['accent']}88}}
#sub{{top:{a['sub']}px;font-size:26px;color:#7f8aa3}}
[data-part="token"]{{filter:drop-shadow(0 0 10px #e9f1ff)}}
</style>"""
    live = f"""<script>
(()=>{{const ACTS={json.dumps(acts)},END={ctx['dur']},READ={json.dumps(read)},TRAVEL=1.4;
const ro=document.createElement("div");ro.id="readout";const sb=document.createElement("div");sb.id="sub";document.body.append(ro,sb);
function along(leg,u){{const seg=[];let tot=0;for(let i=0;i<leg.length-1;i++){{const a=leg[i],b=leg[i+1],l=Math.hypot(b[0]-a[0],b[1]-a[1],b[2]-a[2]);seg.push([a,b,l]);tot+=l;}}
 let d=u*(tot||1);for(let n=0;n<seg.length;n++){{const [a,b,l]=seg[n];if(d<=l||n===seg.length-1){{const f=l?Math.min(1,d/l):0;return [0,1,2].map(j=>a[j]+(b[j]-a[j])*f);}}d-=l;}}return leg[leg.length-1];}}
window.__at=function(t){{const L=window.__LEGS,S=window.__START;let i=-1;ACTS.forEach((a,j)=>{{if(a<=t)i=j;}});
 if(i<0)__draw(...S,0,0,true);
 else{{const leg=L[i],tr=TRAVEL*(leg.length<=2?1:1.3),u=(t-ACTS[i])/tr;
  if(u<1){{const e=u*u*(3-2*u);__draw(...along(leg,e),i,1,true);}}
  else{{const nx=i+1<ACTS.length?ACTS[i+1]:END,dw=Math.max(0.5,nx-ACTS[i]-tr);let p=Math.min(1,(t-ACTS[i]-tr)/Math.min(dw,4));
   if(i===ACTS.length-1)p=Math.min(0.84,p);__draw(...leg[leg.length-1],i,p,false);}}}}
 let r=READ[0];READ.forEach(x=>{{if(x[0]<=t)r=x;}});ro.textContent=r[1];sb.textContent=r[2];
 document.querySelectorAll('[data-st]').forEach(g=>{{const s=g.dataset.st;if(s==="base")return;const k=+s;
  g.style.opacity=k<=i?1:0.3;g.style.filter=k===i?"drop-shadow(0 0 8px var(--anatomy-hi))":"none";}});}};
window.__at(0);}})();
</script>"""
    html = (work / "station_raw.html").read_text()
    page = work / "station.html"
    page.write_text(html.replace("</head>", css + "</head>").replace("</body>", live + "</body>"))
    return page


# --------------------------------------------------------------- plate ------

def page_for(ctx: dict, work: Path) -> tuple[Path, str]:
    """(html page, 'figure' | 'station'). Never raises unless even the station line fails."""
    work.mkdir(parents=True, exist_ok=True)
    brief = design(ctx, work)
    try:
        return figure(ctx, brief, work), "figure"
    except Exception as exc:
        _say(f"custom figure failed, using the station line ({str(exc)[:160]})")
        return station_page(ctx, brief, work), "station"


def plate(ctx: dict, work: Path, out_mp4: Path) -> str:
    """Render the context's figure to an mp4 (aspect size, dur + tail seconds, 30 fps). Returns the mode."""
    a = ASPECT[ctx["aspect"]]
    page, mode = page_for(ctx, work)
    seq = work / "seq"
    shutil.rmtree(seq, ignore_errors=True)
    total = ctx["dur"] + ctx["tail"]
    _node(FRAMES, page, seq, "--w", a["w"], "--h", a["h"], "--dur", total, "--fps", FPS, timeout=7200)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", str(FPS), "-i", str(seq / "f_%04d.jpg"),
                    "-frames:v", str(int(round(total * FPS))), "-vf", ("scale=in_range=pc:out_range=tv,format=yuv420p,"  # JPEG is full range: match the Manim clips (concat safety)
                            "setparams=range=unspecified:colorspace=unknown:color_primaries=unknown:color_trc=unknown"),
                    "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p",
                    "-an", str(out_mp4)], check=True)
    shutil.rmtree(seq, ignore_errors=True)
    _say(f"plate ok ({mode}) -> {out_mp4.name}")
    return mode
