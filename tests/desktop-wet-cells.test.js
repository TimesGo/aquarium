// 自然水域挑焦散网格：水深先取成表。表只许多留格子，不许漏；也不许再逐步现算河床（溪流缸曾因此卡一分钟）
import { describe, expect, it, vi } from 'vitest';
vi.hoisted(()=>vi.stubGlobal('location', { search:'?scene=stream' }));
import { PlaneGeometry } from 'three/webgpu';
import { WY } from '../desktop/src/dims.js';
import { createTerrain } from '../desktop/src/terrain.js';
import { depthTable, wetCells } from '../desktop/src/waves.js';
import def from '../desktop/src/scenes/stream.js';

describe('焦散网格按水深取舍', () => {
  it('查表选出的格子包含逐点现算的全部，多留的不到 2%；河床只算一遍', () => {
    const t = createTerrain(def); let calls = 0; const depth = (/** @type {number} */ x, /** @type {number} */ z) => { calls++; return WY-t.bedY(x,z); };
    const { at, most } = depthTable(depth), g = new PlaneGeometry(1,1,60,42), once = calls; expect(once).toBeLessThan(6e5); expect(most).toBeGreaterThan(1);
    for(const thr of [0, 0.55, 1.1]){
      const a = [...(wetCells(g, depth, thr).index?.array ?? [])], b = new Set(wetCells(g, at, thr, most).index?.array ?? []);
      expect(a.length).toBeGreaterThan(0); expect(a.every(i=>b.has(i))).toBe(true);
      const n = wetCells(g, at, thr, most).index?.count ?? 0; expect(n).toBeGreaterThanOrEqual(a.length); expect(n).toBeLessThan(a.length*1.02+36);
    }
  });
});
