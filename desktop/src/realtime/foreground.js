/* 游鱼、气泡和饵料每帧按缸体占据的区域独立画。沿用原蒙皮、折射代理、灯光、角膜与透明鳍。
 * 先和背景深度比较，再只着色实际有鱼的像素；镜面反射按真实入水点分光。 */
import { Matrix4, RenderTarget, Vector2, Vector4 } from 'three/webgpu';
import { Fn, If, float, int, mix, sampler, screenCoordinate, texture, uniform, uniformTexture, vec2, vec3, vec4, wgslFn } from 'three/tsl';
import { coc } from '../dof.js';
import { F } from '../frame.js';
import { HW, HD, WY, OPEN } from '../dims.js';
import { bias, gMRT } from '../gbuffer.js';
import { createForward } from '../fish/forward.js';
import { frontWaterFn, lightFn } from '../passes.wgsl.js';

const SWIM = 5, objects = new Set(['fish','food','lure','bubble']);

/** 把玻璃内壁的包围盒投影到屏幕。近裁面切过水体时保守用全幅。 */
export function waterRect(m,out){
  let l = 1, r = 0, t = 1, b = 0;
  for(const x of [-HW,HW]) for(const y of [0,WY+0.05]) for(const z of [-HD,HD]){
    const d = m[3]*x+m[7]*y+m[11]*z+m[15];
    if(d<=0.05) return out.set(0,0,1,1);
    const u = 0.5+0.5*(m[0]*x+m[4]*y+m[8]*z+m[12])/d;
    const v = 0.5-0.5*(m[1]*x+m[5]*y+m[9]*z+m[13])/d;
    l = Math.min(l,u-0.01); r = Math.max(r,u+0.01);
    t = Math.min(t,v-0.01); b = Math.max(b,v+0.01);
  }
  if(r<=l || b<=t) return out.set(0,0,1,1);
  l = Math.max(0,l); t = Math.max(0,t);
  return out.set(l,t,Math.min(1,r)-l,Math.min(1,b)-t);
}

// 鱼在细草后面游过时，单点深度会随本帧抖动来回翻转。先在四个邻点做深度比较，
// 再插值可见比例。静止缸内的石木仍按精确深度遮挡。x 是可见的最远背景，yz 是躯干、鳍的覆盖。
const visibility = wgslFn(/* wgsl */`fn fishVisibility( uv: vec2f, z: vec2f, coarse: f32, back: f32,
    tBack: texture_depth_2d, tStatic: texture_depth_2d, shift: vec2f, radius: i32 ) -> vec3f {
  let size = vec2i( textureDimensions( tBack ) ); let p = uv * vec2f( size ) - 0.5;
  let cell = vec2i( floor( p ) ); let f = fract( p );
  var sum = vec2f( 0.0 ); var far = back;
  // 鱼和鳍按像素四邻点插值。微粒比背景的一次采样更小，跨三格汇总动态遮挡。
  for( var j = 1-radius; j <= radius; j++ ){ for( var i = 1-radius; i <= radius; i++ ){
    let q = clamp( cell + vec2i( i, j ), vec2i( 0 ), size-1 );
    let d = textureLoad( tBack, q, 0 );
    let r = f32( radius ); let w = ( r - abs( vec2f( f32(i),f32(j) ) - f ) ) / ( r*r );
    var a = d;
    if( coarse < 0.5 ){
      // 对准缓存当帧抽取的相位。深度相等的是静物，以鱼这一像素的高分深度为准。
      let pos = ( vec2f( q ) + 0.5 - shift * vec2f( size ) ) * 4.0;
      if( d >= textureLoad( tStatic, vec2i( pos ), 0 ) ){ a = back; }
    }
    sum += select( vec2f( 0.0 ), vec2f( w.x*w.y ), z < vec2f( a ) );
    far = max( far, a );
  } }
  return vec3f( select( back, far, coarse > 0.5 ), sum );
}`);

// 运动层已经预乘透明度。在独立的深度上算散焦，轮廓外的像素也可以接住散出的颜色。
const soften = wgslFn(/* wgsl */`fn focusFish( uv: vec2f, res: vec2f, rect: vec4f, gridH: f32, immersed: f32, px: vec2f,
    tC: texture_2d<f32>, S: sampler, tD: texture_depth_2d, tFilm: texture_2d<f32>, tMoment: texture_2d<f32>,
    tO0: texture_2d<f32>, tO1: texture_2d<f32>, odd: f32, k: f32, nf: vec2f, hasFilm: f32, reset: f32,
    tH: texture_2d<f32>, tVel: texture_2d<f32> ) -> vec4f {
  let ip = vec2i( px ); let src = textureLoad( tC, ip, 0 );
  let a = textureSampleLevel( tC, S, uv + vec2f( 0.5, 0.5 ) / res, 0.0 );
  let b = textureSampleLevel( tC, S, uv + vec2f( 0.5, -0.5 ) / res, 0.0 );
  let c = textureSampleLevel( tC, S, uv + vec2f( -0.5, 0.5 ) / res, 0.0 );
  let d = textureSampleLevel( tC, S, uv + vec2f( -0.5, -0.5 ) / res, 0.0 );
  let near = ( a + b + c + d ) * 0.25;
  if( near.a < 0.0001 ){
    // 细栏杆和浮叶偶尔会挡住本帧的全部采样点。仅在鱼体覆盖内保留前一帧的部分透射。
    if( reset < 0.5 && textureLoad( tD, ip, 0 ) < 1.0 ){
      let prev = uv - textureLoad( tVel, ip, 0 ).xy;
      if( all( prev >= vec2f( 0.0 ) ) && all( prev <= vec2f( 1.0 ) ) ){
        return textureSampleLevel( tH, S, prev, 0.0 ) * 0.67;
      }
    }
    return vec4f( 0.0 );
  }
  let z = textureLoad( tD, ip, 0 );
  let tau = textureLoad( tFilm, ip, 0 ).a * hasFilm;
  let filmZ = 1.0 - textureLoad( tMoment, ip, 0 ).x / max( tau, 1e-4 );
  let focus = select( textureLoad( tO1, vec2i( 0 ), 0 ).r, textureLoad( tO0, vec2i( 0 ), 0 ).r, odd > 0.5 );
  let span = res.y / rect.w;
  // 近距离鱼体没有写进背景的对焦深度，水下适当收光圈，避免把近景按远处的水草虚化。
  let r = abs( cocOf( min( z, filmZ ), focus, nf, k * span / gridH, span / 2160.0 ) ) * mix( 1.0, 0.50, immersed );
  var value = near;
  if( r > 0.75 && src.a > 0.001 ){
    var total = near;
    for( var i = 0; i < 10; i++ ){
      let angle = f32( i ) * 2.3999632; let off = sqrt( 0.05 + 0.1 * f32( i ) ) * r;
      total += textureSampleLevel( tC, S, uv + vec2f( cos( angle ), sin( angle ) ) * off / res, 0.0 );
    }
    value = mix( near, total / 11.0, smoothstep( 0.75, 1.5, r ) );
  }
  // 成片存在 sRGB 空间。像素只覆盖到部分亮边时，按近似线性光的覆盖率保留气泡的小高光。
  let peak = max( value.r, max( value.g, value.b ) ) / max( value.a, 0.001 );
  let bright = smoothstep( 0.60, 0.91, peak );
  value *= mix( 1.0, inverseSqrt( max( value.a, 0.25 ) ), bright );
  let v = select( textureLoad( tVel, ip, 0 ).xy, textureLoad( tMoment, ip, 0 ).zw / max( tau, 1e-4 ), tau > 0.3 );
  let q = uv - v; let was = textureSampleLevel( tH, S, q, 0.0 );
  if( reset > 0.5 || any( q<vec2f( 0.0 ) ) || any( q>vec2f( 1.0 ) ) ){ return value; }
  ${OPEN ? `// 俯视水面还有一道折射滤波，补回鱼身内部连续两帧都能看见的细节。
  if( r < 0.75 && min( min( near.a, src.a ), was.a ) > 0.985 ){
    let trust = 1.0 - smoothstep( 0.035, 0.16, length( was.rgb - src.rgb ) );
    value = mix( value, src, 0.58 * trust );
  }` : ''}
  if( z < 1.0 && min( was.a, value.a ) < 0.99 ){ return mix( value, was, 0.73 ); }
  if( immersed > 0.5 && min( min( near.a, src.a ), was.a ) > 0.985 ){
    value = mix( value, src, 0.74 * ( 1.0 - smoothstep( 0.5, 2.3, r ) ) );
  }
  let share = 1.0 - smoothstep( 0.14, 0.78, abs( was.a - value.a ) );
  return mix( value, was, share * 0.52 );
}`,[coc]);

export function createForeground({ renderer, scene, images, camera, post, makeBuffer, rtOpt, source, membrane, volume, grade, exposure, bloomK, glassReflection, dof, odd, scenery, reset }){
  const g = makeBuffer(), tD = texture(g.depthTexture), tM = texture(g.textures[2]);
  const film = new RenderTarget(1,1,rtOpt), map = new RenderTarget(1,1,rtOpt), front = new RenderTarget(1,1,{depthBuffer:false});
  const forward = createForward(images,{...membrane,tD}), hasFilm = uniform(0), rect = uniform(new Vector4(0,0,1,1));
  // 预热时两张深度图同源，停稳后才换入四倍静物缓存。按纹理 UUID 合并会丢掉这次换绑。
  const backDepth = uniformTexture(source.tD.value), coarse = uniform(1), backShift = uniform(new Vector2()), tFilm = texture(film.texture), moment = texture(map.texture);
  const px = screenCoordinate.xy, uv = px.div(F.res), through = rect.xy.add(uv.mul(rect.zw));
  const close = uniform(0);
  const detailed = renderer.backend?.device?.limits?.maxSampledTexturesPerShaderStage>=17;
  function background(point,z,radius=1){
    // 微粒只需主灯，始终可以分开取样。16 纹理的鱼层则沿用移动时的四邻点插值。
    const separate = radius>1 || detailed, depth = separate ? backDepth : source.tD;
    const ray = point.add(backShift), at = separate ? point.add(backShift.mul(coarse)) : ray;
    return visibility({uv:ray,z,coarse:separate ? coarse : float(1),back:depth.load(at.mul(depth.size())),tBack:source.tD,tStatic:depth,shift:backShift,radius:int(radius)});
  }
  const args = {...source, budget:close, tFilm,hasFilm,tA:texture(g.textures[0]),tN:texture(g.textures[1]),tD,tM,uv,px};
  const layer = post(Fn(()=>{
    const z = tD.load(px).toVar(), radiance = tFilm.load(px).toVar();
    const tau = radiance.a.mul(hasFilm).toVar();
    // 无鱼区域在同一遍直接写透明，省去单独清整张鱼层。只有可见鱼体与鳍膜需要着色。
    const color = vec4(0).toVar();
    If(z.lessThan(1).or(tau.greaterThanEqual(0.0001)),()=>{
      const depth = moment.load(px).x.div(tau.max(0.0001)).oneMinus().toVar();
      const ray = through.add(backShift).toVar();
      const hit = background(through,vec2(z,depth)).toVar();
      const back = hit.x, body = z.lessThan(back);
      const cover = float(1).sub(tau.negate().exp()).mul(hit.z).toVar();
      If(hit.y.max(cover).greaterThanEqual(0.0001),()=>{
        const tint = radiance.rgb.div(tau.max(0.0001)), direct = vec3(0).toVar();
        If(body,()=>{ direct.assign(lightFn(args).rgb); });
        const water = frontWaterFn({ direct, uv, z, id:tM.load(px).w, back, tint, cover, filmZ:depth, ivp:F.ivpj, cam:F.cam,
          sh:source.sh, eT:source.eT, eS:source.eS, fT:source.fT, room:source.room, yaw:source.yaw, tW:source.tW, wS:source.wS,
          glassReflection, scatter:volume.sample(ray).rgb, lampFace:source.face, K:source.K, lampCol:source.lampCol, screen:source.screen }).toVar();
        const c = mix(water.rgb.mul(exposure),source.tP.sample(through).level(2).rgb,bloomK);
        const alpha = water.w.mul(mix(1,hit.y,float(body))).toVar();
        color.assign(vec4(grade(c,px,tM).mul(alpha),alpha));
      });
    });
    return color;
  })());
  const shaded = texture(front.texture), result = [0,1].map(()=>new RenderTarget(1,1,{depthBuffer:false})), gridH = uniform(1);
  const slice = result.map(rt=>texture(rt.texture));
  const filter = result.map((_,i)=>post(soften({uv,res:F.res,rect,gridH,immersed:close,px,tC:shaded,S:sampler(shaded),tD,tFilm,tMoment:moment,
    tO0:texture(dof.focus[0].texture),tO1:texture(dof.focus[1].texture),odd,k:dof.k,nf:dof.nf,hasFilm,reset,
    tH:slice[1-i],tVel:texture(g.textures[3])})));
  const movers = images.root.children.filter(o=>objects.has(o.name)).map(o=>[o,o.layers.mask]);
  const vp = new Matrix4(), clip = new Matrix4(), shift = new Vector2(), prev = new Matrix4();
  const priorWindow = new Matrix4();
  const rects = images.slots.map(()=>[0,0,0,0]);
  return {
    rect, tD, background,
    // 透明鱼鳍不写深度。在鳍之后的微粒只能透过未被遮住的部分。
    transmittance(at,z){
      const tau = tFilm.sample(at).level(0).a.mul(hasFilm).toVar();
      const nearer = moment.sample(at).level(0).x.greaterThan(tau.mul(z.oneMinus()));
      return nearer.select(tau.negate().exp(),float(1));
    },
    compose(bg,p,i){
      const at = p.sub(rect.xy).div(rect.zw), sample = slice[i].sample(at).level(0).toVar();
      const visible = at.x.min(at.y).greaterThan(0).and(at.x.max(at.y).lessThan(1));
      return mix(bg,bg.mul(sample.w.oneMinus()).add(sample.rgb),float(visible));
    },
    resize(w,h,active,backgroundHeight,immersed,near){
      for(const [o,mask] of movers) o.layers.mask = active ? 1<<SWIM : mask;
      if(!active) return [];
      gridH.value = backgroundHeight; close.value = immersed ? 1 : 0;
      // 镜头进入缸内后水体铺满画面，鱼离镜头近、投影大，鳍膜和多重像的片元数会上升。
      const scale = immersed ? 1.25 : near ? 1.875 : 2.25;
      w = Math.round(w*scale); h = Math.round(h*scale);
      for(const t of [g,film,map,front,...result]) t.setSize(w,h);
      forward?.resize(renderer,film,map);
      return [g,film,map,front,...result];
    },
    render(full,i,cached,skip){
      const mask = camera.layers.mask, mip = bias.value, { x:w,y:h } = F.res.value;
      vp.copy(F.vp.value); clip.copy(F.vpj.value); shift.copy(F.jitter.value); prev.copy(F.pvp.value);
      const {x,y,z:u,w:v} = waterRect(vp.elements,rect.value);
      const window = new Matrix4().set(1/u,0,0,(1-2*x-u)/u, 0,1/v,0,(2*y+v-1)/v, 0,0,1,0, 0,0,0,1);
      const crops = images.slots.map((slot,i)=>{
        const a = slot.rect;
        if(a && a[2]>a[0]){
          const q = rects[i];
          q[0] = Math.max(-1,(a[0]+1-2*x)/u-1); q[2] = Math.min(1,(a[2]+1-2*x)/u-1);
          q[1] = Math.max(-1,(a[1]-1+2*y)/v+1); q[3] = Math.min(1,(a[3]-1+2*y)/v+1);
          slot.rect = q[2]>q[0] && q[3]>q[1] ? q : null;
        }
        return a;
      });
      try{
        bias.value = -0.15; backShift.value.set(shift.x/w,shift.y/h);
        backDepth.value = cached ? scenery.cache.depthTexture : source.tD.value;
        coarse.value = cached ? 0 : 1;
        F.vp.value.premultiply(window); F.vpj.value.copy(F.vp.value); F.ivpj.value.copy(F.vpj.value).invert();
        F.pvp.value.premultiply(priorWindow); priorWindow.copy(window); F.jitter.value.set(0,0); F.res.value.set(g.width,g.height);
        camera.layers.set(SWIM);
        renderer.setRenderTarget(g); renderer.setMRT(gMRT);
        if(!skip.has('fishMesh')) renderer.render(scene,camera);
        renderer.setMRT(null); camera.layers.mask = mask;
        if(!skip.has('fins')) hasFilm.value = forward?.render(renderer,camera) ? 1 : 0;
        if(!skip.has('fish')){
          if(!skip.has('fishLight')) full(front,layer,'fishLight');
          full(result[i],filter[i],'fishFocus');
        }
      } finally {
        camera.layers.mask = mask; bias.value = mip;
        F.vp.value.copy(vp); F.vpj.value.copy(clip); F.ivpj.value.copy(clip).invert();
        F.pvp.value.copy(prev); F.res.value.set(w,h); F.jitter.value.copy(shift);
        images.slots.forEach((slot,i)=>{ slot.rect = crops[i]; });
      }
    },
  };
}
