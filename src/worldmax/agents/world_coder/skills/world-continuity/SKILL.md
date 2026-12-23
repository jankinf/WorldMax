---
name: world-continuity
description: Global management for a long film's world. States that the world is one continuous space shared by every shot, that story progression lives in switchable states and times of day rather than new geometry, that marks and cameras are the vocabulary every shot stages into, and that the world is frozen while shots are staged. Read before building or revising the world.
tools: ["read"]
---

# SKILL: World Continuity (Long-Form World Management)

## Objective
Maintain one world that every shot of the film is staged inside. A single clip needs
one camera path; a film needs a place that stays the same place, and a story that
changes through the same objects rather than through new ones.

## 1. One continuous space
- Every location occupies its **own region** of world space, and the regions never
  overlap. A later shot must be able to use the same place without the world moving it.
- The layout is fixed for the whole film: walls, doors, furniture and their distances
  stay where they were built. A shot may not need a room that does not exist; if the
  task's shot list asks for something, build it now, in world mode.
- Real-world scale throughout, in metres. Character heights come from the identity
  table; props and furniture are their real size. A wrong scale is inherited by every
  reference image and every clip that uses the place.

## 2. Story progression lives in states, not in new geometry
- A change the story makes to a place (a shelf emptied, debris, a window gone dark) is
  a **visibility toggle or a colour change** on geometry that already exists, exposed
  as a state id or a time-of-day label that `setState` / `setTimeOfDay` can switch.
- Implement every state and time of day the plot chain declares, and only those. A
  scene-dependent change forced into new geometry cannot be switched back, and later
  shots inherit it.
- Light is the film's clock: a fixed key and fill, varied by time of day, tells the
  audience where they are in the story without any new object.

## 3. Marks and cameras are the film's vocabulary
- A **mark** is a named standing spot a shot can put a character on. A **camera** is a
  named position, target and fov the storyboard can stage into. Every shot is written
  against these names, not against pixel positions.
- Register at least the minimum the brief asks for, and one camera per shot named
  `shot_<idx padded to three digits>`. A shot whose camera does not exist cannot be
  staged, and inventing one at staging time breaks continuity with the world.
- `establishing` must frame **every** mark of its location, from base to top. A camera that
  crops a subject's ground contact at the start of a shot makes every later frame drift.
- Name marks and cameras by what they are (`door`, `table_front`, `over_desk`), because
  the storyboard and the shot coder only ever see the names.

## 4. The world is frozen while shots are staged
- In `MODE: shot` the world is read-only. Do not edit a world module, a mark, a camera
  or a state to make one shot work; the pipeline restores what you changed.
- If a shot genuinely needs something the world lacks, add a **new** module and list it
  in `patch.json`. The pipeline commits it back for the shots that follow, so it must
  be consistent with the world as built.

## 5. Continuity across cuts
- A character keeps the same height and the same requested facing conventions from shot
  to shot; a prop keeps the same size and rest position; a place keeps the same layout
  and the same light for the same time of day.
- When a shot continues the previous one, start from the previous proxy's last frame:
  same positions, poses and camera. When it cuts to another angle of the same moment,
  keep every character's position, facing and pose, and change only the camera.
- Anything that must not change between shots belongs in the world or in a state, never
  in a single shot's program.
