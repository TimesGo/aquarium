/* 桌面交互。敲击和逗鱼都从一个空间点发出；是否理会、先停多久由个体决定。
 * 只在建群时取自己的随机数。重放同一段操作，不改变巡游、找路和撒食的随机序列。 */
import { MathUtils, Quaternion, Vector3 } from 'three';
import { BITE_DUR } from '../core/fish-sim.js';
import { browse, survey } from './forage.js';
import { makeRng } from '../core/random.js';

const { smoothstep, clamp } = MathUtils;
const face = new Vector3(), nose = new Vector3(), dir = new Vector3(), inv = new Quaternion();

// 胆量中心、发现目标后先观察几秒、收速距离（体长）、收鳍和回身的响应率（1/s）。
// 这些是动画参数。掠食的灯鱼和贴沙啄食的鼠鱼即使体长相近，停顿、扑食、刹车也不同。
const HABIT = {
  cardinal:   [0.40, 0.12, 0.54, 16],
  tanichthys: [0.54, 0.09, 0.58, 17],
  rummy:      [0.35, 0.11, 0.49, 16],
  harlequin:  [0.47, 0.15, 0.63, 14],
  bitterling: [0.53, 0.18, 0.74, 12],
  guppy:      [0.73, 0.10, 0.52, 15],
  panda:      [0.46, 0.20, 0.63, 13],
  pearl:      [0.43, 0.38, 0.91,  7],
  angelfish:  [0.57, 0.32, 0.98,  7],
  koi:        [0.66, 0.28, 1.08,  6],
  gold:       [0.65, 0.23, 0.85,  8],
  ranchu:     [0.69, 0.29, 0.94,  7],
  clown:      [0.61, 0.16, 0.67, 12],
  chromis:    [0.38, 0.13, 0.56, 15],
  ytang:      [0.58, 0.20, 0.78, 10],
  btang:      [0.45, 0.24, 0.80, 10],
  mandarin:   [0.33, 0.43, 0.64,  9],
};

export function attention(id, cap, seed){
  const [bold, wait, stop, rate] = HABIT[id] ?? [0.5,0.2,0.75,10], rng = makeRng(751+seed*197);
  // 用等分布的错位，三条一群也能有胆大和谨慎的，增减条数时原来的个体不换性格。
  const start = rng();
  return Array.from({ length:cap }, (_,i)=>{
    const courage = clamp(bold+((start+i*0.61803399)%1-0.5)*0.76,0.05,0.96);
    return {
      courage, watch:wait*(1.25-0.62*courage+0.5*rng()), stop, rate, phase:rng(),
      alarm:0, light:0, seen:0, cool:0, busy:false, watchingFood:false, prey:null, target:null, brake:0, dip:0,
      ...(id==='mandarin' && { bed:null, level:0, slope:0, travel:0, blocked:false, patch:new Vector3() }),
      escape:new Vector3(), origin:new Vector3(), impact:0,
    };
  });
}

/** 一次敲击只作一次判断。逃离范围随胆量和水面大小变，外围只看一眼。 */
export function knock(view, sim, p){
  view.tap = p.clone();
  const { spec } = view;
  for(let i=0;i<spec.count;i++){
    const a = view.attention[i], rest = sim.rest?.[i];
    const r = (spec.senseR>3 ? 1.7 : 1)*(1.88-0.89*a.courage+Math.min(0.24,spec.L*0.4));
    const d = sim.pos[i].distanceTo(p)/r;
    a.alarm = 1-smoothstep(d,0.14,1);
    if(a.alarm<0.12) continue;
    view.calm[i] = 1;
    if(rest){
      rest.on = rest.dur = 0;
      rest.t = 6+6*a.phase;
    }
  }
}

/** 低于逃跑阈值仍可以转眼看。外部直接给 fear（验收的整群惊游）仍按原强度。 */
export function fearAt(view, i, fear){
  if(!view.tap) return fear;
  const w = view.attention[i].alarm;
  return w>=0.12 ? fear*w : 0;
}

/** 有效范围留一点回差，避免光点经过边缘时重复进行观察。light 取 -1 躲避、0 无视、1 观察、2 靠近。 */
function notice(a, light, p, spec, dt){
  if(!light || a.cool>0 || (spec.hug!=null && light.p.y>p.y+spec.L*1.6)) return 0;
  const d = light.p.distanceTo(p), r = light.range*(0.60+0.46*a.courage);
  if(d>r+(a.light ? 0.08 : 0)) return 0;
  a.seen += dt;
  if(a.courage<0.29 && d<r*(a.light===-1 ? 0.66 : 0.44)) return -1;
  if(a.seen<a.watch || a.courage<0.36 || d>r*(a.light===2 ? 1 : 0.86)) return 1;
  return 2;
}

/** 此处先定注意力，之后再动鳍、转身。暂时不能追时不截走正常的钻洞、换气、休息动作。 */
export function attend(view, sim, i, dt, ctx, free, food){
  const a = view.attention[i], p = sim.pos[i];
  const reef = view.forage && view.spec.id==='mandarin' && view.space.field.count;
  if(!reef && a.patch){ a.bed = null; a.travel = 0; }
  const ledgeNear = reef ? survey(view,sim,i,dt) : 0;
  a.cool = Math.max(0,a.cool-dt);
  const busy = !free || sim.thread?.[i]?.mode || ctx.sleep>0.35 || ctx.fear>0.05 || view.flee[i]<1.5;
  // 只在这尾第一次发现可吃的饵时停一下。沉底片要先落入鼠鱼的活动层。
  // 同一海葵的一对小丑鱼错峰出击。连续换饵仍沿用原有吞咽间隔。
  // 追食和近口吞咽分两步执行。惊逃、换气和钻洞时即使擦过一粒也不能吸入口中。
  a.busy = !!busy;
  const canSee = !!food && !busy;
  if(canSee && !a.watchingFood){
    const guard = view.spec.id==='clown' && i%2===1;
    sim.gulpCool[i] = Math.max(sim.gulpCool[i],a.watch+(guard ? 0.55 : 0.38*a.phase**2));
  }
  a.watchingFood = canSee;
  a.light = !busy && !food && !sim.biteT[i] ? notice(a,ctx.light,p,view.spec,dt) : 0;
  if(!a.light) a.seen = 0;
  if(!food || a.prey?.eaten || (a.prey && !ctx.pellets.includes(a.prey))) a.prey = null;
  a.target = view.tap && a.alarm>0 && ctx.shock>0.76 ? view.tap :
    busy ? null : food ? (a.prey ?? food).p : a.light ? ctx.light.p : null;

  const L = view.spec.L*sim.growth[i];
  if(reef) browse(view,sim,i,dt,!busy && !a.target);
  let stop = 0, dip = 0;
  if(!busy && a.target && (food || a.light>0)){
    // 从眼睛发现到身体跟上的短暂停顿，以及最后半个到一个体长的兜水减速。
    view.facing(sim,i,face);
    view.mouth(sim,i,face,nose);
    const d = nose.distanceTo(a.target);
    const run = Math.min(0.36*L,sim.spd[i]*0.10);
    stop = 1-smoothstep(d,L*0.14,L*a.stop+run);
    if((food && sim.gulpCool[i]>0) || a.light===1) stop = Math.max(stop,0.42);
  }else if(!busy && !a.target && view.forage && !a.travel){
    // 贴沙慢游时低头探底。鼠鱼成对短探，青麒麟悬停后单啄，趴下休息就停。
    const panda = view.spec.id==='panda', period = (panda ? 2.7 : 3.9)+a.phase*1.5;
    const wander = reef ? 0.075*Math.sin(0.85*ctx.time+5*a.phase) : 0;
    const cycle = ctx.time/period+a.phase+wander;
    const t = cycle-Math.floor(cycle);
    const close = reef ? ledgeNear : 1-smoothstep(p.y-view.space.ground(p.x,p.z),view.spec.H,view.spec.H*1.8);
    const peck = Math.max(0,1-Math.abs(t-0.47)/0.087,panda ? 0.81-Math.abs(t-0.60)/0.066 : 0);
    dip = peck*close*(1-smoothstep(sim.spd[i],0.34*L,1.2*L));
  }
  const to = Math.max(stop,dip*0.48,sim.biteT[i]>0 ? 0.96 : 0);
  a.brake += (to-a.brake)*(1-Math.exp(-dt*(to>a.brake ? a.rate : a.rate*0.52)));
  a.dip += (dip-a.dip)*(1-Math.exp(-dt*16));
}

/** 光点没有吸力。迎头才加速，转身时先减速，靠近后用当帧吻端判断轻啄。 */
export function followLight(view, sim, i, dt, light){
  const a = view.attention[i], v = sim.vel[i], { spec } = view;
  if(!a.light || dt<=0) return;
  if(a.light===1){
    if(a.seen<a.watch) v.multiplyScalar(Math.exp(-dt*2.3));
    return;
  }
  view.facing(sim,i,face);
  view.mouth(sim,i,face,nose);
  const d = dir.subVectors(light.p,nose).length(), L = spec.L*sim.growth[i];
  dir.divideScalar(Math.max(1e-5,d));
  if(a.light<0){
    dir.negate().setY(dir.y*0.35);
    v.lerp(dir.multiplyScalar(spec.maxSpeed*0.78),1-Math.exp(-dt*a.rate));
    return;
  }
  const c = clamp(dir.dot(face),0,1);
  // 最后一啄仍向前送吻。正面接近时留出克服水流的速度，偏头擦过时先收住再转。
  const reach = 1-smoothstep(d,0.12*L,L*a.stop);
  const speed = spec.maxSpeed*(0.18+0.76*c*c)*(1-0.60*reach);
  v.lerp(dir.multiplyScalar(Math.max(spec.minSpeed*0.6,speed)),1-Math.exp(-dt*a.rate*(0.78+0.74*reach)));
}

/** 鱼和同伴让完位后再确认接触，上一帧的嘴够到、这一帧已经错过时不能隔空点亮。 */
export function nipLight(view,sim,light){
  for(let i=0;i<view.spec.count;i++){
    const a = view.attention[i];
    if(a.light!==2 || a.cool>0 || sim.biteT[i]>0) continue;
    view.facing(sim,i,face);
    view.mouth(sim,i,face,nose);
    const d = dir.subVectors(light.p,nose).length();
    const L = view.spec.L*sim.growth[i], gap = d-(light.radius ?? 0.015);
    if(dir.dot(face)<-0.01*L) continue;
    // 够到前小幅开口，触到光球时开始合嘴。亮度变化与吸入动作共用同一接触帧。
    if(gap<L*0.22){
      const j = 4*i;
      view.jaw[j] = Math.max(view.jaw[j],0.78*(1-smoothstep(gap,L*0.02,L*0.22)));
    }
    if(gap>0.02*L) continue;
    sim.biteT[i] = BITE_DUR*0.70;
    a.cool = 0.86+1.38*(1-a.courage);
    light.nibble?.();
  }
}

/** 用渲染的四元数把目标转到头部坐标，回望时平滑交给原有扫视。xyz 为前/上/侧，w 为注意力。 */
export function focusOn(view, sim, i, dt, q){
  const f = view.focus, o = i*4, a = view.attention[i], peck = a.dip>0.06;
  if(!dt || (!a.target && !peck && f[o+3]===0)) return;
  if(a.target || peck){
    if(a.target){
      dir.subVectors(a.target,sim.pos[i]).applyQuaternion(inv.copy(q).invert());
      dir.x -= view.spec.L*sim.growth[i]*0.32;
      dir.normalize();
    }else dir.set(0.6,-0.8,0);
    const k = f[o+3]>0 ? 1-Math.exp(-dt*20) : 1;
    f[o] += (dir.x-f[o])*k;
    f[o+1] += (dir.y-f[o+1])*k;
    f[o+2] += (dir.z-f[o+2])*k;
  }
  f[o+3] += ((a.target ? 1 : a.dip)-f[o+3])*(1-Math.exp(-dt*(a.target ? 22 : 8)));
  if(f[o+3]<0.001) f[o+3] = 0;
}
