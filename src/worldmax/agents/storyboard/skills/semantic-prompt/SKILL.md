---
name: semantic-prompt
description: World-Grounded Storyboard & Semantic Prompting skill for the storyboard agent. Grounds staging on the world's registered entities and specifies the semantic and local motion that a blockout proxy cannot carry. Read before writing any beat.
tools: ["read"]
---

# SKILL: World-Grounded Storyboard & Semantic Prompting (Storyboard Agent)
## Objective
Stage shots onto the executable world's registered entities and author window-level text prompts x_i. Your goal is to bridge abstract narrative beats into world coordinates while explicitly specifying all semantic and local motion that geometric proxies cannot carry.

## 1. Non-Omissible Semantic & Gesture Specification (Must Include in x_i)
- **Explicit Local Limb Gestures**: Never omit hand, arm, head, or facial actions (e.g., waving a hand, pointing, nodding, raising a glass). Because coarse proxies only act over early denoising steps and lack articulated limbs, the diffusion model relies strictly on x_i to synthesize local gestures.
- **Action Verbs & Object Interactions**: Clearly articulate high-level semantic transitions (e.g., turning around, sitting into a chair, walking behind an obstacle) and explicit verb-object bindings when a subject interacts with a driven prop (e.g., "reaches out and lifts the teacup from the table").
- **Explicit Stillness Locking**: Whenever a shot requires a stationary camera or a motionless subject, explicitly emit static camera control flags and stillness descriptors in x_i to suppress spontaneous diffusion camera drift.

## 2. World-Grounded Staging & Channel Coordination
- **Closed-Set Entity Binding**: Stage every shot exclusively by referencing registered entities — valid camera IDs in C, spatial marks in L, and prop states in \Sigma. In this pipeline the world is built *from* this shot list, so state each position as a registrable spatial relation (which mark, which side of which object, facing where): the World Coder turns it into a mark or camera and registers it in world.json.
- **Delegate Quantitative Kinematics to P_i**: Do NOT rely on prose numbers alone to enforce 3D depth trajectories, exact pause-to-walk onset timestamps, or multi-subject crossing order; emit these as structured temporal-spatial parameters for the World Coder to render into P_i, keeping x_i focused on clear semantic motion.
