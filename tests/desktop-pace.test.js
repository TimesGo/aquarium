// 主循环节拍：默认逐次刷新都画，限帧时挑最近的一次刷新，走的时间不多不少
import { describe, expect, it } from 'vitest';
import { CAPS, createCounter, pace } from '../desktop/src/pace.js';

/** 按 hz 刷新 sec 秒，jitter 是每次刷新时刻的零头（毫秒） */
const run = (/** @type {number} */ hz, /** @type {number} */ cap, sec=5, jitter=0) => {
  const clock = { last:0 }, dts = /** @type {number[]} */ ([]); for(let k=1;k<=hz*sec;k++){ const dt = pace(clock, k*1000/hz+(k%2 ? jitter : -jitter), cap); if(dt!==null) dts.push(dt); }
  return { n:dts.length/sec, sum:dts.reduce((a,b)=>a+b,0), min:Math.min(...dts.slice(1)), max:Math.max(...dts.slice(1)) };
};
describe('帧率节拍', () => {
  it('跟随显示器：60、144、160 都逐次画', () => { for(const hz of [60,144,160]){ const r = run(hz, 0); expect(r.n).toBeCloseTo(hz, 0); expect(r.max-r.min).toBeLessThan(1e-6); } });
  it('160 Hz 限 80：正好隔一次画一次，刷新时刻有零头也不乱', () => { for(const j of [0,0.4]){ const r = run(160, 80, 5, j); expect(r.n).toBeCloseTo(80, 0); expect(r.max).toBeLessThan(0.0135); } });
  it('160 Hz 限 60：平均 60，间隔只在两三次刷新之间换', () => { const r = run(160, 60); expect(r.n).toBeGreaterThan(59); expect(r.n).toBeLessThan(61); expect(r.min).toBeGreaterThan(0.012); expect(r.max).toBeLessThan(0.0195); });
  it('上限高过或等于刷新率时不丢帧', () => { expect(run(60, 80).n).toBeCloseTo(60, 0); expect(run(60, 60, 20).n).toBeCloseTo(60, 0); expect(run(59.94, 60, 20).n).toBeGreaterThan(59.5); expect(run(60.05, 60, 20).n).toBeGreaterThan(59.5); });
  it('走的时间等于过去的时间，限不限都一样', () => { for(const cap of CAPS) expect(run(160, cap).sum).toBeCloseTo(5, 1); });
  it('卡住后只走 0.05 秒，不倒退，也不连着补画', () => {
    const c = { last:0 }; pace(c, 10, 80); expect(pace(c, 900, 80)).toBe(0.05); expect(pace(c, 902, 80)).toBeNull();
    const d = { last:100 }; expect(pace(d, 98, 0)).toBe(0);
  });
  it('读数按实际画的帧算，停很久再回来重新数', () => {
    const c = createCounter(); let v = null; for(let k=0;k<=80;k++) v = c(k*1000/160) ?? v; expect(v).toBe(160); expect(c(9000)).toBeNull(); v = null; for(let k=1;k<=40;k++) v = c(9000+k*12.5) ?? v; expect(v).toBe(80);
  });
});
