// @ts-check
import * as THREE from 'three';
import { random } from './random.js';

/* ================================================================
 * 物种习性（纯逻辑，Node 可测；FishSim 按物种字段调用）
 *  breathe（迷鳃鱼：斗鱼、丽丽）：每隔半分钟到一分钟浮到水面吞一口气（水面泛起一圈涟漪），再回到原来的水层
 *  thread（所有鱼）：缸里有拱洞（礁拱、石桥）时，隔一两分钟游到洞口穿过去，到另一侧再归队
 * ================================================================ */

const _d = new THREE.Vector3();
const clamp = (/** @type {number} */ v, /** @type {number} */ a, /** @type {number} */ b) => v<a ? a : v>b ? b : v;

/** mode：0 平常 / 1 上浮中 / 2 在水面吞气 @typedef {{ t:number, mode:number }} BreathState */
/** @param {()=>number} [rng] @returns {BreathState} */
export function breathState(rng=random){ return { t:8+rng()*30, mode:0 }; }

/** 一帧换气逻辑：往 acc 里加上浮力，返回 true 表示正在换气（FishSim 把水层上限放到 surfaceY）
 * onGulp(p) 在嘴碰到水面的那一刻调用一次（涟漪/气泡）
 * @param {BreathState} b @param {THREE.Vector3} p @param {THREE.Vector3} v @param {THREE.Vector3} acc @param {number} dt
 * @param {number} surfaceY 换气时鱼心的高度 @param {boolean} calm 可以去换气（没受惊、没在抢食） @param {()=>number} rng
 * @param {((p:THREE.Vector3)=>void)|undefined} onGulp */
export function stepBreath(b, p, v, acc, dt, surfaceY, calm, rng, onGulp){
  if(b.mode===0){
    if((b.t-=dt)<=0){ if(calm){ b.mode = 1; b.t = 10; } else b.t = 3; }
    return false;
  }
  if(b.mode===1){
    acc.y += clamp((surfaceY-p.y)*5, 0.6, 3);
    acc.x -= v.x*0.3; acc.z -= v.z*0.3;          // 放慢但保留前进：斜着游上去
    if(p.y>=surfaceY-0.03){ b.mode = 2; b.t = 0.45; onGulp?.(p); }
    else if((b.t-=dt)<=0){ b.mode = 0; b.t = 20+rng()*30; }
    return true;
  }
  acc.y += (surfaceY-p.y)*6;
  if((b.t-=dt)<=0){ b.mode = 0; b.t = 25+rng()*40; v.y -= 0.12; }
  return true;
}

/** 可穿行的洞：中心、水平穿行方向（单位向量）、净宽、净高、半长（都是世界单位）
 * @typedef {{ c:THREE.Vector3, n:THREE.Vector3, w:number, h:number, len:number }} Passage */
/** mode：0 平常 / 1 游向洞口 / 2 正在穿 @typedef {{ t:number, mode:number, side:number, at:Passage|null }} ThreadState */
/** @param {()=>number} rng @returns {ThreadState} */
export function threadState(rng){ return { t:6+rng()*80, mode:0, side:1, at:null }; }

/** 鱼心在洞里能走的高度区间：上让拱顶、下让砂面各半个体高再留余量（拱顶有凹凸，多让一点）；lo>hi = 这条鱼过不去
 * @param {Passage} g @param {number} H @param {number} floor */
export function threadGap(g, H, floor){
  return { lo:Math.max(floor, g.c.y-g.h*0.5+H*0.5+0.02), hi:g.c.y+g.h*0.5-H*0.5-0.05 };
}
const THREAD_RANGE = 1.5, _goal = new THREE.Vector3();

/** 一帧钻洞逻辑。返回 0 = 没接管，1 = 游向洞口（调用方再叠加避障），2 = 正在穿（只听这里的）
 * @param {ThreadState} T @param {THREE.Vector3} p @param {THREE.Vector3} v @param {THREE.Vector3} acc @param {number} dt
 * @param {Passage[]} list @param {{ H:number, speed:number, floor:number, lim:{x:number,z:number} }} o H 体高；floor 鱼心允许的最低高度
 * @param {boolean} calm 可以去玩（没受惊、没在抢食 / 休息 / 换气） @param {()=>number} rng */
export function stepThread(T, p, v, acc, dt, list, { H, speed, floor, lim }, calm, rng){
  // 布景改了（洞没了）或受打扰：放弃，过会儿再说
  if(T.mode && (!calm || !T.at || !list.includes(T.at))){ T.mode = 0; T.at = null; T.t = 8+rng()*20; }
  if(!T.mode){
    if((T.t -= dt)>0) return 0;
    T.t = 3;
    if(!calm) return 0;
    const fits = (/** @type {Passage} */ g) => { const { lo, hi } = threadGap(g, H, floor); return lo<=hi; };
    const ok = list.filter(g => g.w>H*1.1+0.08 && fits(g) && Math.hypot(g.c.x-p.x, g.c.z-p.z)<THREAD_RANGE);
    if(!ok.length) return 0;
    T.at = ok[Math.floor(rng()*ok.length)];
    T.side = (p.x-T.at.c.x)*T.at.n.x+(p.z-T.at.c.z)*T.at.n.z>=0 ? 1 : -1;
    T.mode = 1; T.t = 9;
  }
  const g = /** @type {Passage} */ (T.at), s = T.mode===1 ? T.side : -T.side;
  const { lo, hi } = threadGap(g, H, floor), y = clamp(g.c.y, lo, Math.max(lo, hi));
  _goal.copy(g.c).addScaledVector(g.n, s*(g.len+0.16)); _goal.y = y;
  _goal.x = clamp(_goal.x, -lim.x, lim.x); _goal.z = clamp(_goal.z, -lim.z, lim.z);
  const dist = p.distanceTo(_goal);
  if(T.mode===2){ _goal.x += (g.c.x-p.x)*Math.abs(g.n.z)*0.8; _goal.z += (g.c.z-p.z)*Math.abs(g.n.x)*0.8; }   // 穿行时往洞的中线靠
  _d.subVectors(_goal, p).normalize();
  acc.copy(_d).multiplyScalar(speed).sub(v).multiplyScalar(T.mode===1 ? 2.2 : 3.5);
  const along = ((p.x-g.c.x)*g.n.x+(p.z-g.c.z)*g.n.z)*T.side;
  if(T.mode===1){
    if(dist<0.11 && Math.abs(p.y-y)<0.035){ T.mode = 2;   // 高度对准了才进洞，免得背鳍擦着拱顶
      T.t = 6; }
    else if((T.t -= dt)<=0){ T.mode = 0; T.at = null; T.t = 15+rng()*40; return 0; }
  } else if(along<-g.len-0.04 || (T.t -= dt)<=0){ T.mode = 0; T.at = null; T.t = 60+rng()*110; }
  return T.mode;
}
