/* ================================================================
 * 水的存在感：气石气泡柱 + 悬浮微粒。位置是时间的闭式函数，上一帧位置同样可求，运动向量自然正确
 * 气泡在水里近乎一面小球镜（掠射全反射），用高金属度 + 极低粗糙度表示；微粒只是几毫米分之一的絮状物，靠灯光照亮
 * ================================================================ */
import { AddEquation, CustomBlending, Group, NodeMaterial, OneFactor, OneMinusSrcAlphaFactor, SrcAlphaFactor, ZeroFactor,
  IcosahedronGeometry, InstancedBufferGeometry, InstancedBufferAttribute, Mesh, PlaneGeometry, Sphere, Vector3 } from 'three/webgpu';
import { attribute, Discard, float, Fn, If, fract, ivec2, normalGeometry, positionGeometry, positionWorld, screenCoordinate,
  sin, smoothstep, texture, uniformTexture, varying, vec2, vec3, vec4, wgslFn } from 'three/tsl';
import { mergeVertices } from 'three/addons/utils/BufferGeometryUtils.js';
import { HX, HZ, REACH, UNIT_M, WY } from './dims.js';
import { coc } from './dof.js';
import { F } from './frame.js';
import { gMaterial, keepN, opticsCode, warpN } from './gbuffer.js';
import { membraneFn, frontWaterFn } from './passes.wgsl.js';
import { DYN_LAYER } from './lamps.js';
import { mulberry } from './build/kit.js';

const ign = p => fract(float(52.9829189).mul(fract(p.dot(vec2(0.06711056, 0.00583715)))));
/** 水里的气泡近看是一圈亮边：掠射处全反射像镜子，正中几乎透明。透明用逐帧抖动的镂空表示，交给 TAA 抹匀 */
const rim = () => { const ndv = varying(normalGeometry).normalize().dot(F.cam.sub(positionWorld).normalize()).abs(); return smoothstep(0.93, 0.50, ndv).mul(0.9).add(smoothstep(0.55, 0.95, varying(normalGeometry).normalize().y).mul(0.35)).sub(ign(screenCoordinate.xy.add(F.frame.mul(5.588)))).add(0.5); };
function cloud(n, detail, fill, pos, size, look, name){
  const src = mergeVertices(new IcosahedronGeometry(1,detail).deleteAttribute('uv').deleteAttribute('normal')); src.computeVertexNormals();
  const g = new InstancedBufferGeometry(); g.index = src.index; g.setAttribute('position', src.attributes.position); g.setAttribute('normal', src.attributes.normal); g.instanceCount = n;
  const a = new Float32Array(n*4); for(let i=0;i<n;i++) a.set(fill(i), i*4); g.setAttribute('aSeed', new InstancedBufferAttribute(a,4));
  g.boundingSphere = new Sphere(new Vector3(0,WY/2,0), REACH);
  const s = attribute('aSeed','vec4'), at = t => positionGeometry.mul(size(s,t)).add(pos(s,t));
  const m = new Mesh(g, gMaterial({ ...look, position:at(F.time), prevPosition:at(F.ptime), normal:varying(normalGeometry).normalize() }));
  m.frustumCulled = false; m.name = name; m.layers.set(DYN_LAYER); m.matrixAutoUpdate = false; return m;
}
// 拍照、阴影和播放共用种子、轨迹与世界半径。
const phase = (s,t) => fract(s.x.add(t.mul(0.0035).mul(s.w.add(0.3))));
const drift = (s,t) => vec3(
  phase(s,t).mul(2).sub(1).mul(HX-0.03).add(sin(t.mul(0.31).add(s.y.mul(50))).mul(0.02)),
  s.y.mul(WY-0.34).add(0.30).add(sin(t.mul(0.23).add(s.x.mul(60))).mul(0.025)),
  s.z.mul(2).sub(1).mul(HZ-0.03).add(sin(t.mul(0.27).add(s.w.mul(60))).mul(0.02)));
const radius = s => s.w.mul(s.w).mul(0.0011).add(0.0007);
const pigment = vec3(0.62,0.58,0.48);

// 沿世界坐标三个轴各挪一个半径，经同一块玻璃折射，得到球在像面上的两行投影微分。
// 叉积长度乘 π 是投影椭圆的面积。斜视缸角时同一颗微粒在各块玻璃上的大小并不相同。
const footprint = wgslFn(/* wgsl */`fn moteFootprint( P: vec3f, R: f32, clip: vec4f, vp: mat4x4f, cam: vec3f, pane: f32, res: vec2f, variance: f32 ) -> vec3f {
  let center = clip.xy / max( clip.w, 0.001 );
  var x = vec3f( 0.0 ); var y = vec3f( 0.0 );
  for( var i = 0; i < 3; i++ ){
    var q = P; q[i] += R;
    let c = vp * vec4f( warpP( q, cam, pane ), 1.0 );
    let d = ( c.xy / max( c.w, 0.001 ) - center ) * 0.5 * res;
    x[i] = d.x; y[i] = d.y;
  }
  let sigma = sqrt( variance + 0.5 * vec2f( dot( x, x ), dot( y, y ) ) );
  return vec3f( sigma, length( cross( x, y ) ) / ( 2.0 * sigma.x * sigma.y ) );
}`, [opticsCode]);

/** 直径不到一像素的球会在穿过采样中心时突然亮起。
 * 展开折射后的粒心，按像素连续分配投影面积，保留原种子、运动和深度。 */
function moteSprites(src,{dof,odd,display,light,water,volume,front,budget,exposure,grade}){
  const quad = new PlaneGeometry(2,2), geometry = new InstancedBufferGeometry();
  geometry.setIndex(quad.index);
  geometry.setAttribute('position',quad.attributes.position);
  geometry.setAttribute('aSeed',src.attributes.aSeed);
  geometry.instanceCount = src.instanceCount;
  const s = attribute('aSeed','vec4'), corner = positionGeometry.xy.mul(3.5);
  const position = drift(s,F.time);
  // 漂至缸边时会从另一端重新入水。按各自的速度在接缝前后各渐变四分之一秒。
  const u = phase(s,F.time), fade = smoothstep(0,s.w.add(0.3).mul(0.0035*0.25),u.min(u.oneMinus()));
  // 直接按粒子视距算弥散圆。均匀圆盘半径 r 对应的单轴方差是 r²/4。
  const [a,b] = dof.focus.map(t=>texture(t.texture).load(ivec2(0)).r);
  const focus = odd.greaterThan(0.5).select(a,b);
  const W = warpN(position,F.cam,F.pane,F.mirror), clip = F.vp.mul(vec4(W,1));
  const r = coc({z:clip.z.div(clip.w),focus,nf:dof.nf,k:dof.k,px:dof.scale}).mul(display.y).div(F.res.y).toVar();
  // 高斯积分为 2πσxσy，峰值按投影面积归一。实时模式在显示网格上直接合成，额外保留一点滤波宽度。
  const variance = r.mul(r).mul(0.25).add(0.38).add(budget.mul(0.24));
  const shape = footprint({ P:position, R:radius(s), clip, vp:F.vp, cam:F.cam, pane:F.pane, res:display, variance }).toVar();
  const offset = corner.mul(shape.xy).mul(2).div(display).mul(clip.w);
  const spread = varying(corner), alpha = varying(shape.z.mul(fade)).mul(spread.dot(spread).mul(-0.5).exp());
  const m = new NodeMaterial();
  m.transparent = true; m.depthTest = m.depthWrite = m.lights = m.fog = false;
  m.blending = CustomBlending; m.blendEquation = AddEquation;
  m.blendSrc = SrcAlphaFactor; m.blendDst = OneMinusSrcAlphaFactor;
  m.blendSrcAlpha = ZeroFactor; m.blendDstAlpha = OneFactor;
  m.positionNode = position;
  // 四个顶点共用粒心的入射面。斜看水线时，错误玻璃面上的整片在光栅化之前就裁掉。
  const keep = keepN(W,position,F.cam,F.pane,F.mirror,F.multi);
  m.vertexNode = keep.greaterThan(0.5).select(clip.add(vec4(offset,0,0)),vec4(0,0,-1,1));
  const center = varying(clip);
  // 切换画质时会改绑到鱼层，不能因预热时与背景同源而合并绑定。
  const depth = uniformTexture(light.tD.value);
  m.fragmentNode = Fn(()=>{
    If(alpha.lessThanEqual(0.0001),()=>Discard());
    const uv = screenCoordinate.xy.div(display).toVar();
    const ray = uv.add(F.jitter.div(F.res)).toVar(), px = ray.mul(F.res).clamp(0,F.res.sub(1)).toVar();
    const z = center.z.div(center.w).toVar(), coverage = alpha.toVar();
    const at = uv.toVar(), back = light.tD.load(px).toVar();
    const original = ()=>{ coverage.mulAssign(dof.transmittance(z)); };
    if(front) If(budget.greaterThan(0.5),()=>{
      // 实时模式的鱼体和造景不在同一张深度图上。鱼层按水体裁切，坐标要还原到它自己的视口。
      const hit = front.background(uv,vec2(z),3).toVar();
      at.assign(uv.sub(front.rect.xy).div(front.rect.zw));
      back.assign(hit.x);
      // 只透过少数采样点的缝隙时逐渐收掉漏光，防止细枝边缘间歇冒出一颗亮点。
      coverage.mulAssign(hit.y.mul(smoothstep(0,0.5,hit.y)).mul(front.transmittance(at,z)));
    }).Else(original);
    else original();
    const size = vec2(depth.size());
    const layer = membraneFn({ ...light,tD:depth,P:positionWorld,N:vec3(0,1,0),pigment:pigment.mul(0.42),alpha:coverage,
      thickness:float(0),rootDepth:float(0),projB:float(1),eye:float(0),mote:float(1),px:at.mul(size),clip:center,
      pane:F.pane,mir:F.mirror,cam:F.cam,jitter:F.jitter.mul(budget.oneMinus()),res:size,plain:F.plain }).toVar();
    const radiance = layer.element(0), tau = radiance.w;
    const tint = radiance.rgb.div(tau.max(0.0001));
    // 显示空间混合的亮点比线性光下暗，按光学厚度补偿，避免放大后中心过曝。
    const cover = tau.mul(budget.mul(0.50).add(1)).negate().exp().oneMinus();
    const lit = frontWaterFn({...water,direct:vec3(0),uv:ray,z:float(1),id:float(0),back,tint,cover,filmZ:z,
      scatter:volume.sample(ray).level(0).rgb}).toVar();
    // 原画在景深后按线性光混合。实时重建在波面偏移之后叠到成片，颜色先过相同的曝光和调色。
    const result = vec4(lit.rgb,lit.a.mul(0.42)).toVar();
    if(front) If(budget.greaterThan(0.5),()=>{
      result.assign(vec4(grade(lit.rgb.mul(exposure),px,null),lit.a));
    });
    return result;
  })();
  return {geometry,material:m,depth};
}

/** 微粒有自己的投影和受光，不从后面物体借波纹位移或历史颜色。 */
export function createMotes(images,options){
  const proxies = images.root.children.filter(o=>o.name==='mote');
  if(!proxies.length) return null;
  const src = proxies[0].userData.src;
  const {geometry,material,depth} = moteSprites(src.geometry,options);
  // 不透明的全屏三角形先写满目标，透明微粒紧接着混合。共用一次渲染通道，
  // 避免为了几百个小点把整个 Retina 颜色附件再读写一遍。两张交替使用的目标各挂一组实例。
  function attach(quad){
    const group = new Group();
    for(const proxy of proxies){
      const mesh = new Mesh(geometry,material);
      mesh.userData = proxy.userData; mesh.source = proxy; mesh.frustumCulled = false;
      group.add(mesh);
    }
    quad.add(group);
    return group;
  }
  const original = options.dof.output.map(attach), live = options.resolve?.show.map(attach);
  // 播放时半透明微粒只接收阴影，不往灯的深度图投不透明黑点。拍照和材质诊断仍用原球面。
  const masks = [src,...proxies].map(o=>[o,o.layers.mask]);
  return {
    useSphere(on){
      for(const [o,mask] of masks) o.layers.mask = on ? mask : 0;
    },
    prepare(i,upscale,enabled){
      original[i].visible = enabled && !upscale;
      if(live) live[i].visible = enabled && upscale;
      if(!enabled) return;
      depth.value = upscale ? options.front.tD.value : options.light.tD.value;
      for(const mesh of (upscale ? live : original)[i].children) mesh.visible = mesh.source.visible;
    },
  };
}
/** @param {{ air:{x:number,z:number}|null, bedY:(x:number,z:number)=>number, seed:number, motes?:number }} o motes 悬浮微粒的多少，1 = 620 粒 */
export function createParticles({ air, bedY, seed, motes=1 }){
  const rng = mulberry(seed+71), out = [];
  if(air){
    const y0 = bedY(air.x,air.z)+0.03, H = WY-y0;
    // 上升速度随直径增大：直径 1.6～6 毫米的气泡在水里每秒升 15～22 厘米，气石带起的水流再加 6 厘米。大泡走之字、横移更明显；越往上水压越小、略微长大
    const slow = 0.21/(H*UNIT_M), more = 0.07/(H*UNIT_M);
    const rise = (s,t) => fract(s.x.add(t.mul(s.y.mul(more).add(slow)))), pos = (s,t) => { const k = rise(s,t), w = sin(t.mul(s.w.mul(12).add(12)).add(s.x.mul(40))).mul(0.018).mul(k.add(0.2)); return vec3(float(air.x).add(s.z.sub(0.5).mul(k.mul(0.22).add(0.045))).add(w), float(y0).add(k.mul(H-0.012)), float(air.z).add(s.w.sub(0.5).mul(k.mul(0.20).add(0.04))).add(w.mul(0.7))); };
    out.push(cloud(170, 2, ()=>[rng(), rng()**1.6, rng(), rng()], pos, (s,t)=>s.y.mul(0.0085).add(0.0030).mul(rise(s,t).mul(0.25).add(0.85)), { albedo:vec3(0.86,0.90,0.92), rough:float(0.10), metal:float(0.95), alpha:rim() }, 'bubble'));
  }
  out.push(cloud(Math.round(620*motes), 1, ()=>[rng(), rng(), rng(), rng()], drift, radius, { albedo:pigment, rough:float(0.9), trans:float(0.6) }, 'mote'));
  return out;
}
