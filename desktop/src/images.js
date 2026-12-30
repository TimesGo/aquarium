/* ================================================================
 * 折射像的绘制代理：缸内每个物件在每张像（入射面 × 镜像面）里各有一个代理，共享几何、材质和实例矩阵，
 * 只是 slot 不同。这样所有像能在同一个 render pass 里画完，省掉 4K G-buffer 反复装载 / 存回
 * 每帧在 CPU 上按"视位置"剔除，并按像的种类选几何档位（镜像、远处用减面版）
 * ================================================================ */
import { Box3, BufferAttribute, BufferGeometry, Frustum, Group, InstancedMesh, Matrix4, Mesh, Sphere, Vector3, WebGPUCoordinateSystem } from 'three/webgpu';
import { DRY, HD, HX, IOR, OPEN, WY } from './dims.js';
import { boxEnters, boxOnScreen, imageRects, warpPoint } from './optics.js';
import { moving } from './gbuffer.js';
import { densePlanting, fishDetail } from './realtime/detail.js';

// 同一个物件透过不同玻璃和水面形成多张像，按各自占据的画面分配网格精度。
const area = r=>r ? (r[2]-r[0])*(r[3]-r[1]) : 4;
export const IMAGE_LAYER = 4, MAX_IMAGES = 15;
/** 绘制次序：石头不透明、块头大，先画能挡掉身后大片细叶的着色（苔石山缸近景省约 0.8 ms，其余缸持平或略省）；片元最贵的底床、背膜最后 */
const ORDER = { rockHi:-1, rockLo:-1, plant:0, grass:1, fish:1, bubble:1, mote:1, food:1, lure:1, wood:2, moss:2, pebble:4, grain:5, bed:6, film:7 };

/** 毫米级的东西：二次镜像只占几条窄边，里面不画它们 */
const SMALL = new Set(['grain','pebble','grass','moss','mote','bubble']);

/** 直视的石头在屏幕上的半径（像素）小于它就画减面版：三角形已经比像素密，减面误差只有一两个像素 */
const ROCK_PX = 150;
/** 成片的叶子一箱挨一箱，由近到远画，后面的叶片不用着色就被挡掉 */
const LEAFY = new Set(['plant','grass','moss']);
/** 自己会动的东西：建图时量的盒子不作数 */
const MOVING = new Set(['fish','bubble','mote','food','lure']);

function largerGrains(part,radius){
  let lo = 0, hi = part.n;
  while(lo<hi){
    const m = (lo+hi)>>1;
    if(part.radii[m]>radius) lo = m+1; else hi = m;
  }
  return lo;
}

// 正面玻璃折射把深度压到 1/IOR，横纵坐标相对相机只会向外扩张（warpPoint 的 k ≥ 1）。
// 对包含玻璃法线方向的侧裁面，若只压深度时整箱已在外侧，折射后也不可能入画。
// 只用经过相机的平面，给投影抖动和贴壁砂粒留余量。镜像、侧玻璃、原画仍走原判定。
function outsideFront(box,cam,fr){
  const z = HD - Math.max(0,HD-box.min.z)/IOR;
  for(const plane of fr.planes){
    const n = plane.normal;
    if(n.z>0 || Math.abs(n.x*cam[0]+n.y*cam[1]+n.z*cam[2]+plane.constant)>1e-5) continue;
    const x = n.x>0 ? box.max.x : box.min.x, y = n.y>0 ? box.max.y : box.min.y;
    if(n.x*x+n.y*y+n.z*z+plane.constant < -0.06) return true;
  }
  return false;
}

// 同一箱里的三档网格使用相同的实例序号，半径从大到小。缓存用完整的 180、80 和 20 面，
// 转镜时只有投影半径不超过 3.5 像素才进一步简化。箱体离镜头最近处决定可见数量。
const STILL = [[0,0,70],[1,0,24],[2,0,0]], MOVING_GRAINS = [[0,0,70],[1,0,24],[2,0,3.5],[2,1,2],[2,2,0]];
// 原画按整箱离镜头最近处量，每粒用自己的半径：以前一律当成 0.02，多数小粒白用了细网格。
const FULL = [[0,0,49],[1,0,17],[2,0,0]];
export function grainSlices(variants,scale,nearest,cache,emit,full=false){
  const r = variants[0], min = 1.5/nearest;
  let start = 0;
  for(const [index,level,px] of full ? FULL : cache ? STILL : MOVING_GRAINS){
    const end = largerGrains(r,Math.max(px/scale,min));
    if(end>start) emit(variants[index],start,end-start,level);
    if(end===r.n) break;
    start = end;
  }
}

/** 自然水域的河床和大石跨着水线：水下那张像里岸上的三角形、水上那张像里水下的三角形，着色器都会丢掉。
 * 按水线把索引分好存下来，原画直接用。跨线的留着，次序不变。物件正在拖动时先用原件，停住再分 */
const split = new WeakMap(), SPLIT = new Set(['rockHi','bed']);
function waterSide(c, pane){
  const o = c.userData.src, g = o.geometry; if(pane!==4 && pane!==0 || !g.index || o.isInstancedMesh || !SPLIT.has(o.name) || o.material.userData?.animated) return;
  let v = split.get(c); const P = g.attributes.position, I = g.index.array, m = o.matrix.elements;
  if(!v){
    const geo = new BufferGeometry(); for(const [k,a] of Object.entries(g.attributes)) geo.setAttribute(k,a);
    geo.setIndex(new BufferAttribute(new I.constructor(I.length),1)); geo.boundingSphere = g.boundingSphere; geo.boundingBox = g.boundingBox;
    split.set(c, v = { base:c.geometry, geo, at:new Map(), mat:o.matrix.clone(), pane:-1, version:-1 });
  }
  if(!v.mat.equals(o.matrix)){ v.mat.copy(o.matrix); v.pane = -1; return; }
  if(v.pane!==pane || v.version!==P.version){
    const out = v.geo.index.array, y = new Float32Array(P.count); for(let i=0;i<P.count;i++) y[i] = m[1]*P.getX(i)+m[5]*P.getY(i)+m[9]*P.getZ(i)+m[13]; let n = 0; v.at.clear();
    for(const { first, count } of o.parts ?? [{ first:0, count:I.length }]){
      v.at.set(first,n);
      for(let i=first;i<first+count;i+=3){ const a = y[I[i]], b = y[I[i+1]], d = y[I[i+2]]; if(pane===4 ? a>DRY && b>DRY && d>DRY : a<WY-0.001 && b<WY-0.001 && d<WY-0.001) continue; out[n++] = I[i]; out[n++] = I[i+1]; out[n++] = I[i+2]; }
      v.at.set(first+count,n);
    }
    v.geo.index.needsUpdate = true; v.geo.setDrawRange(0,n); v.pane = pane; v.version = P.version;
  }
  c.geometry = v.geo;
  if(o.parts) c.drawn = c.drawn.flatMap(q=>{ const first = v.at.get(q.first), count = v.at.get(q.first+q.count)-first; return count ? [{ ...q, first, count }] : []; });
}

/** @param {Group} interior 原件（只参与阴影） */
export function createImages(interior){
  const dense = densePlanting(interior);
  const root = new Group(); root.name = 'images';
  /** 合批的每一段各算一个世界包围盒：取该段所有实例。不是实例的（自然水域的水底）按格子分段，矩阵只有一份 */
  const box1 = new Box3(), mt = new Matrix4(), measurePart = (o, p) => { const box = new Box3(); for(let i=0;i<p.n;i++){ if(o.isInstancedMesh) o.getMatrixAt(p.start+i, mt); else mt.copy(o.matrix); box.union(box1.copy(p.src.boundingBox).applyMatrix4(mt)); } return { p, box, s:box.getBoundingSphere(new Sphere()), cross:box.max.y>WY, dry:OPEN && box.min.y>DRY, far:0 }; };
  const measure = o => {
    if(o.parts){
      const parts = o.parts.map(p=>measurePart(o,p));
      if(o.name==='grain'){
        const buckets = new Map();
        for(const m of parts){
          const {p} = m;
          if(!buckets.has(p.start)) buckets.set(p.start,[]);
          m.variants = buckets.get(p.start);
          m.variants[p.lod] = p;
        }
      }
      return { parts, lods:o.parts.some(p=>p.lod>0), cross:parts.some(p=>p.cross) };
    }
    const inst = o.isInstancedMesh; if(inst){ o.computeBoundingSphere(); o.computeBoundingBox(); } else { if(!o.geometry.boundingSphere) o.geometry.computeBoundingSphere(); if(!o.geometry.boundingBox) o.geometry.computeBoundingBox(); }
    const s = (inst ? o.boundingSphere : o.geometry.boundingSphere).clone(), box = new Box3(); if(inst) box.copy(o.boundingBox); else { s.applyMatrix4(o.matrix); box.copy(o.geometry.boundingBox).applyMatrix4(o.matrix); }
    return { s, box:MOVING.has(o.name) ? null : box, cross:box.max.y>WY && o.name!=='film' };                       // 跨水线的在 [0,0] 里再画一次水上那段
  };
  /** 连续编号合成一段，一条鱼在这张像里看不见就不提交。编号不变，个体的长相与相位也就不变 */
  const whole = (c, w) => { c.drawn.length = 0; c.drawn.push({ first:0, count:c.userData.src.opaque ?? c.geometry.index.count, start:0, n:w.n }); };
  const src = interior.children.map(o=>({ o, inst:/** @type {any} */ (o).isInstancedMesh, m:measure(o) }));
  for(const { o, m } of src) m.pick = src.find(q=>q.o===/** @type {any} */ (o).fine)?.m;       // 细、粗两版用同一个球判断，不会都画或都不画
  const slots = Array.from({ length:MAX_IMAGES }, (_,k)=>{
    const slot = { pane:0, mirror:0, rect:/** @type {number[]|null} */ (null), items:/** @type {any[]} */ ([]) };
    for(const { o, inst, m } of src){
      // InstancedMesh 构造时会给每个实例填一份单位矩阵。代理从第一帧就和原件共用矩阵。
      const c = inst ? new InstancedMesh(o.geometry, o.material, 0) : new Mesh(o.geometry, o.material);
      if(inst){ c.instanceMatrix = o.instanceMatrix; c.count = o.count; }
      if(o.parts){ c.parts = o.parts; c.drawn = []; }
      c.matrixAutoUpdate = false; c.matrix = o.matrix; c.frustumCulled = false; c.name = o.name; c.layers.set(IMAGE_LAYER); c.renderOrder = k*10+(ORDER[o.name] ?? 6); c.userData = { slot, src:o };
      if(o.swarm){ c.drawn = []; whole(c, o.swarm); }
      root.add(c); slot.items.push({ c, m });
    }
    return slot;
  });
  let every = false, rectKey = '', lastSet = '', rects = /** @type {any[]} */ ([]); const crop = new Matrix4(), fr = new Frustum(), v = new Vector3(), eye = new Vector3(), sp = new Sphere(), one = new Sphere(), blo = [0,0,0], bhi = [0,0,0], cuts = new Map();
  let lastVp = /** @type {number[]} */ ([]);
  const fishBox = new Box3(), fishSize = new Vector3(), waterBox = new Box3(), near2far = /** @type {any[]} */ ([]);
  /** 颗粒按半径从大到小排：屏幕半径不到一两个像素的画了也只是噪点，贴图已有同样的颗粒 */
  const grains = (c,k,r,far,start,n,level)=>{
    if(!n) return;
    const key = k*512+c.drawn.length;
    let h = cuts.get(key); if(!h) cuts.set(key,h={});
    c.drawn.push(Object.assign(h,r,{far,start:r.start+start,n,lodLevel:level}));
  };
  return {
    root, slots,
    /** 拍照：鱼一律用原件 */
    finest:false,
    /** 物件挪动后重算包围球与是否跨水线（代理与原件共享矩阵，不必同步）。only 筛出动过的原件，拖动中只算那几件 */
    refresh(/** @type {((o:any)=>boolean)=} */ only){ for(const r of src) if((!only || only(r.o)) && !MOVING.has(r.o.name)) Object.assign(r.m, measure(r.o)); },
    /** 预编译用：不剔除，全部折射像的全部物件都算可见。不然第一次转到侧面才现编，要卡半秒 */
    showAll(on){ every = on; rectKey = lastSet = ''; },
    /** @param {[number,number][]} imgs @param {number[]} cam @param {import("three").Matrix4} vp @param {number} pxPerUnit */
    update(imgs, cam, vp, pxPerUnit, movingOnly=false, original=false, cache=false){
      if(every){ for(const { items } of slots) for(const { c } of items){ c.visible = c.userData.src.visible; if(c.userData.src.swarm) whole(c, c.userData.src.swarm); } return 0; }
      const movingView = !original && !movingOnly && !cache;
      let drawn = 0; const key = `${vp.elements}|${cam}|${imgs}`;
      // 松手后的阻尼尾巴里，矩阵末位还要变好几秒。偏差远小于矩形和分箱留的余量，静物已复用时不重算。
      const e = vp.elements, set = `${imgs}`, near = movingOnly && set===lastSet && lastVp.every((v,i)=>Math.abs(e[i]-v)<=2**-15*Math.max(1,Math.abs(v)));
      if(!near && key!==rectKey){ rectKey = key; lastSet = set; lastVp = [...e]; rects = imageRects(imgs, cam, e); }
      // 动态物件进入细网格时，像的占比越大，使用原网格的距离越远。
      const coral = movingOnly && cache;
      const total = coral ? imgs.reduce((sum,[p,m],k)=>sum+(p && !m ? area(rects[k]) : 0),0) : 0;
      slots.forEach((slot,k)=>{
        const im = imgs[k]; if(!im){ for(const { c } of slot.items) c.visible = false; return; }
        const [p,m] = im, direct = m===0, minor = m>3 || m>0 && (p===2 || p===3 || p===4); slot.pane = p; slot.mirror = m;
        // 只在这张像真正占据的屏幕矩形里剔除与光栅化（裁剪框由 batch.js 设到 pass 上）
        const R = slot.rect = rects[k]; if(R && R[2]<=R[0]){ for(const { c } of slot.items) c.visible = false; return; }
        if(R) crop.set(2/(R[2]-R[0]),0,0,-(R[2]+R[0])/(R[2]-R[0]), 0,2/(R[3]-R[1]),0,-(R[3]+R[1])/(R[3]-R[1]), 0,0,1,0, 0,0,0,1).multiply(vp); fr.setFromProjectionMatrix(R ? crop : vp, WebGPUCoordinateSystem);
        const seen = s => { const P = s.center.toArray(); if(m===1 || m>3) P[1] = 2*WY-P[1]; if(m===2 || m===4) P[0] = 2*HX-P[0]; else if(m===3 || m===5) P[0] = -2*HX-P[0]; return fr.intersectsSphere(sp.set(v.fromArray(warpPoint(P, cam, p)), s.radius*1.3+0.06)); };
        // 视线贴着水面时折射把像拉得很开，按球心估的位置不可靠。分箱的草和单条鱼半径小，盖不住这点误差 → 这时不细剔
        // 只有水面这一面会这样，隔着玻璃看不受镜头高低影响。
        const level = Math.abs(cam[1]-WY)<0.45, graze = level && (p===4 || p===5), fine = s => graze || seen(s);
        /** 入水点落不到这面玻璃上的不画。水面反射会把上下翻过来，左右玻璃同理 */
        const inside = !original && p===5;
        const enters = (b, r, grain=false) => {
          if(grain && !original && direct && p===1 && cam[2]>HD+0.001 && outsideFront(b,cam,fr)) return false;
          const lo = b.min.toArray(blo), hi = b.max.toArray(bhi);
          const flip = (i, w) => { const t = lo[i]; lo[i] = w-hi[i]; hi[i] = w-t; };
          if(m===1 || m>3) flip(1, 2*WY);
          if(m===2 || m===4) flip(0, 2*HX); else if(m===3 || m===5) flip(0, -2*HX);
          if(p!==5) return boxEnters(lo, hi, cam, p, 0.06+r*0.15) && (!graze || boxOnScreen(lo, hi, cam, p, vp.elements, R, 0.06+r*0.15));
          // 缸内没有玻璃折射。用镜像后的盒子裁掉取景框外的整箱几何，留出摇摆和贴壁余量。
          waterBox.min.fromArray(lo); waterBox.max.fromArray(hi);
          return fr.intersectsBox(waterBox.expandByScalar(grain ? 0.02 : 0.06+r*0.15));
        };
        for(const item of slot.items){
          const { c, m:M } = item; if(OPEN && split.has(c)) c.geometry = split.get(c).base;
          if(movingOnly && !moving(c) && !(original && c.material.userData.grainy)){ c.visible = false; continue; }
          let on = c.userData.src.visible && !(p===0 && !M.cross) && !(minor && SMALL.has(c.name));
          if(on && c.geometry.userData.lods){
            const near = M.s ? eye.fromArray(cam).distanceTo(M.s.center)-M.s.radius : OPEN ? cam[1]-WY : eye.fromArray(cam).length()-2.6;
            c.lodLevel = original ? 0 : !direct ? 2 : near<1.3 ? 0 : near<3.5 ? 1 : 2;
            if(c.name==='plant' || c.name==='grass') c.lodLevel = !direct || near>1.3 || p===5 ? 2 : 1;
            // 镜头移动时，连续土坡和大石表面优先用误差受限的中档，保留近处砂粒的轮廓。
            if(movingView && !c.lodLevel && (c.name==='bed' || c.name==='rockHi' || c.name==='pebble')) c.lodLevel = 1;
            if(movingView && dense && c.name==='moss') c.lodLevel = 2;
            // 近看密植缸时仍保留每一丛苔藓，细枝用中档网格。
            if(!original && dense && !c.lodLevel && (c.name==='moss' || inside && c.name==='rockHi')) c.lodLevel = 1;
            if(coral && direct && c.material.userData.softCoral && M.s){
              const diameter = 2*pxPerUnit*M.s.radius/Math.max(near,0.1);
              const px = diameter*Math.sqrt(area(R)/Math.max(total,0.001));
              // 单位为光照网格的像素，54 个样本对应细网格约 216 像素。
              c.lodLevel = px>=54 ? 0 : px>=34 ? 1 : 2;
            }
            if(c.name==='mote') c.lodLevel = near>0.5 ? 2 : 1;
          }
          if(on && c.name==='mote' && !direct) on = false;
          if(on && (c.name==='rockHi' || c.name==='rockLo')) { const S = M.pick?.s; on = (c.name==='rockHi')===(direct && !(S && S.radius*pxPerUnit<ROCK_PX*Math.max(eye.fromArray(cam).distanceTo(S.center)-S.radius, 0.1))); }
          if(on && c.parts){
            // 成片草皮的小叶在普通减面后会整片掉落。远看沿用资产制作阶段逐叶生成的代理。
            const proxy = !direct || !original && c.geometry.userData.carpet && c.lodLevel===2;
            // 固定机位下水草在预留的摆幅内运动，只复用分箱，顶点、速度和阴影仍逐帧算。
            // 切镜会重建裁剪框，重新种植会换掉分箱，换画质或静物预绘也会改写 drawn。
            if(c.name==='plant' || c.name==='grass'){
              const view = movingOnly ? rects : null;
              if(view && item.view===view && item.original===original && item.parts===M.parts && item.proxy===proxy){
                c.visible = c.drawn.length>0;
                if(c.visible) drawn++;
                continue;
              }
              item.view = view; item.parts = M.parts; item.proxy = proxy; item.original = original;
            }
            c.drawn.length = 0;
            // 近看转镜时仍然用原株，先决定变体，再取它的远档索引。停稳后恢复近档。
            if(movingView && c.userData.src.userData.carpet && c.geometry.userData.lods) c.lodLevel = 2;
            const bySize = direct && (original || (dense ? movingView && !c.lodLevel : cache || movingView));
            const depth = original && direct && LEAFY.has(c.name);
            for(const q of M.parts){
              const { p:r, s, box, cross, dry, variants } = q;
              const split = bySize && variants?.[0] && variants[1] && variants[2];
              if(split && r.lod) continue;
              if((p===0 ? !cross : dry) || !(c.name==='grain' ? seen : fine)(s) || !enters(box, s.radius, c.name==='grain')) continue;
              if(c.name==='grain'){
                // 镜头可能只贴近外接球，按盒面距离选粒度，避免整箱突然换成最近一档。
                eye.fromArray(cam);
                const px = pxPerUnit/Math.max(inside ? waterBox.distanceToPoint(eye) : v.distanceTo(eye)-s.radius,0.1);
                const far = v.distanceTo(eye);
                if(split){
                  grainSlices(variants,original ? px : pxPerUnit/Math.max(0.1,far),px,cache,(part,start,n,level)=>grains(c,k,part,far,start,n,level),original);
                }else{
                  const radius = !original && dense && !c.lodLevel ? r.radii[0] : 0.02;
                  if(r.lod!==(direct && px*radius>=70 ? 0 : direct && px*radius>=24 ? 1 : 2)) continue;
                  grains(c,k,r,far,0,largerGrains(r,(direct ? 1.5 : 2.6)/px));
                }
              }
              else if((r.lod>0)===!!(proxy && M.lods) && depth){ q.far = eye.fromArray(cam).distanceTo(s.center)-s.radius; near2far.push(q); }
              else if((r.lod>0)===!!(proxy && M.lods)){                                 // 同一变体挨着的几箱并成一次提交
                const o = c.drawn[c.drawn.length-1]; if(o && o.first===r.first && o.start+o.n===r.start) c.drawn[c.drawn.length-1] = { first:r.first, count:r.count, start:o.start, n:o.n+r.n }; else c.drawn.push(r);
              }
            }
            if(depth){ near2far.sort((a,b)=>a.far-b.far); for(const q of near2far) c.drawn.push(q.p); near2far.length = 0; }
            on = c.drawn.length>0; if(on && c.name==='grain') c.drawn.sort((a,b)=>a.far-b.far);
          } else if(on && c.drawn){
            const { a, stride, n, R:far } = c.userData.src.swarm, count = c.userData.src.opaque ?? c.geometry.index.count; let run = null; c.drawn.length = 0;
            for(let i=0;i<n;i++){
              const o = i*stride; one.center.set(a[o], a[o+1], a[o+2]); one.radius = a[o+3]*far;
              if(!fine(one) || !enters(fishBox.setFromCenterAndSize(one.center,fishSize.setScalar(2*one.radius)),0)){ run = null; continue; }
              // 镜像沿折射后的光路计算投影。相机进缸后，自己身边的鱼在对侧玻璃里仍然很小。
              const d = (level ? one.center : v).distanceTo(eye.fromArray(cam));
              const lodLevel = c.geometry.userData.lods && !this.finest ? fishDetail(2*one.radius*pxPerUnit/Math.max(0.01,d-one.radius)) : 0;
              if(run && run.lodLevel===lodLevel) run.n++;
              else c.drawn.push(run = { first:0, count, start:i, n:1, lodLevel });
            }
            on = c.drawn.length>0;
          } else if(on) on = seen(M.s) && (!M.box || enters(M.box, M.s.radius));
          if(OPEN && on && original) waterSide(c,p);
          c.visible = on; if(on) drawn++;
        }
      });
      return drawn;
    },
  };
}
