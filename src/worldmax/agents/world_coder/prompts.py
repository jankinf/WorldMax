"""The coder's assignments: build the world, compose one shot, repair what failed.

Each brief is written into the work directory as ``TASK.md`` (or ``REPAIR.md``).
Everything the agent may change is listed under ``MAY EDIT``; the pipeline
enforces that list with hashes, so the brief and the check say the same thing.
Placeholders are ``@NAME@`` rather than ``str.format`` because the briefs are full
of JavaScript braces.
"""

from __future__ import annotations

import json
import os

from worldmax.core.config import DEFAULT_SHOT_SECONDS, FPS, HEIGHT, WIDTH, shot_timing

from . import contract

TARGET = """\
## Exact target

- Width: @WIDTH@
- Height: @HEIGHT@
- FPS: @FPS@
- Frame count per shot: @FRAMES@
- Encoded duration: @DURATION@ s (`frames / fps`)
- Codec and pixel format: H.264 `yuv420p`

Render frame `i` at time `i / FPS` with `python render.py video`. Do not add, drop
or duplicate a frame. The clip must be silent.
"""

RUNTIME = """\
## The runtime every world follows

The browser can only load files inside `case/` and `vendor/`. Do not fetch
`../world.json`, `../settings.json` or any other root file. Put the camera
presets and other runtime data in JS under `case/` and keep them consistent
with the separate `world.json` manifest used by the pipeline.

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
                                       //   upperArmL/R, forearmL/R, thighL/R, shinL/R); a
                                       //   cylinder figure points the limb names at empty groups
  };
}
```

`ctx.world` maps each registered **name** to its handle. The generated
`./shots/index.js` exports `shotModules`. It is empty while building the world.
Implement this dispatch in `case/main.js` even when there are no shots yet:

```js
// Once after building the world handles:
for (const { module } of shotModules) module.build(ctx);

// Inside seek(t), after reset and updates, before rendering:
for (const { window: [t0, t1], module } of shotModules) {
  if (t0 <= t && t < t1) module.apply(ctx, t, t - t0);
}
```

`window.reconstruction`:

- `seek(t)` — film time. Reset the world to neutral (every location visible in
  its own region with state and time of day null; every character and prop hidden
  at its rest pose; the default camera = the first location's `establishing`
  camera), run every handle's `update(t)`, then call `apply(ctx, t, t - t0)` of the
  one shot whose window `[t0, t1)` contains `t`, then render. Nothing carries over
  between seeks, so any visit order gives the same frame.
- `pause()`, `getCameraState()` → `{position, quaternion, fov}` of the active camera.
- `entities()` → what is on screen **after the last `seek`**, one row per registered
  name: `{name, kind, visible, area}`. `area` is the fraction of the frame the entity's
  projected bounding box covers (0 when off screen or fully behind something), and
  `visible` says whether any of it is unoccluded. The pipeline reads this to decide
  which shots may be rendered in parallel, so it must be exact: project the entity's
  world bounding box with the active camera and raycast from the camera to the box
  centre. An entity hidden by a state switch reports `visible: false`.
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

<!--SKILL-->
**Read `.github/skills/blockout/SKILL.md` and `.github/skills/world-continuity/SKILL.md`
first and follow them.** This is a box blockout: boxes, cylinders and cones, flat
colours, one key light and one fill. The video model repaints every frame, so
spend your effort on layout, scale, camera paths and occlusion, and none on
detail, materials or lighting mood. A place has to read as that place by its
**proportions and layout** at @WIDTH@x@HEIGHT@ — not by its finish.
<!--/SKILL-->

@TARGET@

@RUNTIME@

## What to build
- Set every character height in `world.json` between @MIN_HEIGHT@ and @MAX_HEIGHT@ metres inclusive.
  Use the same height for its proxy geometry, including small nonhuman leads.
- One module per row of the identity tables below, at exactly the path listed
  in `case/world/registry.js`. Nothing that is not in the tables, except scenery
  inside a location module and shared helpers (`case/world/materials.js`,
  `case/world/lights.js`, `case/world/util.js`).
<!--SKILL-->
- Locations: real-world scale in metres, each in its **own region** of space (the
  bounds of two locations never overlap). Walls, floor, openings and the five or
  six pieces of furniture that define the place — as boxes. Implement every state
  id and time-of-day label under *Story states* as a **visibility toggle or a
  colour change** on one of those boxes (debris appears, a window goes dark);
  never as new geometry.
- Characters: **import `figure` from `../figure.js` and call it** — do not write your
  own character geometry. For people, pass height, shoulderWidth and flat colours
  (cloth, skin, hair). For a rigid nonhuman lead, use figure(THREE, {name, height,
  parts}) instead. Do not stretch a human figure or give an object a human head.
  Supply 1–12 rigid parts, each {size:[width,height,depth], center:[x,y,z], color}
  in metres, +Y up, +Z forward. A part is a box unless axis:"x", "y" or "z" is
  specified for a cylinder (e.g. wheels). The union spans y=0 to the declared
  height. Keep only silhouette, contact surfaces and direction markers.
  `figure.js` is pipeline-owned: do not edit it, and do not build a second one in
  `util.js` or anywhere else.
- Props: real size, centred on their own origin, one to three primitives, with
  their state ids as visibility or colour changes.
<!--/SKILL-->
<!--NOSKILL-->
- Locations: real-world scale in metres, each in its own region of space (the
  bounds of two locations never overlap), with every state and time of day under
  *Story states* implemented so `setState` / `setTimeOfDay` can switch them.
- Characters and props: modelled as you see fit from the appearance text, at real
  size, with the named `rig` joints available for shots to pose.
<!--/NOSKILL-->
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

## The shots this world must serve
Each shot is staged later inside this world. For every row below, the place must
contain everything the shot needs: the set dressing the beat touches, the room the
camera move needs, and a registered camera that realises that framing. Register one
camera per shot named `shot_<idx padded to 3 digits>` (and keep `establishing`).
```json
@SHOTS@
```

## Before you finish
The world's marks and cameras will be used to frame every shot, so verify them
numerically. The `read` tool gives this session no pixels, so do not try to read
the PNGs and do not write your own inspection scripts. Use `python tools/probe.py`:

- For every location, project the top and bottom of each subject, and the centre of
  each mark, from that location's `establishing` camera and from each other
  registered camera: `python tools/probe.py project --camera ... --target ...
  --fov ... --points "top=x,y,z;base=x,y,z;mark=x,y,z"`. A mark that leaves the
  frame from every camera is unusable for staging.
- Subjects retain their real `height`; a figure occupying under ~25% of the
  frame height in the closest usable camera is too small for its action to read.
- Regions must not overlap, and no camera may point through a wall.

Fix only what these checks and `world.json`'s schema report. Then deliver.

## Delivery
`result.json` at the root of this directory, with `"status": "candidate"`, the
probe output summary, what you verified, and anything you could not fix under
`"limits"`. Leave no temporary scripts or frames.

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

<!--SKILL-->
**Read `.github/skills/blockout/SKILL.md` (in this directory) before writing the
shot program; it states what the proxy must carry. Read
`.github/skills/world-continuity/SKILL.md` before you stage the shot; it states what
belongs in the world and must not be changed here.**
<!--/SKILL-->

@TARGET@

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
registered camera named `shot_<idx padded to 3 digits>` when it exists; the shot's
`cameraMove` and `cameraNote` say how it should move.

This directory renders film time `[@T0@, @T1@)` as a clip of exactly @FRAMES@
frames at @FPS@ fps (`settings.json` carries the offset; `python render.py
video` handles it).

## This shot
```json
@SHOT@
```

`beats` is the timing contract: them in order, and make every start and stop
happen at the stated second (`t0`/`t1` are clip-local).
```json
@BEATS@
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
Render with `python render.py video`, then verify numerically with
`python tools/probe.py`. The `read` tool gives this session no pixels, so do not
write your own pixel, tile-map or projection scripts and do not try to read
`proxy_preview.png`; use the tool. The pipeline reviews the rendered frames
separately and returns any visual defect in `REPAIR.md`.

1. **Framing over the beat.** Write the camera and the key points of each beat
   (top and base of each subject, driven props) into a `beats.json` and run
   `python tools/probe.py beats --file beats.json`. Every point must be inside
   @WIDTH@x@HEIGHT@; a subject within 12 px of the top edge will be cropped in the
   generated clip.
2. **Temporal integrity.** `python tools/probe.py video proxy.mp4`: no run of
   identical frames (a frozen shot) and no jump cut unless the shot asks for one.
<!--SKILL-->
3. **The computed quantities in section 1 of the blockout skill**, one by one: every
   root path's depth component, each motion's start and stop second, camera
   extrinsics and crossings, and the trajectory of any driven prop. Keep the L0
   proxy and flat-colour rules of section 2 throughout.
<!--/SKILL-->

Fix what fails and re-render. Write `result.json` with `"status": "candidate"`,
the beats you probed, the probe output summary, and anything you could not fix.

## Budget
One render, one probe pass, at most one repair render. Do not build tooling: the
projection tool above already exists. If something still reads wrong, deliver it
and record it under `"limits"` in `result.json` — an honest limit is worth more
than a third pass.

## MAY EDIT
- `case/shots/shot_@IDXPAD@/` (new)
- new files under `case/world/` (never an existing one)
- `patch.json`, `result.json`
"""

SCHEMA = {
    "units": "metres",
    "up": "y",
    "locations": [
        {
            "name": "…",
            "module": "case/world/locations/….js",
            "bounds": [[-5, 0, -5], [5, 4, 5]],
            "marks": [{"id": "door", "position": [0, 0, 4], "note": "inside the doorway"}],
            "cameras": [
                {
                    "id": "establishing",
                    "position": [4, 1.7, 4],
                    "target": [0, 1, 0],
                    "fov": 50,
                    "note": "wide, whole room",
                }
            ],
            "states": ["s1"],
            "timesOfDay": ["深夜"],
        }
    ],
    "characters": [{"name": "…", "module": "case/world/characters/….js", "height": 1.75}],
    "props": [{"name": "…", "module": "case/world/props/….js", "size": [0.1, 0.05, 0.1], "states": []}],
}


def _fill(template: str, values: dict[str, str]) -> str:
    for key, value in values.items():
        template = template.replace(f"@{key}@", value)
    return template


def _runtime() -> str:
    return _fill(RUNTIME, {"WIDTH": str(WIDTH), "HEIGHT": str(HEIGHT)})


def _target(shot_seconds: int) -> str:
    timing = shot_timing(shot_seconds)
    return _fill(
        TARGET,
        {
            "WIDTH": str(WIDTH),
            "HEIGHT": str(HEIGHT),
            "FPS": str(FPS),
            "FRAMES": str(timing.frames),
            "DURATION": f"{timing.duration:.6f}",
        },
    )


def _json(payload) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2)


def _shot_requirement(shot: dict) -> dict:
    return {
        "idx": shot["idx"],
        "location": shot["location"],
        "shotSize": shot.get("shotSize"),
        "cameraMove": shot.get("cameraMove"),
        "lens": shot.get("lens"),
        "cameraNote": shot.get("cameraNote"),
        "cameraId": f"shot_{shot['idx']:03d}",
        "cast": shot.get("cast", []),
        "props": shot.get("props", []),
        "beats": [f"{b['t0']:.2f}-{b['t1']:.2f}s {b['action']}" for b in shot.get("beats", [])],
    }


def world_brief(
    chain, entries: list[dict], states: dict, shots=None, shot_seconds: int = DEFAULT_SHOT_SECONDS
) -> str:
    catalog = {
        "title": chain.title,
        "stylePrompt": chain.script["stylePrompt"],
        "toneAndTheme": chain.script.get("toneAndTheme", ""),
        "locations": [
            {**item, "path": f"case/world/{e['path']}.js"}
            for item, e in zip(chain.locations, [e for e in entries if e["kind"] == "location"])
        ],
        "characters": [
            {**item, "path": f"case/world/{e['path']}.js"}
            for item, e in zip(chain.characters, [e for e in entries if e["kind"] == "character"])
        ],
        "props": [
            {**item, "path": f"case/world/{e['path']}.js"}
            for item, e in zip(chain.props, [e for e in entries if e["kind"] == "prop"])
        ],
    }
    return _experiment_adjust(
        _fill(
            WORLD,
            {
                "RUNTIME": _runtime(),
                "TARGET": _target(shot_seconds),
                "WIDTH": str(WIDTH),
                "HEIGHT": str(HEIGHT),
                "MIN_HEIGHT": str(contract.MIN_HEIGHT),
                "MAX_HEIGHT": str(contract.MAX_HEIGHT),
                "SCHEMA": _json(SCHEMA),
                "MARKS": str(contract.MIN_MARKS),
                "CAMERAS": str(contract.MIN_CAMERAS),
                "CATALOG": _json(catalog),
                "STATES": _json(states),
                "SHOTS": _json([_shot_requirement(shot) for shot in (shots or [])]),
            },
        ),
        modelling=True,
    )


def shot_brief(chain, shot: dict, world: dict, *, continuity: str, shot_seconds: int) -> str:
    plot = chain.plots[shot["plotId"] - 1]
    timing = shot_timing(shot_seconds)
    t0, t1 = contract.shot_window(shot["idx"], shot_seconds)
    beat = {
        key: plot.get(key)
        for key in (
            "plotId",
            "title",
            "location",
            "timeOfDay",
            "locationState",
            "atmosphere",
            "involvedCharacters",
            "keyProps",
            "propStates",
            "actionPrompt",
            "visualBeat",
            "choice",
            "consequence",
        )
    }
    place = contract.location(world, shot["location"])
    cast = [row for row in world.get("characters", []) if row.get("name") in shot.get("cast", [])]
    return _experiment_adjust(
        _fill(
            SHOT,
            {
                "RUNTIME": _runtime(),
                "TARGET": _target(shot_seconds),
                "IDX": str(shot["idx"]),
                "IDXPAD": f"{shot['idx']:03d}",
                "PREV": str(shot["idx"] - 1) if shot["idx"] else "none (this is the first shot)",
                "T0": f"{t0:.6f}",
                "T1": f"{t1:.6f}",
                "DURATION": f"{timing.duration:.6f}",
                "FRAMES": str(timing.frames),
                "FPS": str(FPS),
                "WIDTH": str(WIDTH),
                "HEIGHT": str(HEIGHT),
                "SHOT": _json(shot),
                "BEAT": _json(beat),
                "BEATS": _json(shot.get("beats", [])),
                "LOCATION": _json(
                    {k: place.get(k) for k in ("name", "bounds", "marks", "cameras", "states", "timesOfDay")}
                ),
                "CAST": _json(cast),
                "CONTINUITY": continuity,
            },
        )
    )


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


# --------------------------------------------------------------------------- experiment switches
# Environment switches let one code base run the arms of the skill study:
#   WORLDMAX_SKILL=off           -> no SKILL.md is installed and no brief mentions it
#   WORLDMAX_FIGURE=block        -> the brief asks for articulated block figures
#   WORLDMAX_FIGURE=detailed     -> the brief overrides the skill's "keep it rough"
#                                   rule: articulated figures, set dressing, prop parts
# Everything else (contract, probe tool, validation) is identical across arms.

BLOCK_FIGURE_RULE = """

## Figure rule for this job (overrides the skill's character section)
Characters are articulated block figures, not cylinders: a box head, a box torso,
two-segment arms (upper arm + forearm with a hand box) and two-segment legs
(thigh + shin), jointed at shoulder, elbow, hip and knee. Same real height and
shoulder width as a person, feet at y = 0. Model them with those joints so a shot
can rotate them; a limb is a thin box, not a cylinder.
"""

DETAILED_MODELING_RULE = """

## Modelling rule for this job (overrides the skill's simplification sections)
This arm is deliberately detailed. Build the proxy at modelling detail, not as a
rough silhouette, while keeping every measured quantity — positions, scale,
timing, camera path, occlusion — exactly as the skill requires:

- Characters: articulated figures with a torso, a head with simple facial planes,
  two-segment arms and legs, and hands and feet as separate boxes, at their real
  height and shoulder width, feet at y = 0. Joints must be usable by a shot.
- Locations: model the set dressing named in the appearance text (shelf bays,
  table legs and edge, hanging lamp, door frame, window mullions) as separate
  primitives instead of one box per object. Give each material its own flat colour.
- Props: three to six primitives each, following the described shape (a rolled
  bolt of cloth is a cylinder plus paper wrap plus cord; scissors are two blades
  and two handles).
- Detail must never move a subject, change a camera key, or change when a motion
  starts or ends. Verification and the render contract are unchanged.
"""


def _apply_markers(text: str, *, keep: str) -> str:
    """Keep one of the <!--SKILL--> / <!--NOSKILL--> blocks, strip all markers."""
    out, state = [], None
    for line in text.splitlines():
        marker = line.strip()
        if marker == "<!--SKILL-->":
            state = "skill"
            continue
        if marker == "<!--NOSKILL-->":
            state = "noskill"
            continue
        if marker in ("<!--/SKILL-->", "<!--/NOSKILL-->"):
            state = None
            continue
        if state is None or state == keep:
            out.append(line)
    return "\n".join(out)


def _experiment_adjust(brief: str, *, modelling: bool = False) -> str:
    """Swap the skill / no-skill block, and add the figure rule for the arm.

    ``modelling`` is true only for the world brief: the detailed arm changes what
    the world is made of, and a shot may not edit the world.
    """
    off = os.environ.get("WORLDMAX_SKILL", "on") == "off"
    brief = _apply_markers(brief, keep="noskill" if off else "skill")
    figure = os.environ.get("WORLDMAX_FIGURE", "cylinder")
    if figure == "block":
        brief += BLOCK_FIGURE_RULE
    elif figure == "detailed" and modelling:
        brief += DETAILED_MODELING_RULE
    return brief


__all__ = ["repair_brief", "shot_brief", "world_brief"]
