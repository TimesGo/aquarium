import { describe, it, expect } from 'vitest';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join, dirname, resolve, relative } from 'node:path';
import { fileURLToPath } from 'node:url';

// desktop/src 内不允许静态 import 循环（循环会让模块初始化顺序依赖调用时机，拆分时极易出错）

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '../desktop/src');

function graph() {
  const files = [];
  (function walk(d) {
    for (const f of readdirSync(d)) {
      const p = join(d, f);
      if (statSync(p).isDirectory()) walk(p); else if (p.endsWith('.js')) files.push(p);
    }
  })(ROOT);
  const g = new Map();
  for (const f of files) {
    const src = readFileSync(f, 'utf8');
    const deps = [];
    for (const m of src.matchAll(/^\s*(?:import|export)\s[^'"]*?from\s*['"](\.[^'"]+)['"]|^\s*import\s*['"](\.[^'"]+)['"]/gm)) {
      deps.push(resolve(dirname(f), m[1] ?? m[2]));
    }
    g.set(f, deps);
  }
  return g;
}

/** Tarjan 强连通分量：大小 >1 的分量就是循环 */
function cycles(g) {
  const idx = new Map(), low = new Map(), stack = [], on = new Set(), out = [];
  let i = 0;
  const visit = v => {
    idx.set(v, i); low.set(v, i); i++; stack.push(v); on.add(v);
    for (const w of g.get(v) ?? []) {
      if (!g.has(w)) continue;
      if (!idx.has(w)) { visit(w); low.set(v, Math.min(low.get(v), low.get(w))); }
      else if (on.has(w)) low.set(v, Math.min(low.get(v), idx.get(w)));
    }
    if (low.get(v) === idx.get(v)) {
      const c = []; let w;
      do { w = stack.pop(); on.delete(w); c.push(relative(ROOT, w).replaceAll('\\', '/')); } while (w !== v);
      if (c.length > 1) out.push(c.sort());
    }
  };
  for (const v of g.keys()) if (!idx.has(v)) visit(v);
  return out;
}

describe('模块依赖', () => {
  it('desktop/src 内没有静态 import 循环', () => {
    expect(cycles(graph())).toEqual([]);
  });

  it('core 只依赖 core，不反过来引用画面和界面', () => {
    const bad = [...graph()].filter(([f]) => relative(ROOT, f).startsWith('core')).flatMap(([f, deps]) => deps.filter(d => !relative(ROOT, d).startsWith('core')).map(d => `${relative(ROOT, f)} → ${relative(ROOT, d)}`));
    expect(bad).toEqual([]);
  });
});
