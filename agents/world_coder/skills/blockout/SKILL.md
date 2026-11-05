---
name: blockout
description: How to build WorldMax's world and shot programs as a deliberately crude box blockout — the proxy only has to carry camera path, motion, spatial relations and occlusion, and the video model repaints it. Read this before writing any scene code; it is the budget and the visual standard.
tools: ["read"]
---

# Box blockout

The world you build is **a blockout, not a final image**. A photoreal video model
repaints every frame later, using your proxy as the motion and layout reference.
What survives that repaint is *where things are, how big they are, how they move,
what the camera does, and what occludes what*. What does not survive is detail:
a carved chair back, a knurled knob, a hundred wall clocks. Spending tokens on
detail is spending them twice — once to write it, once for the model to erase it.

So: **boxes, cylinders and cones. Flat colours. One directional light plus one
fill.** That is the whole vocabulary.

## What each kind of shot needs

| Shot | Camera | What the proxy must show | Extra detail allowed |
|---|---|---|---|
| **Wide / full / establishing** | moves through space | camera path, subject paths, spatial relations, occlusion order, timing | none |
| **Medium** | near-stationary or slow | who stands where, body facing, gross pose, what is between camera and subject | a head, a torso, arms — still boxes |
| **Close-up** | tight on a subject | where the face/hands are, what they do, what fills the frame behind them | one or two extra boxes for the feature being looked at |

"Detail" never means geometry. It means *one more box in the right place*: a
head on a torso is a head; a pale box where the hands are is hands.
If a viewer at 960×544 can tell the silhouette and the action apart, it is done.

## Building

- Use `BoxGeometry` for everything that is not round. `CylinderGeometry` only for
  legs/poles/plates, `SphereGeometry` for a head — and even then with 8×6 segments,
  never 32.
- One `MeshLambertMaterial` per colour, created **once** in
  `case/world/materials.js` and reused. A palette of 4–6 colours is enough:
  walls, floor, wood, metal, skin, cloth.
- No textures, no UV maps, no normal maps, no bump maps, no environment maps,
  no shadows, no fog, no post-processing, no tone mapping, no antialiasing
  experiments. `renderer.shadowMap.enabled = false`.
- No `ExtrudeGeometry`, no `Shape`, no `LatheGeometry`, no custom `BufferGeometry`,
  no lathe-turned profiles, no bevels, no rounded corners. A box has 12 triangles;
  a lathe has hundreds and looks the same at 960×544.
- Furniture = one box for the top, up to two for the legs. A shelf = one thin box.
  A rug = one flat box. A window = one box with the wall material removed or a
  lighter plane. That is the entire set-dressing vocabulary.
- Props are *symbols*: a pocket watch is a small cylinder plus a smaller cylinder
  on top; glasses are two thin rings (`TorusGeometry`, 8×12 max) joined by a bar.
  If a prop is too small to resolve at the shot's framing, it is one box.

## Characters

A character is a stack of boxes, in this order, with real proportions:

    head (box or 8-segment sphere)   ~1/7 of height
    torso (box)                      ~1/3
    upper arm + forearm (boxes)      two per side, thin
    thigh + shin (boxes)             two per side
    feet (thin boxes)

Skin tone on head and hands, cloth colour on the rest. Facing is the body box's
rotation — get that right and the performance reads. Do not model fingers,
faces, hair strands, clothing folds or shoes. The named `rig` joints exist so a
shot can rotate them; the shot itself only needs rotations that are visible in
silhouette (lean, turn, reach, sit, raise an arm).

## Motion

Two things must be unmistakable in the proxy: **the camera's path** and **the
subject's path**. Animate them with plain arithmetic over the shot's local time —
`t01 = local / shotSeconds`, then lerp, ease, or a sine. A 10-second shot contains
one readable move, maybe two. Do not add secondary motion (cloth sway, flicker,
dust); the video model invents those on its own, and your version competes with it.

## Review protocol — three renders, then deliver

1. Write the world (or the shot program).
2. `python render.py preview` once. Look at it.
3. Fix only what breaks the **blockout brief**: wrong place, wrong scale, a subject
   off-frame, a camera pointed at a wall, two locations overlapping, a character
   intersecting furniture. Do **not** fix lighting, colour, style or prettiness.
4. Render once more and look again.
5. Deliver.

That is two looks. If a third pass is tempting, the answer is to *simplify*, not
to refine. Write it down in `result.json` if something stays wrong.

## What costs you the most tokens (do not do it)

- Re-reading a file you just wrote to "check" it. You wrote it; trust it.
- Rendering the same view repeatedly while tweaking lights.
- Writing throwaway helper scripts (`_see.py`, `_audit.py`, `_aim.py`) that
  compute image statistics, ASCII previews or pixel audits of your render.
  Look at the image; that is the audit.
- Building geometry smoother than the brief, then "fixing" it.
- Iterating on a camera aim by trial and error instead of computing the look-at
  direction once with `camera.lookAt(target)` and moving on.
