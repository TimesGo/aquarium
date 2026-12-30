import { describe, expect, it } from 'vitest';
import { BufferAttribute, BufferGeometry, Matrix4 } from 'three/webgpu';
import { balance, canopy, curveAt, dayCurve, pearling, saturation, settle } from '../desktop/src/core/oxygen.js';
import { UNIT_M, WY } from '../desktop/src/dims.js';
import { canopyLight } from '../desktop/src/oxygen.js';
import { N, STRIDE, foliage, plant } from '../desktop/src/pearls.js';
import { planFor, PRESETS, toState } from '../desktop/src/light/presets.js';
import { channelTable } from '../desktop/src/light/rig.js';
import { lightAt } from '../desktop/src/light/schedule.js';

const tank = { litres:200, leaf:2.5, ground:0.53, vigor:0.95, fish:0.03 };

describe('溶氧', ()=>{
  it('饱和溶氧对得上手册：20 ℃ 约 9.1，25 ℃ 约 8.2 mg/L', ()=>{ expect(saturation(20)).toBeCloseTo(9.1,0); expect(Math.abs(saturation(25)-8.26)).toBeLessThan(0.12); });
  it('光越强产氧越多，但逐渐封顶；没光只耗氧；没有草不产不耗', ()=>{
    const m = [0,50,100,200,400].map(l=>canopy(tank, l).make); expect(m[0]).toBe(0);
    for(let i=1;i<m.length;i++) expect(m[i]).toBeGreaterThan(m[i-1]);
    expect((m[4]-m[3])/200).toBeLessThan(m[1]/50/2); expect(canopy(tank, 0).use).toBeGreaterThan(0); expect(canopy({ leaf:0, ground:1 }, 100)).toEqual({ make:0, use:0 });
  });
  it('叶子加倍，产氧不到加倍：下层叶子被挡住', ()=>expect(canopy({ ...tank, leaf:5 }, 100).make/canopy(tank, 100).make).toBeLessThan(1.5));
  it('一步走完和分成许多小步，结果相同', ()=>{ let a = 6; for(let i=0;i<600;i++) a = settle(a, 11, 0.5); expect(a).toBeCloseTo(settle(6, 11, 300),9); });
  it('亮灯能过饱和，一直黑着也不会低到伤鱼', ()=>{ expect(balance(tank, 120).rest).toBeGreaterThan(saturation()*1.1); expect(balance(tank, 0).rest).toBeGreaterThan(4); });
  it('冒泡要同时满足两件事：水里的氧过饱和，此刻有光', ()=>{ expect(pearling(12, 120)).toBeGreaterThan(0.7); expect(pearling(12, 0)).toBe(0); expect(pearling(7, 120)).toBe(0); });
  it('一天的曲线首尾相接，开灯前最低、关灯前后最高', ()=>{
    const c = dayCurve(tank, m=>m>=600 && m<1200 ? 120 : 0), at = m=>curveAt(c, m), all = [...c];
    expect(Math.abs(at(0)-at(1439.99))).toBeLessThan(0.01); expect(all.indexOf(Math.min(...all))*5).toBe(600); expect(all.indexOf(Math.max(...all))*5).toBe(1200);
    expect(at(-60)).toBeCloseTo(at(1380),6);
  });
});

describe('灯光到产氧', ()=>{
  const names = ['white','red','green','blue','moon'], white = [1,0.955,0.875], def = { lamp:{ col:white }, water:{ sigma:[0.1,0.04,0.05] } };
  const at = canopyLight({ def, light:{ channels:names, table:()=>channelTable(names, white) }, top:1 }), of = id=>at(toState(PRESETS.fresh[id], names));
  it('日光、水草灯落在草缸常见的强光范围，黄昏不到一半，夜灯不够草自己用', ()=>{
    for(const id of ['day','plant']){ expect(of(id)).toBeGreaterThan(60); expect(of(id)).toBeLessThan(300); }
    expect(of('dusk')).toBeLessThan(of('day')*0.5); const n = canopy(tank, of('night')); expect(n.make).toBeLessThan(n.use); expect(pearling(12, of('night'))).toBeLessThan(0.04);
  });
  it('总亮度成正比，关掉分区就少一截，全黑为零', ()=>{
    const s = toState(PRESETS.fresh.day, names), full = at(s); expect(at({ ...s, master:0.5 })/full).toBeCloseTo(0.5,6); expect(at({ ...s, zones:[1,0,1] })).toBeLessThan(full*0.7); expect(at({ ...s, master:0 })).toBe(0);
  });
  it('跟随时间：下午冒泡，深夜和刚开灯时不冒', ()=>{
    const plan = planFor('fresh'), light = m=>at(toState(lightAt(plan, m), names)), c = dayCurve(tank, light), foam = m=>pearling(curveAt(c, m), light(m));
    expect(foam(17*60)).toBeGreaterThan(0.3); expect(foam(2*60)).toBe(0); expect(foam(10*60+10)).toBe(0); expect(foam(17*60)).toBeGreaterThan(foam(11*60+30));
  });
});

describe('冒泡的叶片', ()=>{
  const geo = new BufferGeometry(); geo.setAttribute('position', new BufferAttribute(new Float32Array([-0.1,0.9,0, 0.1,0.9,0, 0,1,0.1]),3)); geo.setIndex([0,1,2]); geo.computeBoundingBox();
  const row = (x0, x1, o={}) => ({ geo, cover:1, vigor:1, amp:0.05, stiff:1.8, list:Array.from({ length:40 }, (_,i)=>({ m:new Matrix4().makeScale(0.6,0.6,0.6).setPosition(x0+(x1-x0)*i/39, 0.3, 0.2), a:[0.3,0.6,1,0.5] })), ...o });
  const run = (leaves, roof=()=>-9, seed=5)=>{ const out = new Float32Array(N*STRIDE), n = plant(out, leaves, roof, seed); return { n, out, x:Array.from({ length:n }, (_,i)=>out[i*16]) }; };
  it('都落在叶片上，门槛从小到大，数值都有限，同一口缸每次一样', ()=>{
    const { n, out } = run([row(-1.5,1.5)]); expect(n).toBeGreaterThan(1000); expect(out.every(Number.isFinite)).toBe(true); expect(out).toEqual(run([row(-1.5,1.5)]).out);
    for(let i=0;i<n;i++){ expect(out[i*16+1]).toBeGreaterThan(0.8); expect(out[i*16+1]).toBeLessThan(WY); if(i) expect(out[i*16+7]).toBeGreaterThanOrEqual(out[i*16-9]); expect(out[i*16+4]).toBeGreaterThan(out[i*16+5]); }
  });
  it('水里大多是空的：同时上升的平均不过二十颗，连着冒的那几处大半时间歇着', ()=>{
    const { n, out } = run([row(-1.5,1.5)]); let rising = 0, quiet = 0; const T = 600;
    for(let t=0;t<T;t++){ let burst = 0; for(let i=0;i<n;i++){ const [,y,,ph,per,grow,r] = out.subarray(i*STRIDE), free = ((ph+t/per)%1)*per-grow; if(free>0 && free*20*(1-Math.exp(-r*2*UNIT_M*1000/1.25))/100/UNIT_M<WY-y){ rising++; if(grow<1) burst++; } } if(!burst) quiet++; }
    expect(rising/T).toBeGreaterThan(2); expect(rising/T).toBeLessThan(20); expect(quiet/T).toBeGreaterThan(0.5);
  });
  it('头顶有木石的叶子不冒，慢生草冒得少', ()=>{
    expect(Math.min(...run([row(-1.5,1.5)], x=>x<0 ? 1.5 : -9).x)).toBeGreaterThanOrEqual(0);
    const { x } = run([row(-1.5,-0.2,{ vigor:0.35 }), row(0.2,1.5)]); expect(x.filter(v=>v<0).length/x.length).toBeLessThan(0.4);
  });
  it('没有草的缸返回 0，叶面积按缩放的平方算', ()=>{ expect(run([]).n).toBe(0); const a = foliage([row(-1,1)]).leaf, b = foliage([row(-1,1,{ cover:0.5 })]).leaf; expect(b/a).toBeCloseTo(0.5,9); });
});
