// perf.py --breakdown。逐个读取 three 的时间戳，单独记录实际提交的三角形（含实例数和分箱裁剪）。
async ([n, sizes, orbit, feed])=>{
  const { __dt:d, GPURenderPassEncoder, performance } = globalThis;
  const r = d.renderer, b = r.backend, q = b.device.queue, result = {};
  const names = new Map(), time = b.initTimestampQuery, draw = b.draw, proto = GPURenderPassEncoder.prototype, indexed = proto.drawIndexed;
  // 每帧可能有几千个分段绘制，绘制回调里不再反复枚举目标和别名。
  const targets = new Map();
  for(const [key,value] of Object.entries(d.pipe.targets)){
    for(const rt of Array.isArray(value) ? value : [value]) if(!targets.has(rt)) targets.set(rt,key);
  }
  const rtName = rt => {
    if(!rt) return 'screen';
    return targets.get(rt) || rt.depthTexture?.name || rt.texture?.name || (rt.width+'x'+rt.height);
  };
  let mesh = '', counts = null;
  b.initTimestampQuery = function(type, uid, desc){
    names.set(uid,type==='compute' ? type : rtName(r.getRenderTarget()));
    return time.call(this,type,uid,desc);
  };
  b.draw = function(ro,info){ mesh = ro.object.name || 'other'; return draw.call(this,ro,info); };
  proto.drawIndexed = function(count,instances=1,...rest){
    if(counts){
      const name = rtName(r.getRenderTarget())+'/'+mesh;
      counts[name] = (counts[name] ?? 0)+count*instances/3;
    }
    return indexed.call(this,count,instances,...rest);
  };
  try {
    for(const [w,h] of sizes){
      r.setSize(w,h,false);
      d.camera.aspect = w/h; d.camera.updateProjectionMatrix(); d.pipe.cut();
      await d.step(12);
      if(orbit) d.controls.autoRotate = true;
      if(feed) d.feed.drop(0,0.4,{seed:85});
      await d.gpuTime();
      const frames = result[w+'x'+h] = [];
      for(let k=0;k<n;k++){
        names.clear(); counts = {};
        const start = performance.now();
        if(orbit) d.controls.update();
        d.frame(1/60);
        const submit = performance.now()-start;
        await q.onSubmittedWorkDone();
        const end = performance.now()-start;
        await d.gpuTime();
        const passes = {};
        for(const pool of Object.values(b.timestampQueryPool)){
          if(!pool) continue;
          for(const [id,ms] of pool.timestamps){
            const key = names.get(id) ?? id;
            passes[key] = (passes[key] ?? 0)+ms;
          }
        }
        frames.push({submit,end,passes,counts,stats:{...d.pipe.stats}}); counts = null;
      }
    }
  } finally { d.controls.autoRotate = false; b.initTimestampQuery = time; b.draw = draw; proto.drawIndexed = indexed; }
  return result;
}
