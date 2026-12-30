import { describe, it, expect, vi, afterEach } from 'vitest';
import * as THREE from 'three';

function mulberry32(a) {
  return () => { a |= 0; a = (a + 0x6D2B79F5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}
const BOX = { swim: { x: 2.13, z: 0.74 }, yCeil: 1.66, waterY: 1.84, glass: { x: 2.265, z: 0.865 } };
const ctxOf = (schools, t, extra = {}) => ({ obstacles: [], pellets: [], excite: 0, time: t, schools, appetite: 1, fear: 0, sleep: 0, ...extra });

afterEach(() => { vi.restoreAllMocks(); vi.resetModules(); });

describe('FishSim：无 WebGL 的鱼群模拟', () => {
  it('无渲染时能加鱼到上限、吃到饵料，游动不越界', async () => {
    vi.resetModules();
    vi.spyOn(Math, 'random').mockImplementation(mulberry32(7));
    const { FishSim } = await import('../desktop/src/core/fish-sim.js');
    const { speciesOf } = await import('../desktop/src/fish/species.js');
    const { createFishGrid, rebuildFishGrid } = await import('../desktop/src/core/steering.js');
    const sims = ['cardinal', 'panda', 'mandarin', 'pearl'].map(id => new FishSim({ ...speciesOf(id), count: 5 }, [], { ...BOX, capacity: 6 }));
    const panda = sims[1];
    expect(panda.addFish()).toBe(5);
    expect(panda.addFish()).toBe(-1);
    const grid = createFishGrid(0.7);
    const pellets = Array.from({ length: 8 }, (_, k) => ({ p: new THREE.Vector3(-1 + k * 0.3, 1.2, 0), eaten: false }));
    let eaten = 0;
    const feeder = { consume(p) { if (p.eaten) return false; p.eaten = true; pellets.splice(pellets.indexOf(p), 1); eaten++; return true; } };
    for (let k = 0; k < 600; k++) {
      rebuildFishGrid(grid, sims);
      for (const s of sims) s.step(1 / 60, ctxOf(sims, k / 60, { pellets, feeder, grid }));
    }
    expect(eaten).toBeGreaterThan(0);
    for (const s of sims) for (let i = 0; i < s.spec.count; i++) {
      const p = s.pos[i];
      expect(Number.isFinite(p.x + p.y + p.z)).toBe(true);
      expect(Math.abs(p.x)).toBeLessThanOrEqual(BOX.glass.x);
      expect(Math.abs(p.z)).toBeLessThanOrEqual(BOX.glass.z);
      expect(p.y).toBeLessThanOrEqual(BOX.waterY);
    }
  });
});
