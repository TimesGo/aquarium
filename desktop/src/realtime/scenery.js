/* 定机位的静物只光栅化一次。缓存的是光照前的法线、颜色、材质和深度，光、影、水波仍逐帧算。
 * 在高密度采样格上保存真实的边界，按本帧投影偏移抽取一相，再深度测试游鱼和摇动的植物。 */
import { AlwaysDepth, Box3, Frustum, Matrix4, NodeMaterial, NoBlending, QuadMesh, Vector4, WebGPUCoordinateSystem } from 'three/webgpu';
import { mrt, screenCoordinate, texture, vec4, uniform } from 'three/tsl';
import { bias, moving } from '../gbuffer.js';
import { F, PERIOD } from '../frame.js';
import { OPEN } from '../dims.js';

/** 只裁相机看不到的岸草。影子可能投在取景框内，灯具和太阳仍用全部实例。 */
export function bankCulling(exterior,camera){
  const m = new Matrix4(), tmp = new Box3(), groups = [], frustum = new Frustum(), last = new Matrix4();
  let valid = false;
  // 同一网格的相邻分箱连续存放。先剔除，再合成一次实例绘制。投影也能直接使用整段。
  const append = (out,p)=>{
    const prev = out[out.length-1];
    if(prev && prev.first===p.first && prev.start+prev.n===p.start) prev.n += p.n;
    else out.push({first:p.first,count:p.count,start:p.start,n:p.n});
  };
  exterior.traverse(o=>{
    if(!o.userData.bank) return;
    const parts = o.drawn.map(p=>{
      const box = new Box3();
      for(let i=0;i<p.n;i++){
        o.getMatrixAt(p.start+i,m);
        box.union(tmp.copy(p.src.boundingBox).applyMatrix4(m));
      }
      return { part:p, box:box.expandByScalar(0.32) }; // 额外包住风吹的叶尖
    });
    o.bankView = { camera, drawn:[], whole:[] };
    for(const p of o.drawn) append(o.bankView.whole,p);
    groups.push({ parts, drawn:o.bankView.drawn });
  });
  return vp=>{
    if(!groups.length || valid && last.equals(vp)) return;
    valid = true;
    last.copy(vp); frustum.setFromProjectionMatrix(vp,WebGPUCoordinateSystem);
    for(const {parts,drawn} of groups){
      drawn.length = 0;
      for(const {part,box} of parts) if(frustum.intersectsBox(box)) append(drawn,part);
    }
  };
}

export function createScenery(renderer, makeBuffer, scene, camera, exterior, phased=OPEN, movingImages=null){
  const cache = makeBuffer(), grid = uniform(1);
  // 野外有几千颗卵石，停下时一口气生成整张高分辨率缓存会卡一下。
  // 沿用正在绘制的投影，每次只记住当前一相，下一轮直接查表。
  const phases = phased ? Array.from({length:PERIOD},()=>makeBuffer()) : null;
  // 静物没有屏幕位移，各相共用一张速度附件。4K 的 16 相因此少占 0.5 GB 显存。
  if(phases) for(const p of phases) p.textures[3] = phases[0].textures[3];
  let room = '', ready = false, turn = 0;
  // 各相一起换尺寸：速度附件是共用的，分开换会让先建好的那几相拿着已销毁的纹理。
  const fit16 = (w,h)=>{ room = `${w}x${h}`; turn++; for(const p of phases) p.setSize(w,h); };
  /** 显存不够时不能让整帧报错，先试着分配，成功了才开始复用 */
  function reserve(w,h){
    if(room===`${w}x${h}`) return ready;
    fit16(w,h); ready = false;
    const key = turn, device = renderer.backend.device, prev = renderer.getRenderTarget();
    device.pushErrorScope('out-of-memory');
    // 共用的速度附件只在第一相分配，逐相都带上会反复销毁重建，一时多占 0.5 GB。
    phases.forEach((p,i)=>{ const shared = i ? p.textures.pop() : null; renderer.initRenderTarget(p); if(shared) p.textures.push(shared); });
    renderer.setRenderTarget(prev);
    device.popErrorScope().then(e=>{ if(turn!==key) return; if(e){ console.warn('显存不够，静止画面不复用静物'); for(const p of phases) p.setSize(1,1); } else ready = true; });
    return false;
  }
  const at = phased ? screenCoordinate.xy : screenCoordinate.xy.sub(F.jitter).mul(grid).floor();
  const depth = texture(cache.depthTexture), channels = cache.textures.slice(0,3).map(t=>texture(t));
  // 软珊瑚覆盖的像素很少，静物仍然只画一次。正片和细节分别使用同一组深度判定。
  const dynamic = movingImages && !phased ? makeBuffer() : null;
  const box = uniform(new Vector4(0,0,1,1)), local = at.sub(box.xy);
  const inside = local.greaterThanEqual(0).all().and(local.lessThan(box.zw).all());
  const nearest = depth.load(at), front = dynamic && inside.select(texture(dynamic.depthTexture).load(local),1);
  const coral = dynamic && { dynamic, box, back:depth, steady:uniform(0), covered:front.lessThan(nearest) };
  const compose = layer=>{
    const mat = new NodeMaterial();
    mat.blending = NoBlending; mat.depthWrite = true; mat.depthTest = true; mat.depthFunc = AlwaysDepth;
    const take = (i,v)=>layer ? coral.covered.select(texture(dynamic.textures[i]).load(local),v) : v;
    mat.depthNode = layer ? front.min(nearest) : nearest;
    mat.fragmentNode = mrt({ gAlb:take(0,channels[0].load(at)), gNor:take(1,channels[1].load(at)),
      gMat:take(2,channels[2].load(at)), gVel:take(3,vec4(0)) });
    return new QuadMesh(mat);
  };
  const quad = compose(false), merged = dynamic && compose(true);
  const outside = [];
  exterior.traverse(o=>{ if(o.isMesh && !o.material.userData.animated) outside.push(o); });
  // 玻璃水管靠逐帧变的网点表现透明，不随 16 相循环。原画每帧照画，流畅模式本来就用按相固定的网点
  let exact = false; const moves = o=>moving(o) || exact && o.material.userData.grainy;
  let frames = 0, valid = 0;
  const hidden = [], hide = o=>{ if(o.visible){ hidden.push(o); o.visible = false; } };
  const restore = ()=>{ for(const o of hidden) o.visible = true; hidden.length = 0; };
  const jittered = new Matrix4(), window = new Matrix4(), saved = new Map();
  // 合并画面中实际有珊瑚的折射像。沿原网格的整数边界裁切，和静物逐点比较深度时无需插值。
  function fit(w,h){
    let left = w, top = h, right = 0, bottom = 0;
    for(const o of movingImages){
      if(!o.visible || !o.layers.test(camera.layers)) continue;
      const slot = o.userData.slot;
      if(saved.has(slot)) continue;
      const r = slot.rect;
      if(!r){ left = top = 0; right = w; bottom = h; continue; }
      saved.set(slot,r);
      left = Math.min(left, Math.floor((0.5+0.5*r[0])*w));
      right = Math.max(right, Math.ceil((0.5+0.5*r[2])*w));
      top = Math.min(top, Math.floor((0.5-0.5*r[3])*h));
      bottom = Math.max(bottom, Math.ceil((0.5-0.5*r[1])*h));
    }
    if(right<=left || bottom<=top){ left = top = 0; right = bottom = 2; }
    const width = right-left, height = bottom-top, sx = w/width, sy = h/height;
    const ox = (w-2*left-width)/width, oy = (height+2*top-h)/height;
    box.value.set(left,top,width,height);
    window.set(sx,0,0,ox, 0,sy,0,oy, 0,0,1,0, 0,0,0,1);
    for(const [slot,r] of saved) slot.rect = [r[0]*sx+ox,r[1]*sy+oy,r[2]*sx+ox,r[3]*sy+oy];
    dynamic.setSize(width,height);
  }
  // 静物和软珊瑚都在无抖动的细网格上光栅化。只还原投影，速度仍取真实的前后帧。
  function detailed(target,g,step,update){
    jittered.copy(F.vpj.value);
    const mip = bias.value;
    try{
      bias.value = -0.15; F.vpj.value.copy(F.vp.value);
      if(target===cache){
        cache.setSize(g.width*step,g.height*step);
        update(false,step,true);
        scene.traverseVisible(o=>{ if(o.isMesh && o.material.userData.animated) hide(o); });
      } else {
        fit(cache.width,cache.height);
        F.vpj.value.premultiply(window);
        for(const o of outside) hide(o);
      }
      F.res.value.set(target.width,target.height);
      renderer.setRenderTarget(target); renderer.render(scene,camera);
    } finally {
      for(const [slot,r] of saved) slot.rect = r;
      saved.clear();
      bias.value = mip; F.vpj.value.copy(jittered); F.res.value.set(g.width,g.height); restore();
    }
  }
  /** 搬一相静物。几张附件并成一次提交。静物没有屏幕位移，速度直接清零，不搬填充那一帧残留的阻尼尾差 */
  function copy(from,to){
    const b = renderer.backend, raw = t=>b.get(t).texture, enc = b.device.createCommandEncoder({label:'still'}), size = [to.width,to.height];
    for(const [s,d] of [...[0,1,2].map(i=>[from.textures[i],to.textures[i]]),[from.depthTexture,to.depthTexture]]) enc.copyTextureToTexture({texture:raw(s)},{texture:raw(d)},size);
    enc.beginRenderPass({colorAttachments:[{view:raw(to.textures[3]).createView(),loadOp:'clear',storeOp:'store',clearValue:[0,0,0,0]}]}).end();
    b.device.queue.submit([enc.finish()]);
  }
  /** 在静物上叠画会动的东西 */
  function overlay(){
    renderer.autoClear = false;
    try{
      for(const o of outside) if(!moves(o)) hide(o);
      renderer.render(scene,camera);
    } finally { renderer.autoClear = true; restore(); }
  }
  return {
    cache, coral, phased:!!phases,
    /** 旋转、切镜、灯光改色、编辑和截图都退出复用。静止几帧才填充，避免阻尼尾端反复重建。 */
    begin(keep, g, full=false){
      if(exact!==full){ exact = full; keep = false; }
      if(coral) coral.steady.value = 0;
      if(!keep) frames = valid = 0;
      else frames++;
      return frames>=3 && (!phases || reserve(g.width,g.height));
    },
    /** 换到另一种画质时交还显存 */
    release(){
      frames = valid = 0; if(coral) coral.steady.value = 0;
      if(phases){ if(room && room!=='1x1'){ fit16(1,1); ready = false; } }
      else if(cache.width>1){ const prev = renderer.getRenderTarget(); for(const t of [cache,dynamic]) if(t){ t.setSize(1,1); renderer.setRenderTarget(t); renderer.clear(); } renderer.setRenderTarget(prev); }
    },
    draw(g, update, step, upscale=false){
      if(phases){
        const phase = F.frame.value%phases.length, rt = phases[phase];
        if(!(valid & (1<<phase))){
          // 砂粒在单个相位里不到一像素，合相后仍然清楚。用显示尺寸选静物的几何档位。
          update(false,step);
          try{
            scene.traverseVisible(o=>{ if(o.isMesh && moves(o)) hide(o); });
            renderer.setRenderTarget(rt); renderer.render(scene,camera);
            valid |= 1<<phase;
          } finally { restore(); }
        }
        // 尺寸相同就直接复制显存，比再画一张全屏图便宜
        update(true,1);
        copy(rt,g);
        renderer.setRenderTarget(g);
        overlay();
        return;
      } else if(frames===3){
        grid.value = step;
        detailed(cache,g,step,update);
      }
      // 填静物缓存的那一帧沿用原来的运动网格，下一帧再分配和绘制珊瑚。
      if(coral && upscale && frames>3){
        coral.steady.value = 1;
        update(true,1);
        detailed(dynamic,g,step,update);
        renderer.setRenderTarget(g); merged.render(renderer);
        return;
      }
      update(true,1);
      renderer.setRenderTarget(g); quad.render(renderer);
      overlay();
    },
  };
}
