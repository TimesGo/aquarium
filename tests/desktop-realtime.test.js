import { expect, it, vi } from 'vitest';
import { BoxGeometry, DepthTexture, Group, HalfFloatType, InstancedBufferGeometry, InstancedMesh, Matrix4, Mesh, PerspectiveCamera, RedFormat, RenderTarget, Scene, Texture, Vector3, Vector4, WebGPUCoordinateSystem, WebGPURenderer } from 'three/webgpu';
import { float, instancedArray, positionGeometry, sampler, texture, uniform, vec3 } from 'three/tsl';
import { installBatch } from '../desktop/src/batch.js';
import { HD, HW, WY } from '../desktop/src/dims.js';
import { createFeed } from '../desktop/src/feed.js';
import { createForward } from '../desktop/src/fish/forward.js';
import { advanceFrame, F, keepFrame, trackBackground } from '../desktop/src/frame.js';
import { gMaterial } from '../desktop/src/gbuffer.js';
import { createImages, grainSlices, IMAGE_LAYER } from '../desktop/src/images.js';
import { createLamps } from '../desktop/src/lamps.js';
import { createParticles } from '../desktop/src/particles.js';
import { lightFn } from '../desktop/src/passes.wgsl.js';
import { createPhoto } from '../desktop/src/photo.js';
import { createPipeline } from '../desktop/src/pipeline.js';
import { fishDetail, indexedView } from '../desktop/src/realtime/detail.js';
import { waterRect } from '../desktop/src/realtime/foreground.js';
import { rasterSize } from '../desktop/src/realtime/resolve.js';
import { bankCulling, createScenery } from '../desktop/src/realtime/scenery.js';

it('鱼食只绘制到最后一颗，吃掉中间一颗不能移动后面的历史槽位',()=>{
  const feed = createFeed({bedY:()=>0,studio:true}), g = feed.mesh.geometry;
  feed.drop(0,0,{n:10,seed:18}); feed.update(0.01,0.01);
  expect(g.instanceCount).toBe(10);
  const tenth = g.attributes.aNow.array.slice(36,40);
  feed.consume(feed.pellets[2]); feed.update(0.2,0.21);
  expect(g.instanceCount).toBe(10);
  expect(g.attributes.aNow.array[11]).toBe(0);
  expect(g.attributes.aWas.array.slice(36,40)).toEqual(tenth);
  feed.consume(feed.pellets.at(-1)); feed.update(0.2,0.41);
  expect(g.instanceCount).toBe(9);
  feed.update(30,30.41);
  expect(g.instanceCount).toBe(0); expect(feed.mesh.visible).toBe(false);
  feed.drop(0,0,{n:64,seed:19}); feed.update(0,31);
  expect(g.instanceCount).toBe(72); expect(feed.pellets.length).toBe(64);
  g.dispose(); feed.mesh.material.dispose();
});

it('分相几何允许稳定亮度变化，灯谱、切镜及累积位移会清空缓存',()=>{
  const back = keepFrame(), keep = trackBackground(true);
  try{
    F.par.value = 0;
    expect(keep(null,true)).toBe(false);
    F.lamp.value *= 0.5;
    expect(keep(null,false)).toBe(true);
    F.see[0].value.x += 0.05;
    expect(keep(null,false)).toBe(false);
    F.vp.value.elements[12] = 0;
    keep(null,true);
    F.vp.value.elements[12] += 2**-17;
    expect(keep(null,false)).toBe(true);
    F.vp.value.elements[12] += 2**-16;
    expect(keep(null,false)).toBe(false);
    F.par.value = 1;
    expect(keep(null,false)).toBe(false);
  } finally { back(); }
});

it('细网格每个像素中心都采到，相邻两帧错开对角线，静止相机没有虚假的视差',()=>{
  const grid = 4;
  const back = keepFrame(), cam = new PerspectiveCamera(30,16/9,0.05,40);
  cam.position.set(0,1,9); cam.lookAt(0,1,0);
  const phases = new Set(), diagonals = [];
  try{
    F.frame.value = 0;
    for(let i=0;i<grid*grid;i++){
      advanceFrame(cam,800,450,i/60,{grid:true});
      const x = (0.5-F.jitter.value.x)*grid, y = (0.5-F.jitter.value.y)*grid;
      expect(x%1).toBeCloseTo(0.5); expect(y%1).toBeCloseTo(0.5);
      expect(x).toBeGreaterThan(0); expect(y).toBeGreaterThan(0);
      expect(x).toBeLessThan(grid); expect(y).toBeLessThan(grid);
      expect(F.par.value).toBe(0); phases.add(Math.floor(x)+grid*Math.floor(y));
      diagonals.push([(Math.floor(x)+Math.floor(y))%grid,(grid+Math.floor(x)-Math.floor(y))%grid]);
    }
    expect(phases.size).toBe(grid*grid);
    diagonals.forEach(([a,b],i)=>{
      const next = diagonals[(i+1)%diagonals.length];
      expect(next[0]).not.toBe(a);
      expect(next[1]).not.toBe(b);
    });
    advanceFrame(cam,800,450,1,{jitter:false,grid:true});
    expect(F.vpj.value.equals(F.vp.value)).toBe(true);
  } finally { back(); }
});

it('一箱砂粒按各自的投影大小连续选档，转镜不漏粒也不重复，缓存用完整索引',()=>{
  const radii = [80,42,25,24,13,6,5,3,1.7,1.45,1.37,0.5];
  const parts = [0,1,2].map(lod=>({lod,radii,start:40,n:11}));
  const read = cache=>{
    const out = [];
    grainSlices(parts,1,1.05,cache,(part,start,n,level)=>{
      expect(start).toBe(out.length);
      for(let i=0;i<n;i++) out.push([part.lod,level]);
    });
    return out;
  };
  const moving = read(false), stable = read(true);
  expect(moving.map(([lod])=>lod)).toEqual([0,1,1,2,2,2,2,2,2,2]);
  expect(moving.map(([,level])=>level)).toEqual([0,0,0,0,0,0,0,1,2,2]);
  expect(stable).toEqual(moving.map(([lod])=>[lod,0]));
  parts.forEach(p=>{p.n=1;});
  expect(read(false)).toEqual([[0,0]]);
  parts.forEach(p=>{p.n=0;});
  expect(read(false)).toEqual([]);
});

it.each(['plant','grass'])('相机停稳后复用 %s 的可见分箱，切镜、改景、换网格时重新筛选',name=>{
  const cam = new PerspectiveCamera(12,1,0.05,40), vp = new Matrix4();
  cam.coordinateSystem = WebGPUCoordinateSystem; cam.updateProjectionMatrix();
  cam.position.set(0,0.8,5);
  const g = new BoxGeometry(0.08,0.15,0.08), src = new InstancedMesh(g,undefined,2);
  g.computeBoundingBox(); src.name = name; src.material.userData.animated = true;
  src.parts = [0,1].map(start=>({src:g,start,n:1,first:0,count:36,lod:0}));
  src.parts.push(...src.parts.map(p=>({...p,lod:1,first:36})));
  const place = (i,x)=>src.setMatrixAt(i,new Matrix4().makeTranslation(x,0.8,0.3));
  place(0,0); place(1,0.1);
  const images = createImages(new Group().add(src)), c = images.slots[0].items[0].c;
  const draw = (x=0,live=true)=>{
    cam.lookAt(x,0.8,0.3); cam.updateMatrixWorld();
    vp.multiplyMatrices(cam.projectionMatrix,cam.matrixWorldInverse);
    return images.update([[1,0]],cam.position.toArray(),vp,450,live,!live);
  };
  try{
    expect(draw()).toBe(1);
    const run = c.drawn[0];
    expect(run).toMatchObject({start:0,n:2,first:0});
    expect(draw()).toBe(1);
    expect(c.drawn[0]).toBe(run);
    src.visible = false; expect(draw()).toBe(0);
    src.visible = true; expect(draw()).toBe(1);
    expect(draw(1.6)).toBe(0);
    place(1,1.6); images.refresh();
    expect(draw(1.6)).toBe(1);
    expect(c.drawn[0]).toMatchObject({start:1,n:1,first:0});
    expect(draw()).toBe(1);
    expect(c.drawn[0]).toMatchObject({start:0,n:1,first:0});
    g.userData.lods = new Map(); g.userData.carpet = true;
    expect(draw()).toBe(1);
    expect(c.drawn[0].first).toBe(36);
    expect(draw(0,false)).toBe(1);
    expect(c.drawn[0].first).toBe(0);
    expect(draw()).toBe(1);
    expect(c.drawn[0].first).toBe(36);
  }finally{ g.dispose(); src.material.dispose(); }
});

it('正面近景只裁完全出画的细长砂箱，折射入镜和原画仍可见',()=>{
  const cam = new PerspectiveCamera(20,1,0.05,40);
  cam.coordinateSystem = WebGPUCoordinateSystem; cam.updateProjectionMatrix();
  const interior = new Group(), src = new BoxGeometry(0.1,0.9,0.2);
  src.computeBoundingBox();
  const mesh = new InstancedMesh(src,undefined,1);
  mesh.name = 'grain';
  mesh.parts = [{src,start:0,n:1,first:0,count:36,lod:2,radii:[0.01]}];
  mesh.setMatrixAt(0,new Matrix4().makeTranslation(0.83,0.7,0.5));
  interior.add(mesh);
  const images = createImages(interior), vp = new Matrix4();
  const visible = (x,original=false)=>{
    cam.position.set(0,0.7,3); cam.lookAt(x,0.7,0.5); cam.updateMatrixWorld();
    vp.multiplyMatrices(cam.projectionMatrix,cam.matrixWorldInverse);
    images.update([[1,0]],cam.position.toArray(),vp,480,false,original,true);
    return images.slots[0].items[0].c.visible;
  };
  // 外接球碰到取景框，但近处的整箱都在右边。向右转镜后必须立刻恢复。
  expect(visible(0,true)).toBe(true);
  expect(visible(0)).toBe(false);
  expect(visible(0.83)).toBe(true);
  src.dispose(); mesh.material.dispose();
});

it('水下仰视裁掉画面下方的砂粒，保留水面镜像，回到俯视后原件重新入画',()=>{
  const interior = new Group(), src = new BoxGeometry(3*WY,0.01,0.01);
  src.computeBoundingBox();
  const mesh = new InstancedMesh(src,undefined,1);
  mesh.name = 'grain';
  mesh.parts = [{src,start:0,n:1,first:0,count:36,lod:2,radii:[0.1]}];
  mesh.setMatrixAt(0,new Matrix4().makeTranslation(0,WY*0.25,-0.5));
  interior.add(mesh);
  const images = createImages(interior), vp = new Matrix4();
  const visible = (height,original=false)=>{
    vp.makeOrthographic(-1,1,height+0.2,height-0.2,0,2,WebGPUCoordinateSystem);
    images.update([[5,0],[5,1]],[0,WY*0.5,0],vp,80,false,original);
    return images.slots.slice(0,2).map(s=>s.items[0].c.visible);
  };
  // 这箱很宽，两张像的外接球都会碰到取景框，要按盒子裁。缸里没有折射，原画也一样裁。
  expect(visible(1.75*WY,true)).toEqual([false,true]);
  expect(visible(1.75*WY)).toEqual([false,true]);
  expect(visible(0.25*WY)).toEqual([true,false]);
  src.dispose(); mesh.material.dispose();
});

it('岸草分箱只剔除取景框外的实例，镜头移动后重新入画，投影列表保持完整',()=>{
  const cam = new PerspectiveCamera(40,1,0.05,40);
  cam.coordinateSystem = WebGPUCoordinateSystem;
  cam.updateProjectionMatrix();
  const src = new BoxGeometry(), mesh = new InstancedMesh(src,undefined,2);
  src.computeBoundingBox();
  mesh.setMatrixAt(0,new Matrix4().makeTranslation(0,0,-5));
  mesh.setMatrixAt(1,new Matrix4().makeTranslation(12,0,-5));
  mesh.userData.bank = true;
  mesh.drawn = [0,1].map(start=>({src,start,n:1,first:0,count:36}));
  const crop = bankCulling(mesh,cam);
  expect(mesh.bankView.whole).toEqual([{first:0,count:36,start:0,n:2}]);
  for(const i of [0,1,0]){
    cam.position.x = i*12;
    cam.updateMatrixWorld();
    crop(new Matrix4().multiplyMatrices(cam.projectionMatrix,cam.matrixWorldInverse));
    expect(mesh.bankView.drawn.map(p=>p.start)).toEqual([i]);
    expect(mesh.drawn.map(p=>p.start)).toEqual([0,1]);
  }
  mesh.dispose(); src.dispose();
});

it('原画保留全部像素，实时采样保持宽高比，小窗口不会放大',()=>{
  expect(rasterSize(3840,2160,false)).toEqual([3840,2160]);
  expect(rasterSize(3840,2160,false,true)).toEqual([3840,2160]);
  expect(rasterSize(2880,1800,true,true)).toEqual([640,400]);
  expect(rasterSize(640,360,true)).toEqual([640,360]);
  const [w,h] = rasterSize(2880,1560,true);
  expect(w).toBeLessThan(2880);
  expect(Math.abs(w/h-2880/1560)).toBeLessThan(0.004);
});

it.each([true,false])('启动实时=%s，往返切换画质和下潜时恢复运动层、相机和背景分辨率',initial=>{
  const back = keepFrame(), mode = {live:initial,switchable:true}, scene = new Group(), interior = new Group(), exterior = new Group();
  const images = createImages(interior), camera = new PerspectiveCamera(40,1.6,0.05,40);
  camera.coordinateSystem = WebGPUCoordinateSystem; camera.updateProjectionMatrix();
  scene.add(interior,exterior,images.root);
  // 只记录场景和运动层的实际绘制目标，跳过独立的阴影和计算通道。
  let rt;
  const drawn = [], renderer = {
    getDrawingBufferSize:v=>v.set(2880,1800), getRenderTarget:()=>rt, setRenderTarget:v=>{rt=v;},
    getClearColor(){}, getClearAlpha:()=>1, setClearColor(){}, setMRT(){}, clear(){},
    render(object){ if(object===scene) drawn.push([rt.width,rt.height]); },
  };
  const tex = new Texture(), lamps = createLamps(renderer), mask = camera.layers.mask;
  const pipe = createPipeline(renderer,{mode,scene,interior,exterior,images,camera,lamps,
    gi:{sh:uniform(1)}, water:{caustic:tex,wave:tex}, env:tex, floor:tex, yaw:uniform(0)});
  for(const k of ['shadow','water','gi','cache']) pipe.skip.add(k);
  const frame = (z,live=true)=>{
    drawn.length = 0; mode.live = live;
    camera.position.set(0,WY/2,z); camera.lookAt(0,WY/2,-HD);
    pipe.render(1);
    expect(camera.layers.mask).toBe(mask);
    expect(F.res.value.toArray()).toEqual(drawn[0]);
    expect(pipe.stats.working).toEqual(drawn[0]);
    expect(pipe.stats.display).toEqual([2880,1800]);
    return drawn;
  };
  try{
    const [w,h] = rasterSize(2880,1800,true);
    const outside = [[w,h],[Math.round(w*2.25),Math.round(h*2.25)]];
    const close = [[640,400],[Math.round(w*1.875),Math.round(h*1.875)]];
    const inside = [[640,400],[Math.round(w*1.25),Math.round(h*1.25)]];
    if(!initial) expect(frame(9,false)).toEqual([[2880,1800]]);
    expect(frame(9)).toEqual(outside);
    expect(frame(9,false)).toEqual([[2880,1800]]);
    expect(frame(9)).toEqual(outside);
    expect(frame(3.9)).toEqual(outside);
    expect(frame(HD+0.01)).toEqual(close);
    expect(frame(3.9)).toEqual(close);
    expect(frame(0)).toEqual(inside);
    expect(frame(0,false)).toEqual([[2880,1800]]);
    expect(frame(0)).toEqual(inside);
    expect(frame(HD+0.01)).toEqual(close);
    expect(frame(4.5)).toEqual(outside);
  } finally { back(); tex.dispose(); }
});

it('只有摆动的荧光珊瑚写入稳定阴影标记，同样透光的硬珊瑚、水草和鱼不写',()=>{
  const fluor = new Texture(), sway = ()=>vec3(0), common = {albedo:vec3(1),trans:float(0.12)};
  const mark = options=>{
    const m = gMaterial({...common,...options});
    const w = m.mrtNode.outputNodes.gNor.nodes.at(-1);
    m.dispose();
    return w.method==='negate';
  };
  expect(mark({fluor,sway})).toBe(true);
  expect(mark({fluor})).toBe(false);
  expect(mark({sway})).toBe(false);
  expect(mark({prevPosition:vec3(0)})).toBe(false);
  fluor.dispose();
});

it('暖色鱼皮的标记只改变粗糙度符号，未标记的片元保持原值',()=>{
  const body = float(1).greaterThan(0.5);
  const m = gMaterial({albedo:vec3(1),prevPosition:vec3(0),slick:body,warmSkin:body,trans:float(0.05)});
  const w = m.mrtNode.outputNodes.gNor.nodes.at(-1);
  expect(m.userData.softCoral).toBe(false);
  expect(w.condNode).toBe(body);
  expect(w.ifNode.method).toBe('negate');
  expect(w.ifNode.aNode).toBe(w.elseNode);
  m.dispose();
});

it('室内缸三盏灯都复核半影，隔玻璃和透光表面也不能只看外圈，贴近礁石保留高采样',async()=>{
  // 场景在加载模块时编进 WGSL。先检查默认缸，再实际生成礁缸的光照函数。
  expect(lightFn().functionNode.code).toContain('let solidReef = false');
  const regular = /let refine = true && wet && h\.mir == 0\.0 && !slick && !tissue && !coral;/;
  expect(lightFn().functionNode.code).toMatch(regular);
  vi.stubGlobal('location',{search:'?scene=reef'});
  vi.resetModules();
  try{
    const {lightFn:reef,common} = await import('../desktop/src/passes.wgsl.js');
    const shader = reef().functionNode.code, gate = shader.match(/let solidReef = ([^;]+);/)?.[1];
    expect(shader).toContain('let coral = true && wet && !slick && packedN.w < 0.0;');
    expect(gate).toContain('true && budget > 0.5');
    expect(gate).toContain('h.pane == 5.0');
    expect(gate).toContain('mt.x == 0.0');
    expect(shader).toMatch(regular);
    expect(shader).toContain('1.0 - smoothstep( 1.15, 1.70, distance( h.W, cam ) ), solidReef');
    expect(shader.match(/vec2f\( 12, 20 \), close/g)).toHaveLength(2);
    expect(shader.match(/pcss\([^;]*,\s*coral,\s*refine,\s*mainCounts\s*\)/g)).toHaveLength(1);
    expect(shader.match(/pcss\([^;]*,\s*coral,\s*refine,\s*sideCounts\s*\)/g)).toHaveLength(2);
    const shadow = common.code.split('fn pcss(')[1].split('fn causticAt(')[0];
    expect(shadow).toContain('vec2i( min( nt - 2, 8 ), nt ), counts, refine && nt <= 5');
    expect(shadow).toContain('let nb0 = disk.x;');
    expect(shadow).toMatch(/if\(\s*!refine\s*\)\s*\{\s*if\(\s*nb < 0\.5[^}]*return 1\.0;\s*\}\s*if\(\s*nb >[^}]*return 0\.0;/);
    expect(shadow).toContain('let taps = disk.y;');
    expect(shadow).toContain('smoothstep( -2.0 * tb, 0.0, z - plane ), refine');
    vi.stubGlobal('location',{search:'?scene=stream'});
    vi.resetModules();
    const {lightFn:stream} = await import('../desktop/src/passes.wgsl.js');
    expect(stream().functionNode.code).toContain('let refine = false');
  }finally{
    vi.unstubAllGlobals();
    vi.resetModules();
  }
});

it('软珊瑚在镜头停稳后逐帧画进无抖动的细网格，转镜、小窗口和原画沿用常规深度',()=>{
  const back = keepFrame(), mode = {live:true}, scene = new Group(), interior = new Group(), exterior = new Group();
  const tex = new Texture(), mat = gMaterial({albedo:vec3(1),sway:()=>vec3(0),fluor:tex});
  const item = new Mesh(new BoxGeometry(0.5,0.5,0.5),mat);
  item.name = 'rockHi'; item.position.set(0,WY/2,0); item.updateMatrix(); interior.add(item);
  const images = createImages(interior), camera = new PerspectiveCamera(40,1.6,0.05,40);
  camera.coordinateSystem = WebGPUCoordinateSystem; camera.updateProjectionMatrix();
  camera.position.set(0,WY/2,9); camera.lookAt(0,WY/2,0);
  scene.add(interior,exterior,images.root);
  let rt, width = 2880, height = 1800, resolve, projection, grade, wave;
  const drawn = [], renderer = {
    getDrawingBufferSize:v=>v.set(width,height), getRenderTarget:()=>rt, setRenderTarget:v=>{rt=v;},
    getClearColor(){}, getClearAlpha:()=>1, setClearColor(){}, setMRT(){}, clear(){},
    render(object){
      if(object===scene && images.root.children.some(o=>o.visible && camera.layers.test(o.layers))){
        drawn.push([rt.width,rt.height]);
        projection = F.vpj.value.clone();
      } else if(rt?.textures?.[1]?.name==='detail'){
        grade = [object,rt]; wave = null;
      } else if(rt?.width===width && object.isQuadMesh) resolve = object;
      else if(grade && !wave && object.isQuadMesh) wave = [object,rt];
    },
  };
  camera.layers.enable(IMAGE_LAYER);
  const pipe = createPipeline(renderer,{mode,scene,interior,exterior,images,camera,lamps:createLamps(renderer),
    gi:{sh:uniform(1)},water:{caustic:tex,wave:tex},env:tex,floor:tex,yaw:uniform(0)});
  for(const k of ['shadow','water','gi']) pipe.skip.add(k);
  let t = 0;
  function frame(){
    drawn.length = 0;
    pipe.render(t+=1/60);
    expect(F.res.value.toArray()).toEqual(pipe.stats.working);
    return drawn;
  }
  try{
    const [w,h] = rasterSize(width,height,true);
    for(let i=0;i<4;i++) frame();
    expect(pipe.stats.cached).toBe(true);
    // 裁切只平移整数个细像素。斜率仍为工作网格的四倍，连续帧投影相同，绘制结束后还原抖动。
    const [[cw,ch]] = frame(), first = projection;
    expect(cw).toBeLessThan(4*w);
    expect(ch).toBeLessThan(4*h);
    expect(cw*first.elements[0]).toBeCloseTo(4*w*F.vp.value.elements[0]);
    expect(ch*first.elements[5]).toBeCloseTo(4*h*F.vp.value.elements[5]);
    const point = item.position.clone().applyMatrix4(first);
    for(const x of [(point.x+1)*cw/2,(1-point.y)*ch/2]) expect(x).toBeCloseTo(Math.round(x));
    expect(frame()).toEqual([[cw,ch]]);
    expect(projection.equals(first)).toBe(true);
    expect(F.vpj.value.equals(F.vp.value)).toBe(false);
    const resolved = shaderFor(resolve).fragmentShader;
    expect(resolved).toContain('driftHistory(');
    // 景深已经合成的区域逐帧跟随底图，不能把不同时刻的水光再按位置轮流写入。
    expect(resolved.includes('if( cur.a < 0.8 )')).toBe(true);
    expect(resolved.includes('mix( old, base, 0.17 )')).toBe(true);
    // 旋转相机时不能重新按采样相位更新虚焦区。旧颜色先收进当前邻域，以免拖影。
    expect(resolved).toContain('cur.a > 0.5 && ( cur.a < 0.8 || moving < 1.0 )');
    expect(resolved).toContain('mix( clamped, base, 0.35 )');
    expect(resolved).toContain('mix( output, mix( follow, track, moving ), soft )');
    // 底图和细节图必须用同一条轮廓判定。只隔开一路，另一路仍会在背板上留下浅边。
    const split = shaderFor(...grade).fragmentShader;
    const rays = [...split.matchAll(/if\s*\(\s*coralBorder\s*\)\s*\{\s*\w+\s*=\s*textureLoad\(\s*(\w+)/g)];
    expect(rays).toHaveLength(2);
    expect(rays[0][1]).toBe(rays[1][1]);
    // 白砂在 AgX 亮部的响应小于暗面。用固定指数拆分水光会把斜网纹带回细节图。
    const response = split.match(/0\.88\s*-\s*\(?\s*dot\([^;]*?\)\s*\*\s*0\.84\b/);
    expect(response).toBeTruthy();
    expect(/smoothstep\(\s*0\.45,\s*0\.85,/.test(split)).toBe(true);
    // 分相取样时水光单独跟踪。直接编译实际的多附件目标，检查轮廓滤波和水光同时写入。
    expect(wave[1]).toMatchObject({width:w,height:h});
    expect(wave[1].textures[1]).toMatchObject({name:'caustic',format:RedFormat,type:HalfFloatType});
    const filter = shaderFor(...wave).fragmentShader;
    expect(filter).toContain('textureGather( 3, mask');
    expect(filter).toContain('filterLight(');
    expect(filter).toContain('mix( was, now, max( reset');
    // 日出日落和分区调光只改变照明，不能把摆动的几何反复切回工作网格。
    for(let i=0;i<12;i++){
      F.lamp.value -= 0.002; F.room.value += 0.002;
      expect(frame()).toEqual([[cw,ch]]);
      expect(pipe.stats.cached).toBe(true);
    }
    F.see[0].value.x -= 0.1;                         // 真正改变底色时应重新缓存。
    expect(frame()).toEqual([[w,h]]);
    expect(pipe.stats.cached).toBe(false);
    for(let i=0;i<5;i++) frame();
    expect(pipe.stats.cached).toBe(true);
    camera.position.x += 0.3;
    expect(frame()).toEqual([[w,h]]);
    expect(pipe.stats.cached).toBe(false);
    width = 480; height = 300;
    for(let i=0;i<4;i++) frame();
    expect(pipe.stats.cached).toBe(true);
    expect(frame()).toEqual([[width,height]]);
    mode.live = false; width = 2880; height = 1800;
    expect(frame()).toEqual([[width,height]]);
    expect(pipe.stats.cached).toBe(false);
  } finally { back(); tex.dispose(); item.geometry.dispose(); mat.dispose(); }
});

// 预热时静物缓存和本帧深度指向同一纹理。用 three 真正生成的着色器查裁切和绑定，
// 避免只看 material.maskNode 就误以为自定义 fragmentNode 也会执行它。
function shaderFor(mesh,target=new RenderTarget(16,16,{depthBuffer:false})){
  const r = new WebGPURenderer({canvas:{width:16,height:16}});
  r._bindings = undefined;
  r.hasFeature = ()=>false;
  r.backend.capabilities.getUniformBufferLimit = ()=>65536;
  r.setRenderTarget(target);
  const b = r.backend.createNodeBuilder(mesh,r);
  b.scene = new Scene(); b.camera = new PerspectiveCamera(); b.material = b.context.material = mesh.material;
  b.build();
  target.dispose();
  return b;
}

it('斜看水线时鳍膜也按入射面裁切，避免在微粒前多出一层遮挡',()=>{
  const geometry = new BoxGeometry(), c = vec3(1), zero = float(0);
  const forward = {position:positionGeometry,prevPosition:positionGeometry,color:c,normal:c,alpha:float(0.8),thickness:zero,rootDepth:zero,eye:zero};
  const source = {userData:{src:{geometry,opaque:0,forward}},visible:true,drawn:[{start:0,n:1}]};
  const g = new RenderTarget(16,16,{depthTexture:new DepthTexture(16,16)}), d = texture(g.depthTexture), t = new Texture();
  const layer = createForward({root:{children:[source]}},{
    vivid:zero,tD:d,K:c,lampCol:c,P0:c,P1:c,P2:c,M0:uniform(new Matrix4()),T0:d,LS:zero,
    sh:instancedArray(1,'vec4'),cT:texture(t),cS:sampler(texture(t)),kCau:zero,kDirect:zero,kGI:zero,
  });
  const target = new RenderTarget(16,16,{depthBuffer:false,count:2});
  target.textures[0].name = 'radiance'; target.textures[1].name = 'moments';
  let program;
  layer.render({setRenderTarget(){},setMRT(){},render(root){ program = shaderFor(root.children[0],target); }},new PerspectiveCamera());
  expect(program.fragmentShader).toContain('keepN(');
  geometry.dispose(); t.dispose(); g.dispose();
});

it.each([16,17])('纹理上限 %i 时微粒独立裁切，不投硬阴影，拍照和诊断使用同种子的原球面',limit=>{
  const back = keepFrame(), mode = {live:true}, scene = new Group(), interior = new Group(), exterior = new Group();
  const [mote] = createParticles({air:null,seed:11,bedY:()=>0});
  interior.add(mote);
  const images = createImages(interior), camera = new PerspectiveCamera(30,1.6,0.05,40);
  camera.coordinateSystem = WebGPUCoordinateSystem; camera.updateProjectionMatrix();
  camera.position.set(0,1.15,9); camera.lookAt(0,0.8,0);
  scene.add(interior,exterior,images.root);
  const proxy = images.root.children[0], original = proxy.layers.mask, shadow = mote.layers.mask;
  const textures = Array.from({length:4},()=>new Texture()), submitted = [], layers = [];
  let checked = false;
  const renderer = {
    backend:{device:{limits:{maxSampledTexturesPerShaderStage:limit}}},
    getDrawingBufferSize:v=>v.set(2880,1800), getRenderTarget:()=>null, setRenderTarget(){}, initRenderTarget(){},
    getClearColor(){}, getClearAlpha:()=>1, setClearColor(){}, setMRT(){}, clear(){},
    render(root){
      if(root===scene) return;
      if(root.isQuadMesh && F.res.value.x!==pipe.targets.g.width) layers.push(root);
      root.traverseVisible(m=>{
        if(m.source!==proxy) return;
        expect(root.isQuadMesh).toBe(true);
        submitted.push(m);
      });
    },
  };
  const pipe = createPipeline(renderer,{mode,scene,interior,exterior,images,camera,lamps:createLamps(renderer),
    gi:{sh:instancedArray(1,'vec4')}, water:{caustic:textures[0],wave:textures[1]}, env:textures[2], floor:textures[3], yaw:uniform(0)});
  for(const k of ['shadow','water','gi','cache']) pipe.skip.add(k);
  try{
    for(const [live,photo,view=0] of [[true,false],[false,true],[false,false],[true,false,1],[true,false]]){
      submitted.length = 0;
      mode.live = live;
      pipe.view.value = view;
      pipe.render(1,{photo});
      expect(proxy.visible).toBe(true);
      const sphere = photo || !!view;
      expect(proxy.layers.mask).toBe(sphere ? original : 0);
      expect(mote.layers.mask).toBe(sphere ? shadow : 0);
      expect(submitted).toHaveLength(sphere ? 0 : 1);
      if(sphere) continue;
      const [{geometry}] = submitted;
      expect(geometry.index.count).toBe(6);
      expect(geometry.instanceCount).toBe(620);
      expect(geometry.attributes.aSeed).toBe(mote.geometry.attributes.aSeed);
      if(live && !checked){
        expect(layers).toHaveLength(2);
        const b = shaderFor(submitted[0]);
        expect(b.vertexShader).toContain('keepN(');
        // 被另一块玻璃接收的粒子，四个顶点都应从近裁面外消失。
        expect(b.vertexShader).toMatch(/vec4(?:f|<f32>)\(\s*0\.0,\s*0\.0,\s*-1\.0,\s*1\.0\s*\)/);
        expect(b.fragmentShader).toContain('discard');
        const texturesOf = s=>s.uniforms.fragment.filter(v=>v.node.value?.isTexture);
        expect(texturesOf(b).filter(v=>v.node.value.isDepthTexture)).toHaveLength(4);
        expect(texturesOf(b).length).toBeLessThanOrEqual(16);
        const fish = texturesOf(shaderFor(layers[0]));
        expect(fish.length).toBeLessThanOrEqual(limit);
        expect(fish.filter(v=>v.node.value.isDepthTexture)).toHaveLength(limit===17 ? 6 : 5);
        checked = true;
      }
      // 原画的微粒已进景深缓冲。实时重建的成片在输出时合成，回读也要画一次。
      submitted.length = 0;
      pipe.present(null);
      expect(submitted).toHaveLength(live ? 1 : 0);
    }
    submitted.length = 0;
    expect(checked).toBe(true);
    mote.visible = false;
    pipe.render(2);
    expect(submitted).toHaveLength(0);
  } finally { back(); textures.forEach(t=>t.dispose()); mote.geometry.dispose(); mote.material.dispose(); }
});

it('运动层覆盖水体投影，贴近或进入水中保守用整幅',()=>{
  const camera = new PerspectiveCamera(30,16/9,0.05,40);
  camera.coordinateSystem = WebGPUCoordinateSystem; camera.updateProjectionMatrix();
  for(const pos of [[0,1.15,9],[5.4,4.3,5.6],[0.1,0.6,0.4]]){
    camera.position.set(...pos); camera.lookAt(0,0.8,0); camera.updateMatrixWorld();
    const vp = new Matrix4().multiplyMatrices(camera.projectionMatrix,camera.matrixWorldInverse);
    const r = waterRect(vp.elements,new Vector4());
    if(pos[2]<HD) expect(r.toArray()).toEqual([0,0,1,1]);
    for(const x of [-HW,0,HW]) for(const y of [0,WY]) for(const z of [-HD,0,HD]){
      const p = new Vector3(x,y,z).applyMatrix4(vp);
      if(Math.max(Math.abs(p.x),Math.abs(p.y))>1) continue;
      expect(Math.abs(((1+p.x)/2-r.x)/r.z-0.5)).toBeLessThanOrEqual(0.5);
      expect(Math.abs(((1-p.y)/2-r.y)/r.w-0.5)).toBeLessThanOrEqual(0.5);
    }
  }
});

it('静态顶点变换可以复用，水草与游鱼保持动态，切镜立即退出缓存',()=>{
  expect(gMaterial({albedo:vec3(1),position:positionGeometry}).userData.animated).toBe(false);
  expect(gMaterial({albedo:vec3(1),sway:()=>vec3(0)}).userData.animated).toBe(true);
  expect(gMaterial({albedo:vec3(1),position:positionGeometry,prevPosition:positionGeometry}).userData.animated).toBe(true);
  const scene = new Group();
  const c = createScenery({},()=>new RenderTarget(1,1,{count:4,depthTexture:new DepthTexture(1,1)}),scene,null,scene);
  expect([false,true,true,true,true,false,true].map(v=>c.begin(v))).toEqual([false,false,false,true,true,false,false]);
  c.cache.dispose();
});

/** 按相存静物要用到的渲染器接口。oom 为真时模拟显存不够 */
const phaseRenderer = (oom=false)=>{ const renderer = { autoClear:true, setRenderTarget:vi.fn(), getRenderTarget:()=>null, render:vi.fn(), initRenderTarget:vi.fn(), carried:vi.fn(),
  backend:{ get:()=>({texture:{createView(){}}}), device:{ queue:{submit(){}}, createCommandEncoder(){ return {copyTextureToTexture:renderer.carried,beginRenderPass:()=>({end(){}}),finish(){}}; }, pushErrorScope:vi.fn(), popErrorScope:()=>Promise.resolve(oom ? new Error('oom') : null) } } }; return renderer; };

it.each([1,4.5])('每帧只补一相静物，按 %f 倍选档，满一轮后全部复用，切镜清空旧相位',async step=>{
  const scene = new Group(), targets = [], back = keepFrame();
  const make = ()=>{
    const rt = new RenderTarget(2,2,{count:4,depthTexture:new DepthTexture(2,2)});
    targets.push(rt);
    return rt;
  };
  const renderer = phaseRenderer();
  const scenery = createScenery(renderer,make,scene,null,scene,true), phases = 16;
  const update = vi.fn(), g = make();
  try{
    // 显存先试着分配，成功的消息下一拍才到，这之前照常逐帧重画
    for(let i=0;i<3;i++) expect(scenery.begin(true,g)).toBe(false);
    await Promise.resolve();
    expect(renderer.initRenderTarget).toHaveBeenCalledTimes(phases);
    for(let round=0;round<2;round++){
      expect(scenery.begin(false,g)).toBe(false);
      expect(scenery.begin(true,g)).toBe(false);
      expect(scenery.begin(true,g)).toBe(false);
      for(let i=0;i<phases*2;i++){
        F.frame.value = 7+round*phases*2+i;
        expect(scenery.begin(true,g)).toBe(true);
        scenery.draw(g,update,step);
        expect(update.mock.calls.filter(([dynamic])=>!dynamic)).toHaveLength(round*phases+Math.min(i+1,phases));
        expect(renderer.autoClear).toBe(true);
      }
    }
    expect(renderer.initRenderTarget).toHaveBeenCalledTimes(phases);
    // 每帧把这一相的四张附件和深度搬到工作缓冲
    expect(renderer.carried).toHaveBeenCalledTimes(phases*4*4);      // 三张附件加深度，速度直接清零
    expect(update.mock.calls.filter(([dynamic])=>dynamic)).toHaveLength(phases*4);
    expect(update.mock.calls.every(([dynamic,k])=>k===(dynamic ? 1 : step))).toBe(true);
  } finally { back(); targets.forEach(t=>t.dispose()); }
});

it('显存不够时一直逐帧重画并交还已占的部分，换尺寸后再试',async()=>{
  const scene = new Group(), warn = vi.spyOn(console,'warn').mockImplementation(()=>{}), targets = [];
  const make = ()=>{ const rt = new RenderTarget(64,32,{count:4,depthTexture:new DepthTexture(64,32)}); targets.push(rt); return rt; };
  const scenery = createScenery(phaseRenderer(true),make,scene,null,scene,true), g = make();
  for(let i=0;i<8;i++){ expect(scenery.begin(true,g,true)).toBe(false); await Promise.resolve(); await Promise.resolve(); }
  expect(warn).toHaveBeenCalledTimes(1);
  expect(targets.slice(1,-1).every(t=>t.width===1)).toBe(true);
  g.setSize(32,16);
  expect(scenery.begin(true,g,true)).toBe(false); await Promise.resolve(); await Promise.resolve();
  expect(warn).toHaveBeenCalledTimes(2);
  targets.forEach(t=>t.dispose());
});

it('网点水管在原画里每帧照画，流畅模式随静物存下',async()=>{
  const scene = new Group(), pipe = new Mesh(new BoxGeometry()), rock = new Mesh(new BoxGeometry()), back = keepFrame(), seen = [];
  pipe.material.userData.grainy = true; scene.add(pipe,rock);
  const make = ()=>new RenderTarget(2,2,{count:4,depthTexture:new DepthTexture(2,2)}), renderer = phaseRenderer(), g = make();
  renderer.render = ()=>seen.push([pipe.visible,rock.visible]);
  const scenery = createScenery(renderer,make,scene,null,scene,true);
  try{
    for(const [full,still,moving] of [[true,[false,true],[true,false]],[false,[true,true],[false,false]]]){
      for(let i=0;i<4;i++){ scenery.begin(true,g,full); await Promise.resolve(); }
      seen.length = 0; F.frame.value = 5; scenery.draw(g,()=>{},1);
      expect(seen).toEqual([still,moving]);
    }
  } finally { back(); }
});

it('软珊瑚与分批水草在几何线程内排序，保留每段的顶点号、朝向和重复面',async()=>{
  const worker = { postMessage:vi.fn() };
  vi.stubGlobal('self',worker);
  try{
    await import('../desktop/src/realtime/lod.worker.js');
    // 分散存放的两个扇面，顶点编号不连续，最后一面重复。
    const faces = [3,13,14, 61,72,73, 3,14,15, 61,73,74, 3,15,16, 61,74,75, 3,13,14];
    const tri = a=>Array.from({length:a.length/3},(_,i)=>Array.from(a.slice(i*3,i*3+3))).sort();
    const data = [Uint16Array,Uint32Array,Uint32Array].map((Type,i)=>({index:new Type(faces),parts:[],reuse:i<2}));
    await worker.onmessage({data});
    const [{ordered,error},buffers] = worker.postMessage.mock.calls[0];
    expect(error).toBeUndefined();
    expect(ordered[2]).toBeUndefined();
    for(const a of ordered.slice(0,2)){
      expect(tri(a)).toEqual(tri(faces));
      expect(Array.from(a)).not.toEqual(faces);
      expect(buffers).toContain(a.buffer);
    }
    // 两个品种共用一张索引表。各档都按相同精度减面，排序不能把一株的面挪给另一株。
    const position = [], index = [], parts = [];
    for(let k=0;k<2;k++){
      const first = index.length;
      for(let y=0;y<9;y++) for(let x=0;x<9;x++) position.push(x+10*k,y,0);
      for(let i=0;i<64;i++){
        const j = i*17%64, v = k*81+Math.floor(j/8)*9+j%8;
        index.push(v,v+1,v+9,v+9,v+1,v+10);
      }
      parts.push({first,count:index.length-first,levels:[[86,0.1],[56,0.2]]});
    }
    const job = {parts,position:new Float32Array(position),index:new Uint32Array(index)};
    await worker.onmessage({data:[job,{...job,reorderLods:true}]});
    const [{result,ordered:base,error:fail},sent] = worker.postMessage.mock.calls[1];
    expect(fail).toBeUndefined();
    expect(base).toEqual([undefined,undefined]);
    expect(Array.from(job.index)).toEqual(index);
    for(const [i,levels] of result[1].entries()) for(const [j,a] of levels.entries()){
      const before = result[0][i][j];
      expect(tri(a)).toEqual(tri(before));
      expect(a).not.toEqual(before);
      expect(sent).toContain(a.buffer);
    }
  }finally{ vi.unstubAllGlobals(); }
});

it('分档只增加索引，实例数、原顶点和整鱼的原始范围不变，切回原画画完整鳍膜',()=>{
  const src = new InstancedBufferGeometry().copy(new BoxGeometry());
  src.instanceCount = 7;
  const parts = [{first:0,count:24},{first:24,count:12}];
  const idx = src.index.array;
  const view = indexedView(src,parts,[[idx.slice(0,12),idx.slice(0,6)],[null,idx.slice(24,27)]]);
  expect(view.instanceCount).toBe(7);
  expect(view.attributes.position).toBe(src.attributes.position);
  expect(view.index.array.slice(0,36)).toEqual(idx);
  expect(view.drawRange).toEqual({start:0,count:36});
  expect(view.userData.lods.get(24)[1]).toEqual(parts[1]);
  expect([400,160,20].map(fishDetail)).toEqual([0,1,2]);
  const draw = vi.fn(), pass = Object.create({drawIndexed:draw});
  const backend = {get:()=>({currentPass:pass}), draw:()=>pass.drawIndexed(36,7)};
  const mode = {live:true}, object = {geometry:view,opaque:24,userData:{}};
  installBatch({backend},mode);
  backend.draw({object});
  expect(draw.mock.calls).toEqual([[6,7,48,0,0],[3,7,54,0,0]]);
  expect(pass.drawIndexed).toBe(draw);
  object.drawn = [{...parts[1],start:4,n:2,lodLevel:2}]; mode.live = false;
  backend.draw({object});
  expect(draw).toHaveBeenLastCalledWith(12,2,24,0,4);
  expect(src.index.count).toBe(36);
});

it('拍照切回原画，即使中途失败也恢复实时模式、时钟和显示倍率',async()=>{
  const mode = {live:true}, clock = {t:12}, cut = vi.fn();
  let ratio = 2;
  const renderer = {domElement:{width:1920,height:1080},getPixelRatio:()=>ratio,setPixelRatio:r=>{ratio=r;},backend:{device:{limits:{maxTextureDimension2D:8192}}}};
  const pipe = {mode,cut,glass:{set(){}},render(t,opts){expect(opts.photo).toBe(true);expect(mode.live).toBe(false);expect(ratio).toBe(4);throw Error('拍照中断');}};
  const photo = createPhoto({renderer,pipe,fish:{hold(){}},feed:{update(){}},clock,name:'测试'});
  await expect(photo.shoot()).rejects.toThrow('拍照中断');
  expect([mode.live,clock.hold,photo.busy,ratio]).toEqual([true,false,false,2]);
  expect(cut).toHaveBeenCalledOnce();
});
