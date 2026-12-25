// Shared proxy builder. Humans use a simple upright marker. Rigid subjects
// keep their actual silhouette and ground contact without acquiring human features.
// Empty joints keep the same shot interface for both forms.

export const DEFAULT_HEIGHT = 1.75;

export function figure(THREE, spec) {
  const H = spec.height || DEFAULT_HEIGHT;      // metres, from world.json
  if (spec.parts !== undefined) return rigidFigure(THREE, spec, H);
  const R = (spec.shoulderWidth || 0.24 * H) / 2;
  const HR = H / 15;                            // head radius
  const HEAD_Y = H - HR;                        // the top of the head is exactly H
  const BODY = HEAD_Y - HR;                     // body meets the head's lower edge

  const cloth = new THREE.MeshStandardMaterial({ color: spec.cloth ?? 0x8a8a8a, roughness: 0.9 });
  const skin = new THREE.MeshStandardMaterial({ color: spec.skin ?? 0xc09a7e, roughness: 0.9 });
  const hair = new THREE.MeshStandardMaterial({ color: spec.hair ?? 0x2a2622, roughness: 0.95 });

  const root = new THREE.Group();
  root.name = spec.name || "character";

  const body = new THREE.Mesh(new THREE.CylinderGeometry(R, R, BODY, 12), cloth);
  body.position.y = BODY / 2;                   // feet on y = 0
  root.add(body);

  const head = new THREE.Mesh(new THREE.SphereGeometry(HR, 10, 8), hair);
  head.position.y = HEAD_Y;
  root.add(head);

  // A cylinder is rotationally symmetric, so one small box marks which way it faces.
  const nose = new THREE.Mesh(new THREE.BoxGeometry(0.05, 0.06, R * 0.55), skin);
  nose.position.set(0, HEAD_Y - 0.01, HR * 0.88);
  root.add(nose);

  return handles(THREE, root, head);
}

function handles(THREE, root, head) {
  const empty = () => new THREE.Group();        // joint names kept; the limbs are not built
  return {
    root,
    rig: {
      root, head,
      hips: empty(), spine: empty(),
      upperArmL: empty(), upperArmR: empty(), forearmL: empty(), forearmR: empty(),
      thighL: empty(), thighR: empty(), shinL: empty(), shinR: empty(),
    },
  };
}

// Dimensions and centres are in metres. Local +Z faces forward, +Y points up.
function rigidFigure(THREE, spec, height) {
  if (!Array.isArray(spec.parts) || !spec.parts.length || spec.parts.length > 12) {
    throw new Error("A rigid proxy requires 1 to 12 parts");
  }
  const root = new THREE.Group();
  root.name = spec.name || "subject";
  const vector = v => Array.isArray(v) && v.length === 3 && v.every(Number.isFinite);
  for (const {size, center, color, axis} of spec.parts) {
    if (!vector(size) || !size.every(n => n > 0) || !vector(center)) {
      throw new Error("Each part needs a positive size and a center in metres");
    }
    const material = new THREE.MeshStandardMaterial({color: color ?? spec.cloth ?? 0x888888, roughness: 0.9});
    let geometry;
    if (axis === undefined) {
      geometry = new THREE.BoxGeometry(...size);
    } else {
      if (!["x", "y", "z"].includes(axis)) throw new Error("Cylinder axis must be x, y or z");
      geometry = new THREE.CylinderGeometry(0.5, 0.5, 1, 12);
      if (axis === "x") geometry.rotateZ(Math.PI / 2);
      if (axis === "z") geometry.rotateX(Math.PI / 2);
      geometry.scale(...size);
    }
    const mesh = new THREE.Mesh(geometry, material);
    mesh.position.fromArray(center);
    root.add(mesh);
  }
  const bounds = new THREE.Box3().setFromObject(root);
  if (Math.abs(bounds.min.y) > 0.001 || Math.abs(bounds.max.y - height) > 0.001) {
    throw new Error("Rigid proxy must span y=0 to its declared height");
  }
  return handles(THREE, root, new THREE.Group());
}
