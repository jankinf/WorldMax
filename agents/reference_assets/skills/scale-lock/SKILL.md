---
name: scale-lock
description: Scale-Locked Reference Synthesis skill for the reference assets agent. Synthesizes the canonical asset library and window-specific reference images, restoring the intricate static appearance the blockout proxy omits while strictly preserving 3D spatial grounding. Read before synthesizing any reference image.
tools: ["read"]
---

# SKILL: Scale-Locked Reference Synthesis (Reference Assets Agent)
## Objective
Synthesize the canonical asset library Lib(W) and window-specific reference images R_i = Paint(P_i(0), Lib(W)). Your goal is to supply all intricate static 3D appearance omitted by the blockout proxy while strictly preserving 3D spatial grounding.

## 1. High-Fidelity Static Modeling Restoration
- **Character Identity & Wardrobe**: Render fine-grained facial structure, hairstyle, and complex garment geometry/textures (e.g., embroidery, fur, armor, accessories) consistently from Lib(W).
- **Materiality & Set Dressing**: Transform flat-colored proxy boxes into photorealistic architectural surfaces, lighting atmospheres, and detailed static props (e.g., carved stonework, foliage, tabletop items).
- **Zero Proxy Leakage**: Completely repaint over cylinder silhouettes and flat-shaded blockout surfaces so that no synthetic primitive artifacts remain visible in R_i.

## 2. Strict Geometric & Scale Alignment (Critical Interface Contract)
- **Frame-0 Spatial Grounding**: Generate R_i directly conditioned on the first rendered frame P_i(0) of the target window, preserving exact camera perspective, occlusion order, and subject facing direction.
- **Mandatory Scale-Locking**: Lock every repainted subject's bounding box to the ground-truth projection box of its corresponding cylinder in P_i(0) (enforcing a height ratio strictly within [0.98, 1.10]).
- **Foot-Contact Preservation**: Anchor the subject's feet to the exact ground contact coordinates of the cylinder base in P_i(0). Never allow the image generator to rescale distant subjects toward canonical portrait proportions.
