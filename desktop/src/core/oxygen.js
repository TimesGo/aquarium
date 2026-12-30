// @ts-check
/* ================================================================
 * 水里的溶氧（纯函数）：水草见光产氧，水草、鱼和底床一直耗氧，水面和空气交换把它往饱和值拉。
 * 单位：溶氧 mg/L，光强 PPFD µmol/m²/s，面积 m²，产耗 mg/h。系数取文献里沉水植物和草缸的常见范围，都是估算
 * ================================================================ */
import { clamp, lerp, sstep } from './utils.js';

/** 叶面光合：pmax 光饱和时每平方米叶每秒放多少 µmol 氧，ik 半饱和光强，dark 呼吸，k 一层叶子挡掉多少光（消光系数） */
export const LEAF = { pmax:4, ik:80, dark:0.28, k:0.7 };
/** 水面换气，每小时补回缺口的几成（过滤出水搅着水面）；鱼每千克每小时、底床每平方米每小时耗氧多少 mg */
export const TANK = { swap:0.25, fish:300, bed:40 };
const MG = 32e-3*3600;                                     // µmol/s → mg/h

/** 淡水在一个大气压下的饱和溶氧 @param {number} [celsius] */
export const saturation = (celsius=25) => 14.652+celsius*(-0.41022+celsius*(0.007991-celsius*0.000077774));

/** 一片水草的产氧与呼吸，mg/h。上层叶子挡住下层，所以按叶面积指数积分，叶子再多也只是趋近上限
 * @param {{ leaf:number, ground:number, vigor?:number }} plants leaf 叶面积，ground 占地，vigor 长势（慢生草低） @param {number} light 草丛顶上的 PPFD */
export function canopy({ leaf, ground, vigor=1 }, light){
  const { pmax, ik, dark, k } = LEAF; if(leaf<=0 || ground<=0) return { make:0, use:0 };
  const top = k*Math.max(0, light), make = vigor*pmax*ground/k*Math.log((ik+top)/(ik+top*Math.exp(-k*leaf/ground)));
  return { make:make*MG, use:vigor*dark*leaf*MG };
}

/** @typedef {{ litres:number, leaf:number, ground:number, vigor?:number, fish:number }} Water litres 水量，fish 鱼的总重（kg） */
/** 这样的光一直照下去，溶氧停在多少；以及此刻的产耗 @param {Water} w @param {number} light */
export function balance(w, light){
  const { make, use } = canopy(w, light), spend = use+w.fish*TANK.fish+w.ground*TANK.bed;
  return { make, spend, rest:Math.max(0, saturation()+(make-spend)/w.litres/TANK.swap) };
}
/** 光不变，过 minutes 分钟之后的溶氧。解析解，步子多大都一样 @param {number} mg @param {number} rest @param {number} minutes */
export const settle = (mg, rest, minutes) => rest+(mg-rest)*Math.exp(-TANK.swap*Math.max(0, minutes)/60);

/** 叶面冒泡的程度 0..1：水里的氧将近饱和，新放出来的溶不进去才成泡；灯一灭就没有新的了
 * @param {number} mg @param {number} light 草丛顶上的 PPFD */
export function pearling(mg, light){
  const net = LEAF.pmax*light/(light+LEAF.ik)-LEAF.dark;
  return sstep(0.97, 1.30, mg/saturation())*clamp(net/2.5, 0, 1);
}

const STEP = 5, DAY = 1440;
/** 按作息过日子，一天里每 5 分钟的溶氧。灯天天一样，从哪天算起都走到同一条曲线 @param {Water} w @param {(minute:number)=>number} lightOf @returns {Float32Array} */
export function dayCurve(w, lightOf){
  const n = DAY/STEP, out = new Float32Array(n), rest = Array.from({ length:n }, (_,i)=>balance(w, lightOf((i+0.5)*STEP)).rest);
  let mg = saturation(); for(let i=0;i<n*3;i++){ out[i%n] = mg; mg = settle(mg, rest[i%n], STEP); }
  return out;
}
/** @param {Float32Array} curve @param {number} minute */
export function curveAt(curve, minute){ const n = curve.length, x = ((minute/STEP)%n+n)%n, i = Math.floor(x)%n; return lerp(curve[i], curve[(i+1)%n], x-Math.floor(x)); }
