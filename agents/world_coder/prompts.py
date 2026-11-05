"""The coder's assignments: build the world, compose one shot, repair what failed.

Each brief is written into the work directory as ``TASK.md`` (or ``REPAIR.md``).
Everything the agent may change is listed under ``MAY EDIT``; the pipeline
enforces that list with hashes, so the brief and the check say the same thing.
Placeholders are ``@NAME@`` rather than ``str.format`` because the briefs are full
of JavaScript braces.
"""

from __future__ import annotations

import json

from core.config import DURATION, FPS, FRAMES, HEIGHT, WIDTH

from . import contract

RUNTIME = """\
## The runtime every world follows

`case/main.js` imports `../vendor/three.module.js`, `./world/registry.js` and
`./shots/index.js`, creates the one `<canvas>` at exactly @WIDTH@x@HEIGHT@, and
builds every registered module once:

```js
// each module under case/world/<kind>s/
export function build(ctx) {          // ctx = { THREE, scene, renderer, camera, world }
  return {
    object3D,                          // added to ctx.scene by main.js
    update(t) {},                      // optional ambient motion at film time t
    setState(id) {},                   // locations/props with states: id or null
    setTimeOfDay(label) {},            // locations with timesOfDay: label or null
    rig,                               // characters: named joints (root, hips, spine, head,
                                       //   upperArmL/R, forearmL/R, thighL/R, shinL/R)
  };
}
```

`ctx.world` maps each registered **name** to its handle. `window.reconstruction`:

- `seek(t)` — film time. Reset the world to neutral (every location visible in
  its own region with state and time of day null; every character and prop hidden
  at its rest pose; the default camera = the first location's `establishing`
  camera), run every handle's `update(t)`, then call `apply(ctx, t, t - t0)` of the
  one shot whose window `[t0, t1)` contains `t`, then render. Nothing carries over
  between seeks, so any visit order gives the same frame.
- `pause()`, `getCameraState()` → `{position, quaternion, fov}` of the active camera.
- `setView(spec)` — a still for the reference library. `null` returns to film mode.
  `{"kind": "location", "name", "camera", "state", "timeOfDay"}` shows only that
  location from that named camera with that state and light;
  `{"kind": "prop", "name", "state"}` shows only that prop, centred and filling
  about half the frame, under even neutral light on a plain mid-grey ground.
  Render synchronously before returning.

No external images, videos or network: procedural geometry, materials, lights
and deterministic animation only. No unseeded randomness, no wall clock.
"""

WORLD = """\
# MODE: world — build the world this whole film is shot inside

Every shot of the film is staged inside what you build now, and every reference
image of a place or a prop is photographed from it.

**Read `.github/skills/blockout/SKILL.md` first and follow it.** This is a box
blockout: boxes, cylinders and cones, flat colours, one key light and one fill.
The video model repaints every frame, so spend your effort on layout, scale,
camera paths and occlusion, and none on detail, materials or lighting mood.
A place has to read as that place by its **proportions and layout** at
@WIDTH@x@HEIGHT@ — not by its finish.

@RUNTIME@

## What to build
- One module per row of the identity tables below, at exactly the path listed
  in `case/world/registry.js`. Nothing that is not in the tables, except scenery
  inside a location module and shared helpers (`case/world/materials.js`,
  `case/world/lights.js`, `case/world/util.js`).
- Locations: real-world scale in metres, each in its **own region** of space (the
  bounds of two locations never overlap). Walls, floor, openings and the five or
  six pieces of furniture that define the place — as boxes. Implement every state
  id and time-of-day label under *Story states* as a **visibility toggle or a
  colour change** on one of those boxes (debris appears, a window goes dark);
  never as new geometry.
- Characters: box figures at their real height with the named `rig` joints and
  the facing that matters, per the skill. Silhouette and build from the
  appearance text; face and clothing detail are not modelled.
- Props: real size, centred on their own origin, one to three primitives, with
  their state ids as visibility or colour changes.
- `case/main.js` and `case/index.html` as described above.
- `world.json` exactly in this shape (every value in metres, world space):

```json
@SCHEMA@
```

  Per location at least @MARKS@ `marks` (named standing spots a shot can put a
  character on: a doorway, a chair, a window) and at least @CAMERAS@ `cameras`
  (named camera positions with a target and fov), one of them `establishing`.
  These names are the vocabulary the storyboard will use, so name them by what
  they are (`door`, `desk`, `window_left`, `over_desk`, `low_corner`).

## Identity tables (build exactly these rows)
```json
@CATALOG@
```

## Story states (each must be switchable with setState / setTimeOfDay)
```json
@STATES@
```

## Before you finish
`python render.py preview` and `python render.py still` (writes `views/*.png`).
Look at both once: is every location recognisable by its layout and proportions?
Is every character the right height and facing? Are the two regions apart?
Fix only that. Then deliver.

## Budget
Write every module first, then render and look at each view **once**, fix only
what breaks the blockout (wrong place, wrong scale, subject off-frame, camera on a
wall, overlapping regions), render once more, deliver. Two looks per view, then
stop. Do not write debug or helper scripts, do not audit pixels, do not re-read
files you just wrote, and do not put extra images in `views/`.

## MAY EDIT
- everything under `case/world/` except `case/world/registry.js`
- `case/main.js`, `case/index.html`, `world.json`
"""

SHOT = """\
# MODE: shot — stage shot @IDX@ inside the existing world

You are in a copy of the world as it stands after shot @PREV@. The world's files
are frozen: the pipeline hashed them before you started and fails the shot if
one byte changed. You write one new file.

@RUNTIME@

## What to write
`case/shots/shot_@IDXPAD@/main.js`:

```js
export function build(ctx) { /* once, at load: shot-local helpers, paths, extra cameras */ }
export function apply(ctx, t, local) {
  // t is film time, local = t - @T0@ in [0, @DURATION@)
  // show and pose this shot's characters, show its props, switch the location's
  // state and time of day, drive the camera.
}
```

`apply` runs after the world was reset, so set everything this shot needs on
every call: visibility, transforms, joint rotations, states, camera. Characters
stand on the location's marks or on paths between them; the camera starts from a
named camera when `cameraPreset` gives one, then moves as `cameraMove` says.

This directory renders film time `[@T0@, @T1@)` as a clip of exactly @FRAMES@
frames at @FPS@ fps (`settings.json` carries the offset; `python render.py
video` handles it).

## This shot
```json
@SHOT@
```

## The beat it belongs to
```json
@BEAT@
```

## The place: marks and cameras you can use
```json
@LOCATION@
```

## The cast's scale
```json
@CAST@
```

## Continuity
@CONTINUITY@

## If the shot needs something the world does not have
Do not edit a world file. Add a new module under `case/world/<kind>s/` and list it
in `patch.json` as `{"ops": [{"op": "add", "path": "case/world/props/<name>.js",
"reason": "..."}]}`; the pipeline adds it to the world for later shots.

## Before you finish
`python render.py video`, then look at `proxy_preview.png`: does frame 0 match
`ffDesc`? Does the motion match `motionDesc`? Are faces turned the way the beat
needs, is nobody clipping through furniture, is the subject readable at
@WIDTH@x@HEIGHT@? Fix and re-render. Write `result.json` with
`"status": "candidate"` and the passes you made.

## Budget
Write the shot program, render, look at the contact sheet, fix what is clearly
wrong, render once more, and deliver. Two renders is the limit; if something
still reads wrong, deliver and note it in `result.json`.

## MAY EDIT
- `case/shots/shot_@IDXPAD@/` (new)
- new files under `case/world/` (never an existing one)
- `patch.json`, `result.json`
"""

SCHEMA = {
    "units": "metres", "up": "y",
    "locations": [{"name": "…", "module": "case/world/locations/….js",
                   "bounds": [[-5, 0, -5], [5, 4, 5]],
                   "marks": [{"id": "door", "position": [0, 0, 4], "note": "inside the doorway"}],
                   "cameras": [{"id": "establishing", "position": [4, 1.7, 4], "target": [0, 1, 0],
                                "fov": 50, "note": "wide, whole room"}],
                   "states": ["s1"], "timesOfDay": ["深夜"]}],
    "characters": [{"name": "…", "module": "case/world/characters/….js", "height": 1.75}],
    "props": [{"name": "…", "module": "case/world/props/….js", "size": [0.1, 0.05, 0.1], "states": []}],
}


def _fill(template: str, values: dict[str, str]) -> str:
    for key, value in values.items():
        template = template.replace(f"@{key}@", value)
    return template


def _runtime() -> str:
    return _fill(RUNTIME, {"WIDTH": str(WIDTH), "HEIGHT": str(HEIGHT)})


def _json(payload) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2)


def world_brief(chain, entries: list[dict], states: dict) -> str:
    catalog = {
        "title": chain.title,
        "stylePrompt": chain.script["stylePrompt"],
        "toneAndTheme": chain.script.get("toneAndTheme", ""),
        "locations": [{**item, "path": f"case/world/{e['path']}.js"}
                      for item, e in zip(chain.locations, [e for e in entries if e["kind"] == "location"])],
        "characters": [{**item, "path": f"case/world/{e['path']}.js"}
                       for item, e in zip(chain.characters, [e for e in entries if e["kind"] == "character"])],
        "props": [{**item, "path": f"case/world/{e['path']}.js"}
                  for item, e in zip(chain.props, [e for e in entries if e["kind"] == "prop"])],
    }
    return _fill(WORLD, {
        "RUNTIME": _runtime(), "WIDTH": str(WIDTH), "HEIGHT": str(HEIGHT),
        "SCHEMA": _json(SCHEMA), "MARKS": str(contract.MIN_MARKS), "CAMERAS": str(contract.MIN_CAMERAS),
        "CATALOG": _json(catalog), "STATES": _json(states),
    })


def shot_brief(chain, shot: dict, world: dict, *, continuity: str) -> str:
    plot = chain.plots[shot["plotId"] - 1]
    t0, t1 = contract.shot_window(shot["idx"])
    beat = {key: plot.get(key) for key in (
        "plotId", "title", "location", "timeOfDay", "locationState", "atmosphere", "involvedCharacters",
        "keyProps", "propStates", "actionPrompt", "visualBeat", "choice", "consequence")}
    place = contract.location(world, shot["location"])
    cast = [row for row in world.get("characters", []) if row.get("name") in shot.get("cast", [])]
    return _fill(SHOT, {
        "RUNTIME": _runtime(), "IDX": str(shot["idx"]), "IDXPAD": f"{shot['idx']:03d}",
        "PREV": str(shot["idx"] - 1) if shot["idx"] else "none (this is the first shot)",
        "T0": f"{t0:.6f}", "T1": f"{t1:.6f}", "DURATION": f"{DURATION:.6f}",
        "FRAMES": str(FRAMES), "FPS": str(FPS), "WIDTH": str(WIDTH), "HEIGHT": str(HEIGHT),
        "SHOT": _json(shot), "BEAT": _json(beat),
        "LOCATION": _json({k: place.get(k) for k in ("name", "bounds", "marks", "cameras", "states", "timesOfDay")}),
        "CAST": _json(cast), "CONTINUITY": continuity,
    })


def repair_brief(problems: list[str], attempt: int) -> str:
    listing = "\n".join(f"- {problem}" for problem in problems)
    return (
        f"# REPAIR (round {attempt})\n\n"
        "The pipeline verified your delivery and found the problems below. Fix every "
        "one of them without breaking anything else, re-render, look at the result "
        "again, and deliver. The rules in TASK.md still apply in full; files the "
        "pipeline restored are back to their frozen content.\n\n"
        f"{listing}\n"
    )


__all__ = ["repair_brief", "shot_brief", "world_brief"]
