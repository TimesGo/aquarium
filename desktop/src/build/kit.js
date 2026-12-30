/* 构建器共用：随机数、几何归位、TSL 噪声、硬景风化与湿润着色 */
import { Matrix4, Quaternion, Vector3, Euler } from 'three/webgpu';
import { dot, float, max, vec3, positionWorld, mix, pow, smoothstep, fract, sin, varying } from 'three/tsl';
import { WY } from '../dims.js';
import { F } from '../frame.js';

export const mulberry = s => () => { s = (s+0x6D2B79F5)|0; let t = Math.imul(s^s>>>15, 1|s); t = t+Math.imul(t^t>>>7, 61|t)^t; return ((t^t>>>14)>>>0)/4294967296; };
/** 把几何平移到以底面中心为原点 */
export function rooted(geo){ const g = geo.clone(); g.computeBoundingBox(); const b = g.boundingBox; g.translate(-(b.min.x+b.max.x)/2, -b.min.y, -(b.min.z+b.max.z)/2); g.computeBoundingBox(); return g; }
export const compose = (p, e, s) => new Matrix4().compose(new Vector3(...p), new Quaternion().setFromEuler(new Euler(...e,'YXZ')), Array.isArray(s) ? new Vector3(...s) : new Vector3(s,s,s));

/** 平滑三维值噪声（TSL） */
export const noise3 = p => {
  const i = p.floor(), f = p.fract(), w = f.mul(f).mul(float(3).sub(f.mul(2))), n = i.x.add(i.y.mul(57)).add(i.z.mul(113)).add(5000), h = o => fract(sin(n.add(o).mul(0.6180339)).mul(43758.5453));
  const x = (a,b) => mix(h(a),h(b),w.x);
  return mix(mix(x(0,1),x(57,58),w.y), mix(x(113,114),x(170,171),w.y), w.z);
};
/**
 * 硬景的水中观感：朝上的面落一层极薄的生物膜，凹缝积暗；水线以上先是毛细湿带、再干燥
 * 水下粗糙度压低：浸水的表面孔隙被填平，又有一层滑腻的生物膜，掠射角能看到柔和的湿光
 */
// 噪声比扫描网格的顶点间距粗得多，放在顶点上算，像素里只插值
export const aged = (s, o) => { const w = weathered(s, o); return { ...waterline(w), ao:s.ao, cavity:s.third, normal:s.normal }; };
/** 只做生物膜与积暗，还没分干湿：上面要再盖一层苔的，先盖完再交给 waterline。rough 是材质本身的，sub 是浸在水里的 */
export function weathered(s, { film=0.16, film_c=vec3(0.135,0.15,0.075), grime=0.35 }={}){
  const up = smoothstep(0.35, 0.95, s.normal.y), exposed = smoothstep(0.35, 0.75, s.third), k = F.weather;
  const patch = smoothstep(0.35, 0.75, varying(noise3(positionWorld.mul(5.5)).mul(0.6).add(noise3(positionWorld.mul(17)).mul(0.4))));
  let a = mix(s.albedo, film_c, up.mul(exposed.oneMinus().mul(0.5).add(0.5)).mul(patch).mul(film).mul(k));
  a = a.mul(mix(float(1), smoothstep(0.1, 0.55, s.third).mul(grime).add(1-grime), k));
  return { albedo:a, rough:s.rough, sub:s.rough.mul(0.62).add(0.02).sub(exposed.mul(0.10)) };
}
/** 常年泡在水里的石头长一层褐绿的藻，露出来的部分还是石头本色。没写 tone 就原样返回 @param {any} s @param {number[]} [tone] */
export const sunk = (s, tone) => tone ? { ...s, albedo:s.albedo.mul(mix(vec3(...tone), vec3(1), smoothstep(-0.07, 0.01, positionWorld.y.sub(WY).add(varying(noise3(positionWorld.mul(7))).sub(0.5).mul(0.08))))) } : s;
const LUMA = vec3(0.2126,0.7152,0.0722);
/**
 * 叶色提纯。AgX 往三个通道里互相掺白，照亮的绿叶会变淡、偏黄，红叶偏橙。这里在底色上先把彩度拉开，抵掉那一份。
 * 只认绿最大、蓝最小的绿和红明显占优的红；褐、灰、白的权重为 0，原样返回。场景没写 foliage 就不接进着色器
 * @param {any} c 底色 @param {{ k:number, warm?:number }} [o] k 彩度放大，warm 绿叶多反射一点红光，往嫩黄绿走 @param {number} [lo] 没写 foliage 时底色的下限
 */
export function leafy(c, o, lo=0.02){
  if(!o) return c.clamp(lo,0.8);
  const a = c.max(0.004).toVar(), l = dot(a, LUMA), span = (lo,hi,x) => smoothstep(lo, hi, x);
  const g = span(0.25,0.75,a.g.sub(a.b).div(a.g)).mul(span(0.06,0.30,a.g.sub(a.r).div(a.g))), r = span(0.35,0.65,a.r.sub(a.g).div(a.r)).mul(span(0.35,0.70,a.r.sub(a.b).div(a.r)));
  const v = mix(vec3(l), a, g.add(r.mul(0.5)).mul(o.k).add(1));
  return max(v.add(vec3(g.mul(a.g).mul(o.warm ?? 0), r.mul(a.r).mul(-0.03), 0)).mul(r.mul(-0.08).add(1)), 0.003).min(0.8);
}
/** 石木底色的明暗差：绕自身平均亮度拉开，缝更深、白筋更亮，色相不变 @param {any} c @param {number} mid 平均亮度（线性） @param {number} [k] 指数，1 = 原样 */
export const punched = (c, mid, k=1) => k===1 ? c : c.mul(pow(dot(c, LUMA).max(1e-3).div(mid), float(k-1)).clamp(0.2,3));
/** 干 / 湿 / 浸没：木、石、苔、器物共用这一条水线，最后一步才套上。pale = 干透后的提亮 */
export function waterline({ albedo, rough, sub }, pale=1.28){
  const wl = positionWorld.y.sub(WY).sub(varying(noise3(positionWorld.mul(9))).sub(0.4).mul(0.11)), dry = smoothstep(0.03, 0.20, wl), band = smoothstep(-0.002, 0.004, positionWorld.y.sub(WY)).mul(dry.oneMinus());
  const a = mix(albedo.mul(mix(float(1), float(0.56), band)), albedo.mul(pale), dry);
  return { albedo:mix(a, vec3(0.8,0.02,0.02), band.mul(F.wetline)), rough:mix(mix(sub, rough.mul(0.35).add(0.05), band), rough.mul(1.05), dry).clamp(0.05,1) };
}
