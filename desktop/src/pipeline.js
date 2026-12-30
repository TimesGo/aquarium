/* ================================================================
 * 帧图（全部显式调度，不用 PassNode）：
 *   灯具阴影 → 波面 / 焦散 → GI 计算 → G-buffer（逐张成像）→ 样板鱼鳍与角膜 → 光照 → SSGI / 体积光（半分辨率）→ 合成 → 界面 → TAA → 景深 → 泛光 → AgX 输出 → 界面玻璃（有界面时才画）
 * ================================================================ */
import { RenderTarget, HalfFloatType, FloatType, UnsignedByteType, RGBAFormat, RGFormat, NearestFilter, LinearFilter, LinearMipmapLinearFilter, DepthTexture,
  MathUtils, NodeMaterial, QuadMesh, NoBlending, RepeatWrapping, Color, Vector2, Vector4 } from 'three/webgpu';
import { uv, screenCoordinate, texture, sampler, mrt, vec2, vec3, vec4, uniform, Fn, If, agxToneMapping, sRGBTransferOETF, mix, smoothstep, dot, exp, float, fract, sin, pow } from 'three/tsl';
import { GLOW, OPEN, PANE, REACH } from './dims.js';
import { F, advanceFrame, trackBackground } from './frame.js';
import { createForeground } from './realtime/foreground.js';
import { createResolve, rasterSize } from './realtime/resolve.js';
import { coralBorder, RIM_ALPHA } from './realtime/coral.js';
import { bankCulling, createScenery } from './realtime/scenery.js';
import { createRanges } from './nature/ranges.js';
import { densePlanting } from './realtime/detail.js';
import { bias, gMRT } from './gbuffer.js';
import { createForward } from './fish/forward.js';
import { createMotes } from './particles.js';
import { createDof } from './dof.js';
import { createGlass } from './glass/pass.js';
import { activeImages } from './optics.js';
import { FOAM, lightFn, indFn, ssgiFn, volFn, compFn, backdropFn, faceFn, offsetFn, taaFn, prefilterFn } from './passes.wgsl.js';

export const VIEWS = { final:0, albedo:1, normal:2, roughness:3, indirect:4, transmission:5, ao:6, direct:7, specular:8, scatter:9 };

const post = node => { const m = new NodeMaterial(); m.fragmentNode = node; m.blending = NoBlending; m.depthTest = m.depthWrite = false; return new QuadMesh(m); };
const rtOpt = { type:HalfFloatType, format:RGBAFormat, depthBuffer:false, minFilter:LinearFilter, magFilter:LinearFilter, generateMipmaps:false };

/** HDRI → 6 档粗糙度图集 */
export function buildEnv(renderer, hdr){
  hdr.wrapS = RepeatWrapping; hdr.generateMipmaps = true; hdr.minFilter = LinearMipmapLinearFilter; hdr.magFilter = LinearFilter; hdr.needsUpdate = true;
  const rt = new RenderTarget(2048, 6144, rtOpt); rt.texture.wrapS = RepeatWrapping; rt.texture.name = 'envAtlas';
  const t = texture(hdr), quad = post(prefilterFn(vec2(uv().x, uv().y), t, sampler(t)));
  renderer.setMRT(null); renderer.setRenderTarget(rt);
  try{ quad.render(renderer); }
  finally{ renderer.setRenderTarget(null); quad.material.dispose(); hdr.dispose(); }
  return rt.texture;
}

function makeBuffer(){
  const g = new RenderTarget(1, 1, { count:4, minFilter:NearestFilter, magFilter:NearestFilter, generateMipmaps:false, type:UnsignedByteType, format:RGBAFormat });
  ['gAlb','gNor','gMat','gVel'].forEach((n,i)=>{ g.textures[i].name = n; });
  g.textures[1].type = HalfFloatType; g.textures[3].type = HalfFloatType; g.textures[3].format = RGFormat;
  g.depthTexture = new DepthTexture(1, 1, FloatType);
  return g;
}

export function createPipeline(renderer, { scene, interior, images, exterior, camera, lamps, gi, water, env, yaw, floor, mode }){
  const g = makeBuffer();
  const realtime = mode?.live || mode?.switchable;
  const meadow = realtime && densePlanting(interior);
  // 鱼和饲料会切到独立图层，余下的动态几何需要与软珊瑚一起判深。
  const movingImages = realtime && !OPEN && !meadow && interior.children.some(o=>o.material?.userData.softCoral)
    ? images.root.children.filter(o=>o.material.userData.animated) : null;
  const scenery = realtime ? createScenery(renderer,makeBuffer,scene,camera,exterior,OPEN || meadow,movingImages) : null;
  const crop = bankCulling(exterior,camera);
  // 原画：镜头不动时静物每 16 帧一轮完全相同，存下来直接用，逐像素不变。自然水域和密植缸的流畅模式本来就按相存，共用一份
  const still = scenery?.phased ? scenery : createScenery(renderer,makeBuffer,scene,camera,exterior,true);
  const seenNow = trackBackground(true), watched = interior.children.filter(o=>!(/** @type {any} */ (o)).material?.userData.animated); exterior.traverse(o=>{ if(/** @type {any} */ (o).isMesh) watched.push(o); });
  /** 量具和编辑会临时藏掉物件，藏的东西变了就重画 */
  let shown = 0; const sameSet = ()=>{ let k = 7; for(const o of watched) k = (k*31+(o.visible ? 1 : 2))|0; const same = k===shown; shown = k; return same; };
  const coral = scenery?.coral;
  const lit = new RenderTarget(1, 1, { ...rtOpt, count:2 }); lit.textures[0].name = 'direct'; lit.textures[1].name = 'ind';
  const ss = new RenderTarget(1, 1, rtOpt), vol = new RenderTarget(1, 1, rtOpt), comp = new RenderTarget(1, 1, rtOpt);
  const face = new RenderTarget(1,1,{...rtOpt,count:scenery ? 2 : 1});
  if(scenery){
    face.textures[0].name = 'surface'; face.textures[1].name = 'offset';
    face.textures[1].format = RGFormat;
  }
  const hist = [new RenderTarget(1, 1, rtOpt), new RenderTarget(1, 1, rtOpt)];
  const bloomRT = new RenderTarget(1, 1, { ...rtOpt, generateMipmaps:true, minFilter:LinearMipmapLinearFilter });

  const tA = texture(g.textures[0]), tN = texture(g.textures[1]), tM = texture(g.textures[2]), tVel = texture(g.textures[3]), tD = texture(g.depthTexture);
  const fT = texture(floor), eT = texture(env), eS = sampler(eT), cT = texture(water.caustic), cS = sampler(cT), tW = texture(water.wave), wS = sampler(tW);
  const [l0,l1,l2] = lamps.lamps, T = lamps.lamps.map(l=>texture(l.rt.depthTexture)), lamp = { K:lamps.K, lampCol:lamps.light, face:lamps.face, screen:lamps.screen };
  const display = uniform(new Vector2(1,1)), view = uniform(0), px = screenCoordinate.xy, suv = px.div(F.res);

  const reset = uniform(1), pxPerUnit = uniform(1), fishSSS = uniform(1), vivid = uniform(0.26), hasFilm = uniform(0);
  const tC = texture(comp.texture), tF = texture(face.texture);
  const dof = createDof({ hist, tF, tComp:tC, tD, reset, post, pxPerUnit, hasFilm }), tS = texture(dof.rt.texture), baseExposure = uniform(1), toneOn = uniform(1);
  // 日光给白砂、草冠留高光余量。诊断原图不参与，亮度金字塔和玻璃共用同一曝光。
  const exposure = baseExposure.mul(mix(1, 0.8, F.day.mul(toneOn)));
  // ---- 光照 ----
  const light = new NodeMaterial(); light.blending = NoBlending; light.depthTest = light.depthWrite = false;
  const budget = uniform(0);
  const source = { budget, view, fishSSS, vivid, hasFilm, tFilm:tS, uv:suv, px, tA, tN, tM, tD, ivp:F.ivpj, cam:F.cam, frame:F.frame, P0:l0.pos, P1:l1.pos, P2:l2.pos, M0:l0.mat, M1:l1.mat, M2:l2.mat, T0:T[0], T1:T[1], T2:T[2],
    ...lamp, LS:lamps.emitter, cT, cS, eT, eS, fT, sh:gi.sh, room:F.room, yaw, kDirect:F.direct, kGI:F.gi, kCau:F.caustic, blue:F.blue, tW, wS, tP:texture(bloomRT.texture), pvp:F.pvp, res:F.res, seen:reset.oneMinus(), kP:exposure.reciprocal(), ...(GLOW && { orb:F.glow, orbAt:F.glowAt, vpj:F.vpj }) };
  const d0 = lightFn(source).toVar();
  const liveWater = uniform(1);
  light.fragmentNode = mrt({ direct:d0, ind:indFn(d0.w, liveWater) });
  const membrane = { vivid, tD, K:lamps.K, lampCol:lamps.light, P0:l0.pos, P1:l1.pos, P2:l2.pos,
    M0:l0.mat, T0:T[0], LS:lamps.emitter, sh:gi.sh, cT, cS, kCau:F.caustic, kDirect:F.direct, kGI:F.gi, ...(GLOW && { glow:F.glow }) };
  const forward = createForward(images,membrane);
  const qLight = new QuadMesh(light);

  // ---- 半分辨率 ----
  const hres = F.res.mul(0.5).floor(), huv = px.div(hres), dens = uniform(0.020);
  const qSS = post(ssgiFn({ uvh:huv, px, tD, tN, tL:texture(lit.textures[0]), tI:texture(lit.textures[1]), tM, ivp:F.ivpj, cam:F.cam, fwd:F.fwd, res:F.res, frame:F.frame, pxPerUnit }));
  const qVol = post(volFn({ uvh:huv, px, tD, tM, ivp:F.ivpj, cam:F.cam, res:F.res, frame:F.frame, P0:l0.pos, P1:l1.pos, M0:l0.mat, M1:l1.mat, T0:T[0], T1:T[1], K:lamps.K, lampCol:lamps.light, cT, cS, sh:gi.sh, dens, kDirect:F.direct, kCau:F.caustic, ...(GLOW && { glow:F.glow }) }));

  // ---- 合成 / 界面 / TAA ----
  const odd = uniform(0), tL = texture(lit.textures[0]);
  // 合成读取上一帧 face.a，之后界面通道才写入本帧。移动机位、切镜和调试视图均从头采样。
  const stable = trackBackground(), retain = uniform(0), tI = texture(lit.textures[1]);
  // 珊瑚缸日出时亮度和灯色逐帧变，几何只依赖机位和底色矩阵。照明历史仍单独判断。
  const steadyView = scenery?.phased || coral ? trackBackground(true) : null;
  const stableFilm = uniform(0);
  const composite = tBackdrop=>compFn({ tBackdrop, stableFilm, tVel, hasFilm, tFilm:tS, tMoment:texture(dof.map.texture), tLast:tF, retain, frame:F.frame, uv:suv, px, tA, tN, tM, tD, tL, tI, tG:texture(ss.texture), tV:texture(vol.texture), lS:sampler(tL), ivp:F.ivpj, cam:F.cam, res:F.res, kSS:F.ssgi, sh:gi.sh, eT, eS, fT, room:F.room, yaw, view, ...lamp, tW, wS });
  // 两张静物历史交替读写，和颜色一次输出。合成图由原来的 comp 持有，流畅重建时不挂额外附件。
  const backdrop = [0,1].map(()=>new RenderTarget(1,1,rtOpt));
  const layers = backdrop.map(()=>new RenderTarget(1,1,{depthBuffer:false,count:0}));
  const tBack = backdrop.map(t=>texture(t.texture));
  const qComp = post(composite(tF)), qLayers = [0,1].map(i=>{
    const combined = composite(tBack[1-i]).toVar();
    return post(mrt({ combined, backdrop:backdropFn(combined.w) }));
  });
  let hadFilm = false;
  const glassReflection = uniform(1);
  // three 只给标了 gather 的深度图节点配采样器，单独建一个给着色器里的 textureGather 用
  const tDepth = texture(g.depthTexture); tDepth.gatherNode = /** @type {any} */ (false);
  // 材质图按最近邻读，three 同样不给它配采样器。倒影的范围图要 gather，也单建一个节点
  const tKind = texture(g.textures[2]); tKind.gatherNode = /** @type {any} */ (false);
  const ranges = OPEN ? createRanges({ tM:tKind, tD:tDepth, S:sampler(tKind), dS:sampler(tDepth), res:F.res }) : null, useRanges = uniform(0);
  const surface = faceFn({ deferred:budget, glassReflection, uv:suv, px, tC, cS:sampler(tC), tM, tD, tW, tN, ivp:F.ivpj, cam:F.cam, res:F.res, sh:gi.sh, eT, eS, fT, room:F.room, yaw, ...lamp, view, vpj:F.vpj, frame:F.frame, ...(ranges && { ranges:ranges.buf, useRanges }), ...(FOAM && { M0:l0.mat, T0:T[0] }) }).toVar();
  const qFace = post(scenery ? mrt({ surface, offset:offsetFn(surface.w) }) : surface);
  void wS;
  const tH = hist.map(h=>texture(h.texture));
  // three 只给标了 gather 的深度图节点配采样器，单独建一个给着色器里的 textureGather 用
  /** 草皮的叶尖最多摆 0.0014 个单位。远看时不到一两个像素，看不出来却要每帧重画四百万面：按它在屏幕上的幅度收掉，凑近了照旧 */
  const lawn = interior.children.filter(o=>o.userData.carpet).map(o=>{ const m = /** @type {any} */ (o); m.computeBoundingBox(); return m.boundingBox.clone().applyMatrix4(m.matrix); });
  const lawnSway = k=>MathUtils.smoothstep(0.0014*k/Math.max(0.05,Math.min(...lawn.map(b=>b.distanceToPoint(camera.position)))),1.3,2.6);
  const raw = post(tF.sample(uv()));
  const qTAA = [0,1].map(i=>post(taaFn({ tBackdrop:tBack[i], hasFilm, tFilm:tS, tMoment:texture(dof.map.texture), tI, tL, uv:suv, px, tC:tF, tH:tH[1-i], hS:sampler(tH[1-i]), tVel, tM, tD:tDepth, dS:sampler(tDepth), res:F.res, reset, par:F.par, jitter:F.jitter })));

  // ---- 输出：曝光 → 泛光 → AgX → sRGB ----
  const bloomK = uniform(0.04), sat = uniform(1.14), con = uniform(1.14), toe = uniform(0.44);
  // 半分辨率取样点正落在 2×2 像素中心，双线性一次就是精确平均
  const bright = post(Fn(()=>{ const c = tS.sample(uv()).rgb.mul(exposure).toVar(); return vec4(c.clamp(0,24),1); })());
  const tB = texture(bloomRT.texture);
  /** 逗鱼光点的光晕：画面位置 xy（0–1）、半径（占画面高的比例）、强度。强度 0 时不算 */
  const spark = uniform(new Vector4());
  /** 调色：反差、饱和、AgX、sRGB。成片和界面的玻璃共用，玻璃里外颜色才接得上 */
  const grade = (c,at=px,mat=tM) => {
    // 高饱和鱼皮近灯时先按同一比例压缩三个通道，保留色相。白色反射不参与。
    if(forward && mat){
      // 未到压缩起点时乘数恒为 1，跳过材质读取。
      const peak = c.r.max(c.g).max(c.b), graded = c.toVar();
      If(peak.greaterThan(1.2),()=>{
        const material = mat.load(at).toVar(), id = material.w.mul(255);
        const skin = id.sub(id.mul(64/255).round().mul(255/64)).lessThan(-0.507).and(material.x.greaterThan(0));
        const pigment = smoothstep(0.45,0.85,peak.sub(c.r.min(c.g).min(c.b)).div(peak));
        const over = peak.sub(1.2);
        graded.mulAssign(mix(float(1),over.div(over.mul(0.52).add(1)).add(1.2).div(peak),pigment.mul(float(skin))));
      });
      c = graded;
    }
    // under：鱼皮和鳍膜提纯后的负分量，其余像素恒为 0。单独带过饱和一步，直接交给 AgX
    const under = c.min(0).toVar(), mixd = c.max(1e-5).toVar(), l = dot(mixd, vec3(0.2126,0.7152,0.0722)).toVar();
    // 室内光降低后，日光在中灰以下逐渐收缓反差，保住底泥和木柜的纹理。toe 越小暗部越沉。
    const contrast = con.sub(1).sub(F.day.mul(toe).mul(float(0.035).div(l.add(0.035))));
    return sRGBTransferOETF(agxToneMapping(mix(vec3(l), mixd, sat).max(0).add(under).mul(pow(l.div(0.18), contrast)), float(1)).clamp(0,1));
  };
  const glass = createGlass({ tC:tS, tB, res:display, exposure, grade:c=>grade(c,px.mul(F.res).div(display)), bloomK });
  const tCoc = texture(dof.map.texture);
  const id = tM.load(px).w.mul(64).round(), mirror = id.mod(8);
  const screen = tN.load(px).z.greaterThan(0.999).and(id.greaterThan(0)).and(mirror.equal(0));
  const rim = coral && coralBorder(coral,screen,tN,px,F.res);
  const color = (detail,liveBase=false,border=null)=>Fn(()=>{
    const ray = tF.load(px), stable = tS.load(px).rgb;
    // 波面已单独保存偏移。密植缸的单相采样较疏，波峰的亮度用去过闪烁的结果。
    const water = id.div(8).floor().equal(4).or(mirror.equal(1)).or(mirror.greaterThan(3));
    const radius = tCoc.load(px).x.abs(), soft = smoothstep(0,0.85,radius).max(float(ray.w.greaterThanEqual(3)));
    const source = detail ? mix(ray.rgb,stable,meadow ? soft.max(float(water)) : soft) : stable;
    // 轮廓外只取本帧的背板光线。底图和细节图都要隔开前景，后面仍由分相重建平滑水色。
    const c = (border ? border.select(ray.rgb,source) : source).mul(exposure).toVar(), b = vec3(0).toVar(), p = px.div(F.res);
    [[1,0.34],[2,0.27],[3,0.2],[4,0.12],[5,0.07]].forEach(([l,w])=>{                 // 亮度图从半分辨率起步
      const o = vec2(2**(l+1)).div(F.res).mul(0.75);
      const taps = l<3 ? [[0,0]] : [[-1,-1],[1,-1],[-1,1],[1,1]];                  // 细的两层双线性已经够平滑，粗层才需要多抽几次去方块
      for(const [x,y] of taps) b.addAssign(tB.sample(p.add(o.mul(vec2(x,y)))).level(l).rgb.mul(w/taps.length));
    });
    // 场景线性空间里的轻微胶片响应：以 18% 灰为支点的反差与饱和，之后只剩 AgX，显示空间不再二次调色
    const veil = tB.sample(vec2(0.5)).level(12).rgb.mul(mix(0.010, 0.005, F.day));   // 日光下减少亮背景给暗部铺的底灰
    const halo = vec3(0).toVar();
    If(spark.w.greaterThan(0), ()=>{ const d = p.sub(spark.xy).mul(vec2(F.res.x.div(F.res.y),1)).length().div(spark.z); halo.assign(vec3(1,0.72,0.34).mul(spark.w).mul(mix(0.5, 1, F.day)).mul(exp(d.mul(-1.6)).mul(0.35).add(exp(d.mul(d).mul(-9))))); });
    const ldr = grade(mix(c, b, bloomK).add(veil).add(halo));
    const raw = mix(sRGBTransferOETF(c.clamp(0,1)), ldr, toneOn);
    const dith = fract(sin(dot(px, vec2(12.9898,78.233))).mul(43758.5453)).sub(0.5).div(255);
    if(liveBase){
      // 直射通道的 alpha 能还原平均照度。只分离水光的变化，保留表面自身的明暗和阴影。
      const dl = tL.load(px).toVar(), gain = vec3(0.25,0.5,0.25);
      const direct = dot(dl.rgb,gain).max(0), ambient = dot(tI.load(px).rgb,gain).max(0).add(0.002);
      const ratio = direct.add(ambient).div(direct.mul(dl.a).add(ambient));
      if(!OPEN){
        // 约一厘米宽的光斑横跨 10–24 个工作像素时逐渐分离。远景细砂、虚焦区和
        // 水面反射不能用中心点的光照代替邻域。鱼和单独绘制的软珊瑚也保留原色。
        const nf = dof.nf, invZ = nf.y.sub(tD.load(px).r.mul(nf.y.sub(nf.x))).div(nf.x.mul(nf.y));
        const close = smoothstep(270,635,pxPerUnit.mul(invZ)).mul(soft.oneMinus());
        const surface = id.greaterThan(0).and(mirror.equal(0)).and(water.not())
          .and(tM.load(px).w.mul(255).sub(id.mul(255/64)).abs().lessThanEqual(0.507))
          .and(tN.load(px).w.greaterThanEqual(0));
        const weight = (border ? surface.and(border.not()) : surface).select(close,0);
        // 用底图亮度近似 AgX 转到屏幕后对照度的对数斜率。中灰约 0.46，
        // 白砂约 0.19。亮部用暗面的斜率会把反向光纹留在不同相位的细节里。
        const response = float(0.88).sub(dot(raw,gain).mul(0.84)).clamp(0.04,0.55);
        return vec4(raw.add(dith),mix(1,pow(ratio.clamp(0.16,4),response).clamp(0.68,1.32),weight));
      }
      // 掠过岸石的反射也随波面移动。只取穿过界面前后的亮度变化，不把石头本身算成光纹。
      const surface = dot(ray.rgb,gain).max(0).add(0.003).div(dot(tC.load(px).rgb,gain).max(0).add(0.003));
      return vec4(raw.add(dith),pow(ratio.mul(surface).clamp(0.16,4),float(0.45)).mul(0.5));
    }
    if(!detail) return vec4(raw.add(dith),1);
    // 背板上的体积光随波面移动，没有对应的几何速度。
    if(OPEN) return vec4(raw.add(dith),float(water));
    // 细节图的 1/4 标记摇动前景，两种接近 1 的标签标记背板。用中间空段记录
    // 景深已合成的比例，清晰表面保持 0，鳍膜和珊瑚轮廓仍按各自的遮挡处理。
    const blurred = radius.greaterThan(0.45).and(ray.w.lessThan(3))
      .select(smoothstep(0.45,0.85,radius).mul(0.25).add(0.5),0);
    const tag = (meadow ? screen.and(water.not()) : screen).select(1,blurred);
    if(border){
      const label = tag.toVar();
      If(coral.steady.greaterThan(0),()=>{ label.assign(coral.covered.select(0.25,border.select(RIM_ALPHA,tag))); });
      return vec4(raw.add(dith),label);
    }
    return vec4(raw.add(dith),tag);
  })();
  const out = post(color(false));
  const front = realtime ? createForeground({renderer,scene,images,camera,post,makeBuffer,rtOpt,source,membrane,volume:texture(vol.texture),grade,exposure,bloomK,glassReflection,dof,odd,scenery,reset}) : null;
  const resolve = front ? createResolve({ post,display,tVel,reset,base:color(false,true,rim),fine:color(true,false,rim),
    front,offset:texture(face.textures[1]),meadow,coral:coral && {...coral,source} }) : null;
  const motes = createMotes(images,{dof,odd,display,resolve,light:membrane,volume:texture(vol.texture),front,budget,exposure,grade,
    water:{ivp:F.ivpj,cam:F.cam,sh:gi.sh,eT,eS,fT,room:F.room,yaw,tW,wS,glassReflection,lampFace:lamps.face,K:lamps.K,lampCol:lamps.light,screen:lamps.screen}});
  let upscale = false;

  let w = 0, h = 0, flip = 0; const _c = new Color(), size = new Vector2();
  const stats = { images:0, live:mode?.live ?? false, immersed:false, close:false };
  function resize(width,height){
    display.value.set(width,height);
    [w,h] = rasterSize(width,height,mode?.live && !view.value,meadow || stats.close);
    upscale = !!resolve && (w!==width || h!==height);
    budget.value = upscale ? 1 : 0;
    stats.working = [w,h]; stats.display = [width,height];
    const a = Math.floor(w/2), b = Math.floor(h/2);
    for(const t of [g,lit,comp,face,...hist]) t.setSize(w,h);
    ranges?.resize(w,h);
    ss.setSize(a,b); vol.setSize(a,b); bloomRT.setSize(a,b); reset.value = 1;
    // setSize 当场销毁旧显存，新纹理要等第一次写入才分配；而本帧有的图在写之前就被读（bloomRT 给光照当上一帧、hist 给 TAA 当历史），
    // 读到的是“已销毁 / 尚未分配”的纹理 → 绑定组抛 mipLevelCount、提交报 Destroyed texture，F11 全屏时显卡驱动可能直接设备丢失。这里逐张清一次，让新纹理当场建好
    const prev = renderer.getRenderTarget();
    const focus = dof.resize(w,h);
    if(front) focus.push(...front.resize(...rasterSize(width,height,upscale),upscale,h,stats.immersed,stats.close));
    if(upscale) focus.push(...resolve.resize(w,h,width,height));
    // 先登记前向 MRT 再清景深纹理，避免首次绑定共享附件时重新分配已写过的纹理。
    forward?.resize(renderer,dof.rt,dof.map);
    for(const [i,rt] of layers.entries()){
      rt.textures.length = 0;
      const use = forward && !upscale;
      const back = backdrop[i];
      back.setSize(use ? w : 1,use ? h : 1);
      // 附件是借来的，流畅模式下会被销毁重建。画布自己也要跟着缩，否则切回原画时宽高没变，three 沿用旧附件的视图，整帧被显卡拒收，画面全黑。
      rt.setSize(use ? w : 1,use ? h : 1);
      if(use){
        comp.texture.name = 'combined'; back.texture.name = 'backdrop';
        rt.textures.push(comp.texture,back.texture);
        renderer.initRenderTarget(rt);
      }
      focus.push(back);
    }
    hadFilm = false;
    for(const t of [g,lit,ss,vol,comp,face,...hist,bloomRT,...focus]){ renderer.setRenderTarget(t); renderer.clear(); }
    renderer.setRenderTarget(prev);
  }
  /** 分项计时用：置入 pass 名即跳过那个 pass（只在测量脚本里用） */
  const skip = new Set();
  // 全屏通道每个像素都会写到，一律不清屏。先清再画时，部分显卡在某些窗口尺寸下会把最后一个 1024 块里的零星 8×4 小块仍当成清屏色，画面上就是逐帧闪的黑斑
  const full = (rt, q, name)=>{ if(skip.has(name)) return; renderer.autoClear = false; try { renderer.setRenderTarget(rt); q.render(renderer); } finally { renderer.autoClear = true; } };
  return {
    mode, display, skip, fishSSS, vivid, glassReflection, glass, dof:dof.amount, aim:dof.aim, view, exposure:baseExposure, bloomK, spark, toneOn, sat, con, toe, dens, reset, stats, targets:{ g, lit, ss, vol, comp, face, hist, dof:dof.rt, film:dof.map,
      get resolved(){ return hist[1-flip]; }, get previous(){ return hist[flip]; } },
    cut(){ reset.value = 1; },
    /** 把最近一帧的成片再输出一次到指定目标（验收回读用，与画布逐像素相同） */
    present(rt){ full(rt, upscale ? resolve.show[1-flip] : out, 'output'); renderer.setRenderTarget(null); },
    /** 拍片用：景深那张图被换成多次曝光的平均以后，重做泛光与调色 */
    develop(rt){ full(bloomRT, bright, 'bloom'); full(rt, out, 'output'); renderer.setRenderTarget(null); },
    render(time, { target=null, jitter=true, photo=false }={}){
      const bg = scene.background, override = scene.overrideMaterial, alpha = renderer.getClearAlpha();
      renderer.getClearColor(_c);
      try{
        renderer.getDrawingBufferSize(size);
        const live = !!mode?.live && !view.value;
        const sphere = photo || !!view.value;
        motes?.useSphere(sphere);
        const cam = camera.position.toArray(), imgs = activeImages(cam);
        const immersed = live && !OPEN && imgs[0]?.[0]===PANE.INSIDE;
        // 到了近景，水草和砂粒铺满画面。进入和退出留一点距离，避免缩放时反复重分配。
        const close = live && !OPEN && camera.position.length()<REACH+(stats.close ? 1.6 : 1.3);
        if(!size.equals(display.value) || stats.live!==live || stats.immersed!==immersed || stats.close!==close || !w){
          stats.live = live; stats.immersed = immersed; stats.close = close; resize(size.x,size.y);
        }
        advanceFrame(camera, w, h, time, { jitter, grid:upscale });
        // 颜色贴图的采样足迹跟最终显示像素走；对动态几何稍微留一点预滤，抑制随运动闪烁的高光。
        bias.value = -0.15 - (upscale ? Math.log2(size.x/w)*(F.par.value>0.015 ? 0.32 : 0.92) : 0);
        const clear = reset.value || !jitter || view.value;
        retain.value = stable(lamps.color.value, clear, lamps.K.value) ? 1 : 0;
        pxPerUnit.value = h/(2*Math.tan(camera.fov*Math.PI/360));
        if(lawn.length) F.calm.value = skip.has('calm') ? 1 : lawnSway(pxPerUnit.value*size.y/h);
        renderer.autoClear = true;
        interior.visible = exterior.visible = true;
        images.finest = photo; if(mode) mode.finest = photo;                                 // 拍照：鱼和鱼影都用原件
        if(!skip.has('shadow')) lamps.render(scene,mode?.live);
        liveWater.value = skip.has('water') ? 0 : 1;
        if(liveWater.value) water.update(time,mode?.live);
        if(!skip.has('gi')) gi.update(mode?.live,photo);
        // G-buffer：缸外物件与全部折射像在同一个 pass 里画完
        stats.images = imgs.length;
        F.multi.value = new Set(imgs.map(v=>v[0]).filter(Boolean)).size>1 || Math.abs(cam[0])>1.8 || cam[1]>1.6 ? 1 : 0;
        const footprint = meadow ? size.y/h : 1;
        const update = (moving,step,original=!live)=>{
          const detailed = stats.cached && (!moving || !!coral?.steady.value);
          stats.draws = images.update(skip.has('gbuffer') ? [] : imgs, cam, F.vp.value, pxPerUnit.value*step, moving,original,detailed);
        };
        crop(F.vp.value);
        const reuse = steadyView ? steadyView(lamps.color.value,clear) : retain.value;
        const steady = seenNow(lamps.color.value,clear), same = sameSet(), fixed = steady && same && !photo && w*h<=9e6;          // 两项都要逐帧跟，先各自算完
        const store = live ? scenery : still, spare = live ? still : scenery, usable = !skip.has('gbuffer') && !skip.has('cache');
        if(spare!==store) spare?.release();
        if(!live && w*h>9e6) store?.release();
        stats.cached = store?.begin((live ? reuse : fixed) && usable, g, !live) ?? false;
        renderer.setRenderTarget(g); renderer.setMRT(gMRT); renderer.setClearColor(0x000000,0);
        interior.visible = false;
        if(stats.cached) store.draw(g,update,store.phased ? footprint : (upscale ? 4 : 3),upscale);
        else { update(false,1); renderer.render(scene,camera); }
        interior.visible = true;
        renderer.setMRT(null);
        useRanges.value = ranges && !live && !view.value && !skip.has('ranges') && ranges.fits(w,h) ? 1 : 0;
        if(useRanges.value) renderer.compute(ranges.jobs);
        hasFilm.value = !upscale && forward && !view.value && !skip.has('forward') && forward.render(renderer,camera) ? 1 : 0;
        full(lit, qLight, 'light'); full(ss, qSS, 'ssgi'); full(vol, qVol, 'volume');
        const layered = hasFilm.value > 0;
        stableFilm.value = hadFilm && retain.value ? 1 : 0;
        full(layered ? layers[flip] : comp, layered ? qLayers[flip] : qComp, 'composite');
        hadFilm = layered && !skip.has('composite');
        odd.value = 1-flip; full(face, qFace, 'interface');
        if(skip.has('taa')) full(hist[flip], raw, 'raw'); else full(hist[flip], qTAA[flip], 'taa');
        motes?.prepare(flip,upscale,!sphere && !skip.has('forward') && !(upscale && skip.has('foreground')));
        dof.render(full, flip, camera, view.value===0);
        full(bloomRT, bright, 'bloom');
        if(upscale){ resolve.render(full,flip); if(!skip.has('foreground')) front.render(full,flip,stats.cached && !scenery.phased,skip); }
        full(target, upscale ? resolve.show[flip] : out, 'output');
        if(!target) full(null, glass, 'glass');                                       // 界面的玻璃只画到画布上，验收回读的成片里没有
        flip = 1-flip; reset.value = view.value>0 ? 1 : 0;
      }catch(err){
        // 阴影、几何和全屏通道都可能中断。下一帧重建历史，不能沿用半张图或阴影材质。
        scene.background = bg; scene.overrideMaterial = override; interior.visible = true;
        renderer.autoClear = true; renderer.setMRT(null); renderer.setClearColor(_c,alpha);
        lamps.reset(); reset.value = 1;
        throw err;
      }finally{ renderer.setRenderTarget(null); }
    },
  };
}
