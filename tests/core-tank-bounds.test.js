import { describe, it, expect } from 'vitest';
import * as THREE from 'three';
import { deriveBounds } from '../desktop/src/core/tank-bounds.js';
import { createFishGrid } from '../desktop/src/core/steering.js';

describe('大户外池塘的鱼群网格', () => {
  const b = deriveBounds({ W:13, H:3.4, D:9, glass:0, waterY:2.9 });

  it('大网格能查到默认缸网格装不下的邻居', () => {
    const grid = createFishGrid(0.7, b.grid);
    const A = new THREE.Vector3(4.2, 1, 2.4), B = new THREE.Vector3(4.5, 1, 2.5);
    const school = { id:'t' };
    grid.insert(school, 0, A);
    grid.insert(school, 1, B);
    let seen = 0;
    grid.forNeighbors(A, 0.8, () => { seen++; });
    expect(seen).toBe(2);
  });
});
