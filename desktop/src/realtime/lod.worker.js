/* 只生成索引。沿原网格的边收缩，保留 UV 接缝和原顶点号，实拍步态仍按原顶点号取数据。 */
import { MeshoptSimplifier as S } from 'three/addons/libs/meshopt_simplifier.module.js';
import { MeshoptEncoder } from 'meshoptimizer';

// 海葵的相邻面在扫描索引里相隔很远。让共用顶点的面相邻，两帧的形变与投影就能复用。
function reorderFaces(src){
  const out = new Uint32Array(src);
  const [remap,count] = MeshoptEncoder.reorderMesh(out,true,false);
  // 编码器还会重排顶点。映回原顶点号，贴图、法线和原网格都不动。
  const inverse = new Uint32Array(count);
  for(let i=0;i<remap.length;i++) if(remap[i]<count) inverse[remap[i]] = i;
  for(let i=0;i<out.length;i++) out[i] = inverse[out[i]];
  return out;
}

self.onmessage = async ({ data:jobs })=>{
  try {
    await S.ready;
    const buffers = [];
    const result = jobs.map(({ position, normal, index, parts })=>parts.map(({ first, count, levels })=>{
      const src = index.subarray(first,first+count);
      return levels.map(([target, error])=>{
        if(target*3>=count) return null;
        // 合批后的每段只引用一小段连续顶点，Sparse 把求解范围限制在这一段。
        const flags = ['Sparse'], limit = Math.max(3, Math.floor(target)*3);
        const [out] = normal
          ? S.simplifyWithAttributes(src,position,3,normal,3,[0.01,0.01,0.01],null,limit,error,flags)
          : S.simplify(src,position,3,limit,error,flags);
        if(!out.length || out.length>=count) return null;
        buffers.push(out.buffer);
        return out;
      });
    }));
    // 只在允许执行本地 WebAssembly 的几何线程里排序。各档简化都先按原面序完成。
    if(jobs.some(j=>j.reuse || j.reorderLods)) await MeshoptEncoder.ready;
    const ordered = jobs.map(({reuse,reorderLods,index},i)=>{
      if(!reuse && !reorderLods) return undefined;
      // 水草原件按分段起点选品种。只对各段独立生成的分档排序，不能打散原索引。
      const base = reuse ? reorderFaces(index) : undefined;
      if(base) buffers.push(base.buffer);
      for(const levels of result[i]) for(const a of levels) if(a) a.set(reorderFaces(a));
      return base;
    });
    self.postMessage({ result, ordered }, buffers);
  } catch(e){ self.postMessage({ error:String(e) }); }
};
