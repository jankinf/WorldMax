---
name: blockout
description: Blockout proxy authoring for the world coder. States which spatiotemporal quantities must be computed in code (3D root trajectories and depth, motion onsets and pauses, camera extrinsics and crossings, driven props) and which must be geometrically abstracted (L0 subject proxies, flat-coloured primitives, no limb gestures). Read before writing any scene code.
tools: ["read"]
---

# SKILL: Blockout Proxy Authoring (World Coder Agent)

## Objective
Write executable Three.js scene modules and shot staging code to render the blockout proxy P_i. Your goal is to encode exact spatiotemporal constraints with minimal geometric complexity.

## 1. Mandatory Computed Quantities (Encode Precisely in Code)
- **3D Root Trajectories & Depth**: Explicitly interpolate (x, y, z) ground-plane paths for all moving subjects, especially motion along the camera depth axis (receding or approaching).
- **Exact Motion Onsets & Pauses**: Lock action start and stop timestamps to the global timeline Σ(t) (e.g., stand stationary during [0, t_0], initiate movement strictly at t = t_0).
- **Camera Extrinsics & Crossings**: Compute exact camera translation/rotation paths π_i(t) and preserve true 3D occlusion ordering when multiple subjects cross paths.
- **Driven Props**: If a story beat requires an object to be lifted, carried, or displaced, animate the prop's 3D bounding primitive along its target trajectory.

## 2. Mandatory Geometric Abstraction (Do NOT Over-Model)
- **L0 Character Proxies**: Use figure.js for every cast member. People use a vertical cylinder, head sphere and nose. For rigid nonhuman subjects use the parts option to preserve dimensions, contact and direction with simple boxes or cylinders. Never add a human head to an object. Do NOT construct articulated limbs, joints, or skeletal rigs.
- **Frame-0 Pose & Scale Integrity**: At frame 0 of each window, place all subject proxies at their exact ground-truth marks, heights, and facing directions, as P_i(0) serves as the geometric canvas for reference painting.
- **Flat-Colored Scene Primitives**: Model architectural layouts, occlusion pillars, and static furniture using flat-colored bounding boxes. Do NOT write procedural textures, fine surface meshes, or ornamental geometry (appearance is delegated to R_i).
- **No Local Limb Gestures**: Do NOT animate arm waving, hand gestures, or facial expressions in code (local semantics are delegated to text prompt x_i).
