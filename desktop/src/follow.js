/* ================================================================
 * 跟随一条鱼：镜头推近，之后一直跟着它平移。看的方向和远近仍归用户，拖动、滚轮照常。
 * 追的是折射后看上去的位置，不是鱼的真实坐标，否则隔着玻璃会偏。
 * 镜头始终留在水外：穿过玻璃的那一刻折射会突变，画面会跳
 * ================================================================ */
import { Spherical, Vector3 } from 'three';
import { HD, HW, OPEN, WY } from './dims.js';

/** 鱼长占画面宽度的几分之一；离玻璃、离水面最近多少；机位最低多高；俯角最陡到哪（再陡就钻进灯架） */
const SHARE = 1/6, AIR = 0.25, LIFT = 0.5, LOW = 0.12, STEEP = 1;
/** 跟稳以后镜头落后鱼多少秒，刚开始推近时放慢到多少秒，用几秒过渡；放手后几秒回到原机位 */
const LAG = 0.35, SOFT = 0.8, SETTLE = 2.5, HOME = 1.2;
const clamp = (v, a, b) => Math.min(b, Math.max(a, v)), smooth = x => x*x*(3-2*x);

/** 自然水域的注视点不出这片水。镜头平移和跟随共用一条 @param {any} def @returns {(t:Vector3)=>Vector3} */
export function rein(def){
  if(!OPEN) return t => t; const [x, z] = def.swim.pan ?? [def.swim.x, def.swim.z];
  return t => t.set(clamp(t.x,-x,x), clamp(t.y,WY-1,WY), clamp(t.z,-z,z));
}
/** 从注视点 t 往 u 方向退，至少退多远镜头才在水外 @param {{x:number,y:number,z:number}} t @param {{x:number,y:number,z:number}} u 单位向量，指向镜头 */
export function clear(t, u, open=OPEN){
  if(open) return u.y>1e-3 ? Math.max(0, (WY+LIFT-t.y)/u.y) : 0;
  const x = Math.abs(u.x)>1e-3 ? (HW+AIR-t.x*Math.sign(u.x))/Math.abs(u.x) : Infinity, z = u.z>1e-3 ? (HD+AIR-t.z)/u.z : Infinity, d = Math.min(x, z);
  return Number.isFinite(d) ? Math.max(0, d) : 0;
}
/** 临界阻尼：不过冲，步长变了轨迹也不变。返回新的差值，速度写回 v @param {number} gap 现在的差 @param {{ v:number }} s @param {number} time @param {number} dt */
export function settle(gap, s, time, dt){
  const w = 2/time, e = Math.exp(-w*dt), k = (s.v+w*gap)*dt; s.v = (s.v-w*k)*e; return (gap+k)*e;
}

/** @param {{ def:any, camera:any, controls:any, aim:{ value:number }, cut:()=>void, seen:(p:any)=>number[], onHome?:()=>void }} o
 *  aim 对焦视距，0 是自动；cut 丢掉历史帧；seen 鱼看上去在哪；onHome 回到原机位时叫一声 */
export function createFollow({ def, camera, controls, aim, cut, seen, onHome }){
  const still = matchMedia('(prefers-reduced-motion:reduce)'), hold = rein(def), t = controls.target, to = new Vector3(), u = new Vector3(), sph = new Spherical(), from = new Spherical(), start = new Vector3();
  const slow = [{ v:0 },{ v:0 },{ v:0 }], zoom = { v:0 };
  let on = /** @type {{ school:any, i:number }|null} */ (null), home = /** @type {any} */ (null), back = 0, age = 0, want = 0, last = 0, low = 0, out = false;
  /** 按注视点、方向和距离摆镜头 @param {number} d */
  const put = d => { camera.position.copy(t).addScaledVector(u, d); camera.updateMatrixWorld(); last = d; };
  const free = yes => { controls.enableRotate = controls.enableZoom = yes; };

  /** @param {{ school:any, i:number }} hit */
  function begin(hit){
    if(!home) home = { pos:camera.position.clone(), tgt:t.clone(), low:controls.minPolarAngle, high:controls.maxPolarAngle, pan:controls.enablePan };
    const { spec, sim } = hit.school; on = hit; back = age = 0; zoom.v = 0; for(const s of slow) s.v = 0; free(true); controls.enablePan = false;
    last = u.subVectors(camera.position, t).length(); u.divideScalar(last); out = last>=clear(t, u); low = Math.acos(clamp(u.y,-1,1));
    want = Math.min(last, Math.max(controls.minDistance, spec.L*sim.growth[hit.i]/SHARE/(2*Math.tan(camera.fov*Math.PI/360)*camera.aspect)));       // 已经凑得更近就不往后退
    if(still.matches) cut();
  }
  function end(){
    if(!on) return; on = null; back = 1e-6; free(false); controls.minPolarAngle = home.low; controls.maxPolarAngle = home.high;
    from.setFromVector3(u.subVectors(camera.position, t)); start.copy(t); if(still.matches){ back = 1; cut(); }
  }
  function chase(dt){
    const { school, i } = /** @type {any} */ (on); to.fromArray(seen(school.sim.pos[i])); u.subVectors(camera.position, t); let d = u.length(); u.divideScalar(d);
    if(Math.abs(d/last-1)>1e-4){ want = d; zoom.v = 0; }                                             // 用户滚了滚轮：听他的
    const focus = to.clone(); hold(to); const snap = still.matches && age===0, ease = Math.min(1, age/SETTLE), time = SOFT+(LAG-SOFT)*smooth(ease), far = t.distanceTo(to)/(0.25*d), pace = time/(1+far*far); age += dt;      // 鱼猛冲时追得紧些，不让它出画
    if(snap) t.copy(to); else ['x','y','z'].forEach((k, n)=>{ t[k] = to[k]+settle(t[k]-to[k], slow[n], pace, dt); });
    d = snap ? want : want*Math.exp(settle(Math.log(d/want), zoom, time, dt)); const min = clear(t, u); if(d>=min) out = true; if(out) d = Math.max(d, min);
    put(d);
    if(!OPEN){ low += (STEEP-low)*(1-Math.exp(-dt/0.4)); controls.minPolarAngle = Math.max(home.low, Math.min(low, STEEP)); controls.maxPolarAngle = Math.min(home.high, Math.acos(clamp((LOW-t.y)/d,-1,1))); }       // 鱼贴着底时不钻到柜面以下
    aim.value = Math.max(0.05, -u.dot(focus.sub(camera.position)));
  }
  function retreat(dt){
    back = Math.min(1, back+dt/HOME); const e = smooth(back); sph.setFromVector3(u.subVectors(home.pos, home.tgt)); t.lerpVectors(start, home.tgt, e);
    sph.set(from.radius*(sph.radius/from.radius)**e, from.phi+(sph.phi-from.phi)*e, from.theta+(sph.theta-from.theta)*e); const d = sph.radius; u.setFromSpherical(sph).divideScalar(d); put(out ? Math.max(d, clear(t, u)) : d); camera.lookAt(t); aim.value = last;
    if(back<1) return; camera.position.copy(home.pos); t.copy(home.tgt); camera.lookAt(t); camera.updateMatrixWorld(); free(true); controls.enablePan = home.pan; aim.value = 0; back = 0; home = null; onHome?.();
  }
  return {
    begin, end, get fish(){ return on; }, /** 镜头还没回到原机位 */ get away(){ return !!home; },
    /** @param {any} hit */ is:hit => !!on && !!hit && on.school===hit.school && on.i===hit.i,
    /** @param {number} dt */ update(dt){ if(on) chase(dt); else if(back) retreat(dt); },
  };
}
