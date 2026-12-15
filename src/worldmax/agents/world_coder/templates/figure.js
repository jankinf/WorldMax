// The world's one character builder: a blockout proxy player.
//
// A blockout is not the film. A photoreal model repaints every frame afterwards and
// keeps only where things are, how big they are and when they move — so a cast member
// is a real-scale cylinder with a head sphere and a nose box, and nothing else.
// Articulated limbs, hands and feet are erased by the repaint and cost tokens to
// author, so they are deliberately absent: the named joints exist as empty groups so
// a shot program can still rotate them, but rotating an empty group moves nothing.
//
// The pipeline owns this file. Do not edit it and do not write another character
// builder: pass height, shoulder width and flat colours to this function.

export const DEFAULT_HEIGHT = 1.75;

export function figure(THREE, spec) {
  const H = spec.height || DEFAULT_HEIGHT;      // metres, from world.json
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
