/* 追食：给每条想吃的鱼定目标和下一步的速度。只改速度，转身快慢、避障和碰撞仍由原来的模拟管
 * 共用的 FishSim 只把鱼往最近的饵料拉，不管转不转得过来：小鱼全速冲过头，绕着饵料打转，十秒里六成时间背对着它。
 * 这里按吻端而不是鱼心对准，背对时先慢下来转身，靠近再收速。 */
import { MathUtils, Vector3 } from 'three';
import { fearAt } from './attention.js';

const nose = new Vector3(), face = new Vector3(), dir = new Vector3(), way = new Vector3();
/** 底栖鱼也吃沉到底的，其余只追到水层下缘再低一点 @param {any} spec */
export const reachLow = spec => spec.hug!=null ? -Infinity : spec.band[0]-0.05;

/** 这种鱼眼里的饵料。青麒麟不碰人工饲料，照常在砂面啄食；底栖鱼守在底下，等饵料落到离底两个半体长以内才去，不追到半空
 * 沉底片六秒足够落到底，那时还悬着的是搁在沉木、石头上了，也去吃
 * @param {any} spec @param {any[]} pellets @param {(x:number,z:number)=>number} ground */
export function edible(spec, pellets, ground){
  if(!pellets.length || spec.hug==null) return pellets;
  return spec.id==='mandarin' ? [] : pellets.filter(({ p, bottom, age })=>p.y-ground(p.x,p.z)<spec.L*2.5 || (bottom && age>6));
}

/** 挑目标：近的优先，正前方的占便宜，已经有同伴去的往后排，一撮食就散开吃而不是挤成一团
 * @param {Vector3} at @param {Vector3} ahead @param {any[]} pellets @param {any} spec @param {Map<any,number>} taken @param {any} [last] @param {any} [field] @param {number} [size] */
export function choose(at, ahead, pellets, spec, taken, last=null, field=null, size=1){
  const low = reachLow(spec), bottom = spec.hug!=null; let best = null, cost = spec.senseR;
  for(const p of pellets){
    if(p.eaten || p.p.y<low || (p.bottom && !bottom)) continue;
    const d = way.subVectors(p.p, at).length(); if(d>=spec.senseR) continue;
    let c = d*(1.25-0.25*way.dot(ahead)/Math.max(d,1e-4))*(1+0.45*(taken.get(p) ?? 0))*(p===last ? 0.78 : 1);
    if(field?.count && !bottom && d>spec.L*size*0.20 && d<spec.L*size*2.2){
      // 石头边有时只有嘴能伸过去。按这尾的实际身高试放鳃后最宽处，留不下身子就先追旁边的。
      const back = 0.32*spec.L*size/d, h = spec.H*size;
      const room = field.dist(p.p.x-way.x*back,p.p.y-way.y*back,p.p.z-way.z*back);
      c += h*1.6*(1-MathUtils.smoothstep(room,0.18*h,0.60*h));
    }
    if(c<cost){ cost = c; best = p; }
  }
  return best;
}

function ready(view,sim,i,ctx){
  return view.attention[i].watchingFood && ctx.sleep<=0.35 && fearAt(view,i,ctx.fear)<0.15 &&
    sim.gulpCool[i]<=0 && !sim.still[i] && !sim.rest?.[i]?.on &&
    !sim.breath?.[i]?.mode && !sim.thread[i]?.mode && view.ok[i] && view.press[i]<=0.1;
}

/** 积分前只向上一帧选定的那粒发力，不能按鱼心追另一粒再靠吻端纠正。 */
export function approachFood(view,sim,ctx,dt){
  const { spec } = view;
  if(ctx.appetite<=0.02) return;
  for(let i=0;i<spec.count;i++){
    const meal = view.attention[i].prey;
    if(!meal || meal.eaten || !ctx.pellets.includes(meal) || !ready(view,sim,i,ctx)) continue;
    view.facing(sim,i,face);
    view.mouth(sim,i,face,nose);
    const d = dir.subVectors(meal.p,nose).length(), L = spec.L*sim.growth[i];
    if(d<L*0.05) continue;
    dir.divideScalar(d);
    const run = MathUtils.smoothstep(d,L*0.05,L*0.66);
    const power = 2.6*(0.35+0.65*run)*(0.56+0.44*Math.max(0,dir.dot(face)));
    sim.vel[i].addScaledVector(dir,power*dt);
  }
}

/** @param {any} view FishState @param {any} sim FishSim @param {any} ctx @param {number} dt */
export function pursue(view, sim, ctx, dt){
  const spec = view.spec, taken = ctx.claims ?? new Map();
  for(let i=0;i<spec.count;i++){
    if(!ready(view,sim,i,ctx)) continue;
    view.facing(sim, i, face); view.mouth(sim, i, face, nose);
    const a = view.attention[i];
    const p = a.prey = choose(nose, face, ctx.pellets, spec, taken, a.prey, view.space.field, sim.growth[i]);
    if(!p) continue;
    a.target = p.p;
    taken.set(p, (taken.get(p) ?? 0)+1);
    const d = dir.subVectors(p.p,nose).length();
    if(d<1e-4) continue;
    // 预判普通饵的下落量。到嘴边时缩短预判，仍须由实际吻端接住；沉底片不外推到砂下。
    const L = spec.L*sim.growth[i], sink = p.bottom ? 0 : MathUtils.clamp(-(p.v?.y ?? 0),0,spec.maxSpeed*0.52);
    const lead = Math.min(d/spec.maxSpeed,0.9/(spec.turn || 3.2));
    dir.y -= sink*lead;
    dir.normalize();
    // 正对着就全速，侧着、背着先慢下来，转弯半径跟着变小；最后一个体长按距离收速，不冲过头
    const c = MathUtils.clamp(dir.dot(face),0,1), run = spec.maxSpeed*(0.26+0.74*c*c);
    const approach = MathUtils.smoothstep(d,0,L*a.stop);
    const v = Math.min(run,spec.minSpeed*0.76+approach*spec.maxSpeed);
    // 刹车相对饵而非水体，留一部分下潜速度，避免慢鱼刚好停在饵上方。
    dir.multiplyScalar(v);
    dir.y -= sink*(1-approach)*MathUtils.smoothstep(nose.y-p.p.y,-L*0.16,L*0.12);
    const k = a.rate+(1-approach)*12;
    sim.vel[i].lerp(dir,1-Math.exp(-dt*k));
  }
}
