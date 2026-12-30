/* 视图和阴影共用原顶点，只多一份分档索引。源几何留给避障、植物撒布和编辑。 */
import { BufferAttribute, BufferGeometry, InstancedBufferGeometry } from 'three/webgpu';
import { DYN_LAYER } from '../lamps.js';
import { OPEN } from '../dims.js';

/** 实际投影长度（像素），近景和拍照一直用原件。 */
export const fishDetail = px => px>340 ? 0 : px>95 ? 1 : 2;

/** 连续的针叶草毯中每万片叶另有 36 万面，通常还伴随密铺的小叶草和苔藓。 */
export const densePlanting = interior => interior.children.some(o=>o.name==='grass' && o.count>10000);

// 中、远两档均给出保留面数的比例和可接受的几何误差，任意一项到限就停止减面。
const shapes = {
  plant:  [[0.60,0.005],[0.24,0.012]],
  grass:  [[0.72,0.005],[0.48,0.012]],
  moss:   [[0.42,0.002],[0.19,0.007]],
  pebble: [[0.40,0.002],[0.10,0.007]],
  shore:  [[0.48,0.009],[0.20,0.028]],
  bed:    [[0.32,0.002],[0.12,0.007]],
  rockHi: [[0.36,0.002],[0.13,0.007]],
  wood:   [[0.40,0.002],[0.16,0.007]],
  grain:  [[0.70,0.170],[0.40,0.420]],
  mote:   [[0.36,0.080],[0.25,0.160]],
};
// 密植缸和自然水域的苔藓、卵石常常只有十几个采样点宽，按单丛和单颗的尺寸给误差。
const small = {
  moss:   [[0.30,0.038],[0.086,0.106]],
  pebble: [[0.40,0.019],[0.10,0.070]],
};
const meadow = {
  grass:  [[0.46,0.012],[0.18,0.034]],
  carpet: [[0.28,0.014],[0.15,0.022]],
  rockLo: [[0.56,0.002],[0.18,0.007]],
};

function slices(o,dense){
  const n = o.geometry.index.count;
  if(o.swarm && o.opaque) return [
    { first:0, count:o.opaque, levels:[[7400,0.002],[1800,0.003]] },
    { first:o.opaque, count:n-o.opaque, levels:[[3500,0.002],[840,0.003]] },
  ];
  const name = dense && o.userData.carpet ? 'carpet' : o.name;
  const guide = (dense && meadow[name]) || ((dense || OPEN) && small[name]) || shapes[name];
  if(!guide) return [];
  const minimum = dense && name==='grass' ? 5 : name==='grain' ? 8 : 12;
  const seen = new Set(), list = [];
  for(const {first,count} of o.parts ?? [{ first:0, count:n }]){
    if(seen.has(first) || count<=42) continue;
    seen.add(first);
    const levels = guide.map(([ratio,error])=>[Math.max(minimum,count/3*ratio),error]);
    list.push({ first,count,levels });
  }
  return list;
}

/** 增加绘制索引但不改变原几何体的 drawRange、贴图或模拟输入。 */
export function indexedView(g, parts, data, base=g.index.array){
  const order = [base], lods = new Map();
  let total = g.index.count;
  parts.forEach(({first,count},i)=>{
    const choices = [{first,count}];
    for(const a of data[i]){
      if(!a){ choices.push(choices[0]); continue; }
      choices.push({first:total,count:a.length}); order.push(a); total += a.length;
    }
    lods.set(first,choices);
  });
  const view = g.isInstancedBufferGeometry ? new InstancedBufferGeometry() : new BufferGeometry();
  if(g.isInstancedBufferGeometry) view.instanceCount = g.instanceCount;
  for(const [k,v] of Object.entries(g.attributes)) view.setAttribute(k,v);
  view.boundingSphere = g.boundingSphere; view.boundingBox = g.boundingBox;
  const index = new g.index.array.constructor(total);
  let at = 0; for(const a of order){ index.set(a,at); at += a.length; }
  view.setIndex(new BufferAttribute(index,1)); view.setDrawRange(0,g.index.count);
  if(lods.size) view.userData.lods = lods;
  return view;
}

/** fishOnly：只画原画的页面（取图、性能量具）只需要鱼的分档 */
export async function prepareDetails(interior, exterior, images, fishOnly=false){
  const jobs = [], use = new Map(), sources = new Set(interior.children);
  const dense = densePlanting(interior);
  exterior.traverse(o=>{ if(o.isMesh) sources.add(o); });
  for(const o of sources){
    const g = o.geometry;
    if(fishOnly && !o.swarm || !g?.index || use.has(g) || !g.attributes.position?.array) continue;
    // 直视和倒影都在画摆动的珊瑚。倒影已有独立网格，只排面，不再减面。
    const reuse = !!o.material?.userData.softCoral && !o.parts;
    const parts = slices(o,dense); if(!parts.length && !reuse) continue;
    use.set(g,jobs.length);
    jobs.push({ reuse, reorderLods:o.name==='plant', index:g.index.array,position:g.attributes.position.array,normal:g.attributes.normal?.array,parts });
  }
  if(!jobs.length) return;
  const worker = new Worker(new URL('./lod.worker.js',import.meta.url), { type:'module' });
  try{
    const { result, ordered } = await new Promise((resolve,reject)=>{
      worker.onmessage = ({data})=>data.error ? reject(new Error(data.error)) : resolve(data);
      worker.onerror = e=>reject(new Error(e.message));
      worker.postMessage(jobs);
    });
    const views = new Map();
    for(const [g,i] of use) views.set(g,indexedView(g,jobs[i].parts,result[i],ordered[i]));
    // 硬景原件也供距离场和体素化取索引，只替换它们的折射代理。动物和风吹的叶片原件只投影。
    for(const o of [...images.root.children,...sources]){
      const g = views.get(o.geometry);
      if(!g || o.parent===interior && !o.layers.isEnabled(DYN_LAYER)) continue;
      if(dense && o.userData.src?.userData.carpet) g.userData.carpet = true;
      o.geometry = g;
    }
  } finally { worker.terminate(); }
}
