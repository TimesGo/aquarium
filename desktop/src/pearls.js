/* ================================================================
 * 水草冒泡：叶面挂着的小珠，长大后脱开、摇晃着升到水面；另有几处叶尖隔一阵连吐两三颗
 * 每颗的一生是时间的闭式函数（长大 → 上升 → 到水面破掉 → 重来），上一帧的位置同样可求。冒多少由 F.pearl 定
 * ================================================================ */
import { IcosahedronGeometry, InstancedBufferGeometry, InstancedInterleavedBuffer, InterleavedBufferAttribute, Mesh, Sphere, Vector3 } from 'three/webgpu';
import { attribute, float, fract, mix, normalGeometry, positionGeometry, screenCoordinate, sin, smoothstep, varying, vec2, vec3, vec4 } from 'three/tsl';
import { mergeVertices } from 'three/addons/utils/BufferGeometryUtils.js';
import { mergeVariants } from './batch.js';
import { HX, HZ, REACH, UNIT_M, WY } from './dims.js';
import { F } from './frame.js';
import { gMaterial, warpN } from './gbuffer.js';
import { makeRng } from './core/random.js';
import { swing } from './build/plants.js';

/** 挂在叶上的小珠、会连着冒的叶尖、一次最多几颗。照普通草缸的日常实拍定：叶上零星几颗，水里大多是空的，没有一直不断的泡串 */
const BEADS = 1800, TIPS = 8, CHAIN = 4;
export const N = BEADS+TIPS*CHAIN, STRIDE = 16;
const SEEN = 1.2;                                          // 挂珠的半径至少占这么多像素才画
const mm = d => d/1000/UNIT_M/2;                            // 直径（毫米）→ 半径（场景单位）
/** 静水里小气泡的上升速度（单位每秒）：直径 0.5 毫米约 7 厘米，1 毫米 11 厘米，2 毫米 16 厘米 */
const speed = r => 20*(1-Math.exp(-r*2*UNIT_M*1000/1.25))/100/UNIT_M;
const area = new Vector3(), pa = new Vector3(), pb = new Vector3(), pc = new Vector3();
const corners = (g, t) => { const i = g.index.array, p = g.attributes.position; pa.fromBufferAttribute(p,i[t*3]); pb.fromBufferAttribute(p,i[t*3+1]); pc.fromBufferAttribute(p,i[t*3+2]); };

/** 每种形状按 1 倍大小的叶面积（场景单位²），贴图镂空的部分扣掉 */
const sizes = new WeakMap();
function sizeOf(g){ let s = sizes.get(g); if(s===undefined){ s = 0; for(let t=0;t<g.index.count/3;t++){ corners(g,t); s += area.subVectors(pb,pa).cross(pc.clone().sub(pa)).length()/2; } sizes.set(g,s); } return s; }
/** 一批株的叶面积（m²） @param {import('./build/plants.js').Leaf} b */
const batchArea = b => { let k = 0; for(const { m } of b.list) k += Math.cbrt(Math.abs(m.determinant()))**2; return k*sizeOf(b.geo)*b.cover*UNIT_M*UNIT_M; };
/** 全缸的叶面积、按面积平均的长势与高度 @param {import('./build/plants.js').Leaf[]} leaves */
export function foliage(leaves){
  let leaf = 0, vigor = 0, top = 0; for(const b of leaves){ const a = batchArea(b); if(!a) continue; leaf += a; vigor += a*b.vigor; top += a*b.list.reduce((s,o)=>s+o.m.elements[13]+(b.geo.boundingBox?.max.y ?? 0)*Math.hypot(o.m.elements[4],o.m.elements[5],o.m.elements[6]),0)/b.list.length; }
  return leaf ? { leaf, vigor:vigor/leaf, top:top/leaf } : { leaf:0, vigor:0, top:0 };
}

/** 叶丛粗格：抽样统计每格有多少叶子，用来估一片叶子头顶和身前还隔着几层 */
const G = [92,37,36], cell = (/** @type {number} */ v, /** @type {number} */ lo, /** @type {number} */ span, /** @type {number} */ n) => Math.max(0, Math.min(n-1, Math.floor((v-lo)/span*n)));
/** 选好的叶片写进实例数组，返回颗数。头顶有木石挡着的不选，气泡不穿过去 @param {Float32Array} out @param {import('./build/plants.js').Leaf[]} leaves @param {(x:number,z:number)=>number} roof 某处硬景的最高点 @param {number} seed */
export function plant(out, leaves, roof, seed){
  const rng = makeRng(seed*97+13), use = leaves.filter(b=>b.list.length), acc = /** @type {number[]} */ ([]), p = new Vector3(); let sum = 0; for(const b of use) acc.push(sum += batchArea(b));
  out.fill(0); if(!sum) return 0;
  /** 按叶面积随手取一片叶子 */
  const pool = /** @type {any[]} */ ([]), dense = new Float32Array(G[0]*G[1]*G[2]), at = (x, y, z) => (cell(y,0,WY,G[1])*G[2]+cell(z,-HZ,2*HZ,G[2]))*G[0]+cell(x,-HX,2*HX,G[0]), S = 24000;
  for(let n=0;n<S;n++){
    const u = rng()*sum, b = use[Math.max(0, acc.findIndex(v=>v>=u))], o = b.list[Math.floor(rng()*b.list.length)]; corners(b.geo, Math.floor(rng()*b.geo.index.count/3));
    const y = (pa.y+pb.y+pc.y)/3, rise = y/(b.geo.boundingBox?.max.y || 1); p.copy(pa).add(pb).add(pc).divideScalar(3).applyMatrix4(o.m); dense[at(p.x,p.y,p.z)]++;
    if(rise>0.25 && Math.abs(p.x)<HX-0.02 && Math.abs(p.z)<HZ-0.02 && p.y<WY-0.06 && roof(p.x,p.z)<p.y+0.02) pool.push({ b, o, y, x:p.x, h:p.y, z:p.z, tip:rise });
  }
  // 一格里的叶面积指数：抽样数 × 每个样本代表的面积 ÷ 格子的底面积
  const lai = sum/S/((2*HX*UNIT_M/G[0])*(2*HZ*UNIT_M/G[2])), dy = WY/G[1], dz = 2*HZ/G[2];
  for(const s of pool){
    let up = 0, front = 0; for(let y=s.h+dy;y<WY;y+=dy) up += dense[at(s.x,y,s.z)]; for(let z=s.z+dz, y=s.h;z<HZ;z+=dz) front += dense[at(s.x,y,z)];
    s.w = s.b.vigor*Math.exp(-0.7*lai*up)*(0.15+0.85*Math.exp(-0.7*lai*front));                     // 从头顶漏下来的光决定放不放氧；埋在丛里看不见的只留一点
  }
  const cum = new Float64Array(pool.length); let all = 0; pool.forEach((s,i)=>{ cum[i] = all += s.w; }); if(!all) return 0;
  const spot = () => { const u = rng()*all; let lo = 0, hi = pool.length-1; while(lo<hi){ const c = (lo+hi)>>1; if(cum[c]<u) lo = c+1; else hi = c; } return pool[lo]; };
  const write = (i, s, phase, period, grow, r, gate) => {
    const e = s.o.m.elements, a = s.o.a, h = Math.max(0, Math.min(1.2, s.y)), k = a ? h**s.b.stiff*s.b.amp*a[2] : 0;
    out.set([s.x, s.h+r*0.8, s.z, phase, period, grow, r, gate, e[0]*k, e[1]*k, e[2]*k, a ? a[0]*6.2832 : 0, e[8]*k, e[9]*k, e[10]*k, h], i*STRIDE);
  };
  // 门槛从小到大排：冒得少时只提交前面几颗。成串的比挂珠晚出现，水里氧足了才有
  const items = /** @type {[any,number,number,number,number,number][]} */ ([]);
  for(let i=0;i<BEADS;i++){ const s = spot(), r = mm(0.6+1.5*rng()**2), up = (WY-s.h)/speed(r), grow = 300+600*rng(); items.push([s, rng(), up+grow, grow, r, 0.04+0.80*rng()]); }
  for(let i=0;i<TIPS;i++){
    let s = spot(); for(let k=0;k<3;k++){ const o = spot(); if(o.tip>s.tip) s = o; }                   // 连着冒的多在叶尖、断口
    const r = mm(0.7+0.6*rng()), gate = 0.30+0.55*rng(), ph = rng(), m = 2+Math.floor(rng()*(CHAIN-1)), period = (WY-s.h)/speed(r*0.92)+40+60*rng();   // 吐完歇一分钟上下。同一处周期相同，几颗才一直挨着
    for(let k=0, lag=0;k<m;k++, lag+=0.3+0.4*rng()) items.push([s, ph-lag/period+1, period, 0.45, r*(0.92+0.16*rng()), gate]);
  }
  items.sort((a,b)=>a[5]-b[5]).forEach((o,i)=>write(i, ...o));
  return items.length;
}

const ign = p => fract(float(52.9829189).mul(fract(p.dot(vec2(0.06711056, 0.00583715)))));
/** 这一刻的球心（xyz）与半径（w）；free 脱开叶子多久了 */
function state(t){
  const A = attribute('aSpot','vec4'), B = attribute('aLife','vec4'), X = attribute('aSwayX','vec4'), Z = attribute('aSwayZ','vec4');
  const age = fract(A.w.add(t.div(B.x))).mul(B.x), free = age.sub(B.y).max(0), dia = B.z.mul(2*UNIT_M*1000);
  // 脱开之后不再跟着叶子走，从松手那一刻的位置直上
  const [x,z] = swing(t.sub(free), X.w, Z.w), v = float(1).sub(dia.div(-1.25).exp()).mul(0.2/UNIT_M), lift = free.mul(v), room = float(WY-0.004).sub(A.y);
  // 毫米级的气泡走小幅的螺旋。同一串经过同一处时相位接近，整串像一根飘着的线
  const w = smoothstep(0,0.35,lift).mul(0.010), q = t.mul(1.9).sub(lift.mul(7)).add(X.w.mul(3));
  const at = A.xyz.add(X.xyz.mul(x).add(Z.xyz.mul(z)).mul(F.flow)).add(vec3(sin(q).mul(w), lift, sin(q.mul(0.83).add(1.3)).mul(w)));
  // 放氧快慢不变，体积匀速长，半径按立方根
  const r = B.z.mul(age.div(B.y).clamp(0,1).pow(1/3)).mul(lift.lessThan(room).select(1,0)).mul(smoothstep(B.w, B.w.add(0.10), F.pearl.mul(1.10)));
  return { ball:vec4(at, r).toVar(), free };
}

/** @param {{ tank:any, seed:number }} o 没有水草的缸返回 null */
export function createPearls({ tank, seed }){
  const leaves = tank.leaves(); if(!leaves.some(b=>b.list.length)) return null;
  // 两种球：近看 80 面；远看和倒影里只有几个像素，20 面就够。流畅模式按 images.js 定的档选（batch.js 认 userData.lods）
  const { geometry:src, parts } = mergeVariants([1,0].map(k=>{ const b = mergeVertices(new IcosahedronGeometry(1,k).deleteAttribute('uv').deleteAttribute('normal')); b.computeVertexNormals(); return b; })), [fine, plain] = parts;
  const g = new InstancedBufferGeometry(), data = new InstancedInterleavedBuffer(new Float32Array(N*STRIDE), STRIDE); g.index = src.index; g.setAttribute('position', src.attributes.position); g.setAttribute('normal', src.attributes.normal);
  ['aSpot','aLife','aSwayX','aSwayZ'].forEach((n,i)=>g.setAttribute(n, new InterleavedBufferAttribute(data, 4, i*4)));
  g.setDrawRange(0, fine.count); g.userData.lods = new Map([[0, [fine, fine, plain]]]); g.boundingSphere = new Sphere(new Vector3(0,WY/2,0), REACH);
  // 一个像素在球心处合多少场景单位
  const pixel = s => { const c = F.vp.mul(vec4(warpN(s.xyz, F.cam, F.pane, F.mirror),1)), row = vec3(F.vp.element(0).y, F.vp.element(1).y, F.vp.element(2).y); return c.w.max(0.05).mul(2).div(F.res.y.mul(row.length())); };
  const { ball:now, free } = state(F.time), { ball:was } = state(F.ptime), px = now.w.div(pixel(now)).toVar(),
    // 上升的，远看不到大半个像素就撑到这么大，免得穿过采样点时一闪一闪。挂在叶上的背后是花叶子，撑大了像撒了一层碎点，看不清就不画，凑近才有
    r = px.greaterThan(free.greaterThan(0).select(0.4, SEEN)).select(now.w.max(now.w.mul(0.70).div(px.max(0.01))), 0), near = varying(smoothstep(1.6,4.5,px));
  const n = varying(normalGeometry).normalize(), eye = varying(F.cam.sub(now.xyz)).normalize(), ndv = n.dot(eye).abs();
  // 近看是一圈亮边、顶上一点高光，正中透明，透明靠逐帧抖动。小到看不出圈时画成实心亮点：一两个像素隔帧缺一次，会被抗锯齿整个抹掉
  const ring = smoothstep(0.95,0.45,ndv).mul(0.9).add(smoothstep(0.55,0.95,n.y).mul(0.4)), alpha = mix(float(1), ring, near).sub(ign(screenCoordinate.xy.add(F.frame.mul(5.588)))).add(0.5);
  const m = new Mesh(g, gMaterial({ albedo:vec3(0.86,0.90,0.92), rough:float(0.10), metal:float(0.45), alpha, position:positionGeometry.mul(r).add(now.xyz), prevPosition:positionGeometry.mul(r).add(was.xyz), normal:n }));
  // 名字与气石的气泡相同：分层、剔除和量具都按这个名字认。原件只负责投影，毫米级的珠子不投
  m.name = 'bubble'; m.frustumCulled = false; m.matrixAutoUpdate = false; m.layers.disableAll();
  let count = 0, gates = /** @type {number[]} */ ([]);
  const pearls = {
    mesh:m, get count(){ return count; },
    /** 编辑造景后草和苔藓挪了位置，重新挑叶子 */
    refresh(){
      const roofs = tank.roof(); count = plant(/** @type {Float32Array} */ (data.array), tank.leaves(), roofs, seed); gates = Array.from({ length:count }, (_,i)=>data.array[i*STRIDE+7]); data.needsUpdate = true; pearls.sync();
    },
    /** 门槛高过此刻程度的不提交。都不冒时一颗不画 */
    sync(){ const k = F.pearl.value*1.10; let a = 0, b = count; while(a<b){ const c = (a+b)>>1; if(gates[c]<k) a = c+1; else b = c; } g.instanceCount = a; },
    /** 预编译时全部提交一次 */
    all(){ g.instanceCount = count; },
  };
  pearls.refresh(); return pearls;
}
