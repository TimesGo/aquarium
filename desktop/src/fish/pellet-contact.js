/* ================================================================
 * 饵料与鱼体的接触（不碰渲染，Node 可跑）：颗粒是轻的，鱼游过来就被推开，不从身体里穿过
 * 鱼体避障用的球串只求不漏，贴不住侧腹。这里从网格量出「侧影每格的半厚」，把颗粒反变换到没弯的鱼体坐标里比：
 * 鱼左右对称，半径 r 的球不相交 ⇔ |z| 不小于半厚图按 r 膨胀后的高度。相交时取最近的空位，沿体侧滑开或从腹下、背上让出
 * 只算躯干与背、臀、尾鳍。胸腹鳍随划水开合，碰到颗粒不推
 * ================================================================ */
import { Quaternion, Vector3 } from 'three';
import { spineAt } from './body.js';

/** @typedef {{ x0:number, y0:number, nx:number, ny:number, w:Float32Array, gap:Float32Array|null, R:number, gait:{ snout:number, len:number, lam:number, amp:number, env:number[] } }} Hull 模型坐标；w < 0 表示侧影外 */
const CELL = 0.008;                                       // 体长的比例，约 0.4 mm
const SKIN = 0.012;                                       // 呼吸时鳃盖外掀的最大量（swim.wgsl.js 的 breath），也占体长比例
const DIRS = Array.from({ length:16 }, (_,i)=>[Math.cos(i*Math.PI/8), Math.sin(i*Math.PI/8)]);
const loc = new Vector3(), best = new Vector3(), at = new Vector3(), q = new Quaternion(), inv = new Quaternion();

/** @param {any} geo 头朝 +X、侧向 z 的鱼网格，带 _fin 部位编号 @param {any} swim @returns {Hull} */
export function fitHull(geo, swim){
  const P = geo.attributes.position, F = geo.attributes._fin, I = geo.index, c = CELL*swim.length, part = i => Math.round(F.getX(i));
  // 眼球与角膜（部位 6）不计入侧影：它只比头侧高出不到百分之一体长，已在 SKIN 余量内。计入时吞咽会随眼球鼓不鼓而变。
  const keep = i => part(i)<=3 || part(i)>6; let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity, R = 0;
  for(let i=0;i<P.count;i++) if(keep(i)){ const x = P.getX(i), y = P.getY(i); x0 = Math.min(x0,x); x1 = Math.max(x1,x); y0 = Math.min(y0,y); y1 = Math.max(y1,y); R = Math.max(R, Math.hypot(x,y,P.getZ(i))); }
  const nx = Math.floor((x1-x0)/c)+1, ny = Math.floor((y1-y0)/c)+1, w = new Float32Array(nx*ny).fill(-1), n = I ? I.count : P.count, v = [0,0,0];
  // 口须长在两边，不能把整对须包成实心下巴。同格出现躯干时仍按实心算。
  const barb = swim.barbels?.length ? new Uint8Array(P.count) : null;
  if(barb) for(const [start,end] of swim.barbels) barb.fill(1,start,end);
  const gap = barb ? new Float32Array(w.length).fill(Infinity) : null;
  // 每个三角形按外接矩形铺满，宁厚勿漏
  for(let t=0;t<n;t+=3){
    for(let k=0;k<3;k++) v[k] = I ? I.getX(t+k) : t+k;
    if(!v.every(keep)) continue;
    const xs = v.map(i=>P.getX(i)), ys = v.map(i=>P.getY(i)), z = Math.max(...v.map(i=>Math.abs(P.getZ(i))));
    const i1 = Math.floor((Math.max(...xs)-x0)/c), j1 = Math.floor((Math.max(...ys)-y0)/c);
    const inner = barb && v.every(i=>barb[i]) ? Math.min(...v.map(i=>Math.abs(P.getZ(i)))) : 0;
    for(let j=Math.floor((Math.min(...ys)-y0)/c);j<=j1;j++) for(let i=Math.floor((Math.min(...xs)-x0)/c);i<=i1;i++){
      const cell = j*nx+i;
      w[cell] = Math.max(w[cell],z);
      if(gap) gap[cell] = Math.min(gap[cell],inner);
    }
  }
  const G = { snout:swim.snout, len:swim.length, lam:swim.lambda, amp:swim.amp, env:swim.env ?? [0.02,-0.08,0.16], hinge:swim.hinge };
  return { x0, y0, nx, ny, w, gap, R:R+swim.length*0.2, gait:G };
}

/** 半径 r 的球心在 (x, y) 处至少要离中线多远，0 = 这里碰不到鱼 @param {Hull} H */
export function reachZ(H, x, y, r, lateral=Infinity){
  const c = CELL*H.gait.len, u = (x-H.x0)/c, v = (y-H.y0)/c, k = r/c; let h = 0;
  for(let j=Math.max(0,Math.floor(v-k));j<=Math.min(H.ny-1,Math.floor(v+k));j++) for(let i=Math.max(0,Math.floor(u-k));i<=Math.min(H.nx-1,Math.floor(u+k));i++){
    const w = H.w[j*H.nx+i]; if(w<0) continue;
    const dx = Math.max(i-u, u-i-1, 0), dy = Math.max(j-v, v-j-1, 0), d = k*k-dx*dx-dy*dy;
    if(d<=0) continue;
    const span = Math.sqrt(d)*c;
    if(H.gap && H.gap[j*H.nx+i]>Math.abs(lateral)+span) continue;
    h = Math.max(h,w+span);
  }
  return h;
}

/** 世界坐标 → 没弯的鱼体坐标（体轴位置, 高, 离中线）。o = 逐实例数据的起点，布局见 world.js */
function toBody(H, a, o, p, out){
  out.set(p.x-a[o], p.y-a[o+1], p.z-a[o+2]).applyQuaternion(inv.set(-a[o+4],-a[o+5],-a[o+6],a[o+7])).divideScalar(a[o+3]);
  let s = out.x, z = out.z;
  for(let k=0;k<6;k++){ const l = spineAt(H.gait, s, a[o+8], a[o+9], a[o+10]), dx = out.x-l.x, dz = out.z-l.z; s += dx*l.c+dz*l.s; z = dz*l.c-dx*l.s; }
  out.x = s; out.z = z; return out;
}
function toWorld(H, a, o, s, y, z, out){
  const l = spineAt(H.gait, s, a[o+8], a[o+9], a[o+10]);
  return out.set(l.x-l.s*z, y, l.z+l.c*z).multiplyScalar(a[o+3]).applyQuaternion(q.set(a[o+4],a[o+5],a[o+6],a[o+7])).add(at.set(a[o],a[o+1],a[o+2]));
}

/** 从口部形变权重找下唇前缘，避开须、鼻瓣和头瘤。只在模型装入时测一次。 */
export function lipPoint(geometry,swim){
  const {position:P,_fin:F,_detail:D} = geometry?.attributes ?? {};
  if(!P || !D || !F || !swim) return null;
  const isLip = i=>F.getX(i)===0 && D.getW(i)>0.12 && Math.abs(P.getZ(i))<0.025*swim.length;
  let x = -Infinity, y = 0, n = 0;
  for(let i=0;i<P.count;i++) if(isLip(i)) x = Math.max(x,P.getX(i));
  if(!(x>swim.snout-0.06*swim.length)) return null;
  for(let i=0;i<P.count;i++) if(isLip(i) && P.getX(i)>x-0.0015*swim.length){
    y += P.getY(i);
    n++;
  }
  return { x,y:y/n };
}

/** 吸入口内时沿真实弯曲的吻端移动。首帧在鱼体坐标记下接触点，前半程对准唇缝。 */
export function swallowPoint(mouth, t, radius, out){
  const { hull, inst, offset } = mouth;
  const x = mouth.lip?.x ?? hull.gait.snout, y = mouth.lip?.y ?? 0.008;
  const s = x + radius*(1-t)/inst[offset+3] - 0.055*t*t;
  if(!mouth.entry && t<1e-4) mouth.entry = toBody(hull,inst,offset,out,new Vector3());
  const entry = mouth.entry;
  if(!entry || t>=0.5) return toWorld(hull,inst,offset,s,y,0,out);
  const w = 1-2*t;
  return toWorld(hull,inst,offset,s+(entry.x-x-radius/inst[offset+3])*w,
    y+(entry.y-y)*w,entry.z*w,out);
}

/** 颗粒陷进这条鱼多深（模型单位，按侧向量）；≤ 0 = 没碰到 @param {Hull} H @param {Float32Array} a @param {number} o @param {{ p:Vector3, r:number }} pel */
export function pelletDepth(H, a, o, pel){
  if(at.set(a[o],a[o+1],a[o+2]).distanceTo(pel.p)>H.R*a[o+3]+pel.r) return -Infinity;
  toBody(H, a, o, pel.p, loc); const h = reachZ(H, loc.x, loc.y, pel.r/a[o+3], loc.z); return h>0 ? h-Math.abs(loc.z) : -Infinity;
}

/** 把一颗饵料推出一条鱼。open(p, r) 判断缸里那处能不能放 @returns {boolean} 推动过 */
export function pushPellet(H, a, o, pel, open, slide=false){
  const k = a[o+3], p = pel.p; if(at.set(a[o],a[o+1],a[o+2]).distanceTo(p)>H.R*k+pel.r) return false;
  toBody(H, a, o, p, loc); const { x, y, z } = loc, r = pel.r/k+SKIN*H.gait.len, h = reachZ(H, x, y, r, z); if(h<=Math.abs(z)) return false;
  let cost = Infinity; const c = CELL*H.gait.len, side = z<0 ? -1 : 1, spot = new Vector3();
  const consider = (s, b, d, l) => { if(l<cost && open(toWorld(H, a, o, s, b, d, spot), pel.r)){ cost = l; best.copy(spot); } };
  consider(x, y, side*(h+1e-5), h-Math.abs(z)); consider(x, y, -side*(h+1e-5), h+Math.abs(z));
  // 两鱼夹住时可沿斜面滑出。每个候选点只补足该处必需的横向距离。
  for(const [dx,dy] of DIRS) for(let l=c;l<cost && l<H.R;l+=c){
    const s = x+dx*l, b = y+dy*l, dz = Math.max(0, reachZ(H, s, b, r, z)-Math.abs(z));
    if(!dz || slide) consider(s, b, z+side*dz, Math.hypot(l,dz));
    if(!slide && !dz) break;
  }
  if(cost===Infinity) return false;
  p.copy(best); return true;
}

/** 按所有鱼种一起解。不同鱼种分开推时，最后一尾会把食物推回先前那一尾身上。
 * 只给仍然夹住的饵沿体表搜索，候选点必须同时让开其余所有鱼。 */
export function pushGroupPellet(views,stride,pel,open){
  for(let t=0;t<4;t++){
    let hit = false;
    for(const {spec,hull,inst} of views){
      for(let i=0;i<spec.count;i++) if(pushPellet(hull,inst,i*stride,pel,open)) hit = true;
    }
    if(!hit) return;
  }
  for(const {spec,hull,inst} of views) for(let i=0;i<spec.count;i++){
    if(pelletDepth(hull,inst,i*stride,pel)<=0) continue;
    pushPellet(hull,inst,i*stride,pel,(p,r)=>{
      if(!open(p,r)) return false;
      const candidate = {p,r};
      for(const v of views) for(let j=0;j<v.spec.count;j++){
        if((inst!==v.inst || j!==i) && pelletDepth(v.hull,v.inst,j*stride,candidate)>0) return false;
      }
      return true;
    },true);
  }
}

/** 单鱼群的接触测试也沿用实景解算。 */
export function pushSchoolPellet(hull,inst,count,stride,pel,open){
  pushGroupPellet([{hull,inst,spec:{count}}],stride,pel,open);
}
