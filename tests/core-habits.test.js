import { describe, it, expect } from 'vitest';
import * as THREE from 'three';
import { breathState, stepBreath } from '../desktop/src/core/habits.js';

const seq = () => { let s = 11; return () => ((s = (s * 16807) % 2147483647) / 2147483647); };
describe('迷鳃鱼换气', () => {
  it('到点上浮，嘴碰到水面时回调一次，然后回到平常', () => {
    const rng = seq(), b = breathState(rng);
    b.t = 0.01;
    const p = new THREE.Vector3(0, 1.2, 0), v = new THREE.Vector3(), acc = new THREE.Vector3();
    let gulps = 0, rose = false;
    for (let t = 0; t < 8; t += 1 / 60) {
      acc.set(0, 0, 0);
      const on = stepBreath(b, p, v, acc, 1 / 60, 1.8, true, rng, () => gulps++);
      if (on) rose = true;
      v.addScaledVector(acc, 1 / 60).multiplyScalar(0.98); p.addScaledVector(v, 1 / 60);
      p.y = Math.min(p.y, 1.8);
    }
    expect(rose).toBe(true);
    expect(gulps).toBe(1);
    expect(b.mode).toBe(0);
    expect(b.t).toBeGreaterThan(10);
  });
});
