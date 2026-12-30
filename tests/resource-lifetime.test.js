import { afterEach, expect, it, vi } from 'vitest';
import { BoxGeometry, Matrix4, Texture } from 'three';
import { missing, prepare } from '../desktop/src/fish/field.js';
import { createCompressor } from '../desktop/src/bc.js';

afterEach(() => vi.unstubAllGlobals());

function pool(){
  const jobs=[];
  vi.stubGlobal('window', {});
  vi.stubGlobal('Worker', class {
    terminate=vi.fn();
    postMessage({ id }){ jobs.push({ worker:this, done:()=>this.onmessage({ data:{ id, r:{} } }) }); }
  });
  return jobs;
}

it('距离场并发请求只算一次，线程用完即退出', async () => {
  const jobs=pool(), solids=[{ geometry:new BoxGeometry(), matrix:new Matrix4() }];
  const running=Promise.all([prepare(solids),prepare(solids)]);
  jobs.forEach(j=>j.done());
  await running;
  expect(jobs).toHaveLength(1);
  expect(jobs[0].worker.terminate).toHaveBeenCalledOnce();
  expect(missing(solids).size).toBe(0);
});

it('较早请求的粗距离场晚到，不能覆盖新完成的细场', async () => {
  const jobs=pool(), geometry=new BoxGeometry();
  const fine=[{ geometry, matrix:new Matrix4().makeScale(2,2,2) }];
  const a=prepare([{ geometry, matrix:new Matrix4() }]), b=prepare(fine);
  jobs[1].done(); await b;
  jobs[0].done(); await a;
  expect(missing(fine).size).toBe(0);
});

it('距离场线程失败后能用新线程重试同一个物件', async () => {
  const jobs=pool(), solids=[{ geometry:new BoxGeometry(), matrix:new Matrix4() }];
  const first=prepare(solids);
  jobs[0].worker.onerror({ message:'线程中断' });
  await expect(first).rejects.toThrow('线程中断');
  expect(missing(solids).size).toBe(1);
  const retry=prepare(solids);
  jobs[1].done(); await retry;
  expect(missing(solids).size).toBe(0);
});

it('同批同尺寸压缩只分配一组临时资源，失败清理新目标，保留原位替换的目标', async () => {
  vi.stubGlobal('GPUTextureUsage', {});
  vi.stubGlobal('GPUBufferUsage', {});
  const temp=[], dest=[], pass={ setPipeline(){}, setBindGroup(){}, dispatchWorkgroups(){}, end(){} };
  const allocate=({ size })=>{
    const r={ destroy:vi.fn(), createView(){}, getMappedRange:()=>new ArrayBuffer(size), unmap(){} };
    temp.push(r);
    return r;
  };
  const device={
    features:new Set(['texture-compression-bc']), limits:{ minUniformBufferOffsetAlignment:256 },
    createComputePipeline:()=>({ getBindGroupLayout(){} }), createShaderModule(){}, createBindGroup(){},
    createTexture:allocate, createBuffer:allocate,
    createCommandEncoder:()=>({ beginComputePass:()=>pass, copyBufferToTexture(){}, finish(){} }),
    queue:{ copyExternalImageToTexture(){}, writeBuffer(){}, submit:vi.fn() },
  };
  const bc=createCompressor({ backend:{ device, get:()=>({ texture:{} }) },
    initTexture(t){ dest.push(vi.spyOn(t,'dispose')); } });
  const bitmap=()=>new Texture({ width:64, height:32, close:vi.fn() });
  const a=bitmap(), b=bitmap(), first=bc(a, 'color');
  bc(b, 'normal');
  expect(first.source.dataReady).toBe(false);
  expect(first.mipmaps.every(m=>m.data===null)).toBe(true);
  expect(temp).toHaveLength(3);
  expect(device.queue.submit).toHaveBeenCalledTimes(2);
  for(const t of [a,b]) expect(t.image.close).toHaveBeenCalledOnce();
  await Promise.resolve();
  for(const t of temp) expect(t.destroy).toHaveBeenCalledOnce();
  device.queue.submit.mockImplementation(()=>{ throw new Error('提交失败'); });
  expect(()=>bc(bitmap(), 'color')).toThrow('提交失败');
  expect(()=>bc(bitmap(), 'color', first)).toThrow('提交失败');
  expect(dest[0]).not.toHaveBeenCalled();
  expect(dest[2]).toHaveBeenCalledOnce();
  await Promise.resolve();
  for(const t of temp) expect(t.destroy).toHaveBeenCalledOnce();
});
