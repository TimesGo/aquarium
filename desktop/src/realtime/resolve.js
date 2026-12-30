/* 同一像素的不同位置轮流着色，按投影偏移还原到显示网格。相机、游鱼都有自己的速度。
 * 原来 TAA 的结果保留作遮挡、鳍膜和切镜时的参照，已经有足够采样的地方直接取真实的亚像素颜色。 */
import { HalfFloatType, LinearFilter, RedFormat, RenderTarget } from 'three/webgpu';
import { Fn, mrt, vec2, sampler, screenCoordinate, texture, vec4, wgslFn } from 'three/tsl';
import { F } from '../frame.js';
import { OPEN } from '../dims.js';
import { coralInputs, driftHistory, coralParams, coralResolve } from './coral.js';

export function rasterSize(w,h,live,meadow=false){
  const k = live ? Math.min(1,Math.sqrt((meadow ? 256000 : 337000)/(w*h))) : 1;
  return [Math.max(2,Math.round(w*k)),Math.max(2,Math.round(h*k))];
}

// 颜色已经经过曝光和调色，历史缓冲用 8 位即可。alpha 记有效采样面积和动静状态，两层不能串色。
const makeResolve = (dense,coral) => wgslFn(/* wgsl */`fn resolveScene( uv: vec2f, res: vec2f, jitter: vec2f, reset: f32, par: f32,${coral ? coralParams : ''}
    tVel: texture_2d<f32>, tBase: texture_2d<f32>, tFine: texture_2d<f32>, tPrev: texture_2d<f32>, S: sampler ) -> vec4f {
  let p = uv * res + jitter;
  let ip = clamp( vec2i( p ), vec2i( 0 ), vec2i( res ) - 1 );
  let delta = p - ( vec2f( ip ) + 0.5 );
  let cur = textureLoad( tFine, ip, 0 );
  let v = textureLoad( tVel, ip, 0 ).xy;
  let here = uv - v;
  let base = textureSampleLevel( tBase, S, uv, 0.0 ).rgb;
  ${coral ? coralResolve : ''}
  let speed = length( v * res );
  let orbit = smoothstep( 0.015, 0.35, par );
  let moving = max( orbit, smoothstep( 0.05, 0.32, speed ) );
  // 静止时复制精确的原像素，不让线性插值每次吞掉一点叶脉。运动时按几何速度回投。
  ${coral ? `if( steady < 0.5 ){ prior = textureSampleLevel( tPrev, S, uv - v * moving, 0.0 ); }
  let prev = prior;` : 'let prev = textureSampleLevel( tPrev, S, uv - v * moving, 0.0 );'}
  let valid = reset < 0.5 && ${coral ? 'prev.a >= 0.01 && ' : ''}all( here > vec2f( 0.0 ) ) && all( here < vec2f( 1.0 ) );
  let past = select( 0.0, prev.a * 6.0, valid );
  let old = select( base, prev.rgb, valid );
  let d2 = dot( delta, delta );
  let w = exp2( -d2 * mix( 42.0, 10.0, moving ) );
  let mass = max( 0.1, past * mix( ${dense ? '0.972, 0.88' : '0.95, 0.82'}, moving ) );
  // 快速环绕时，邻域约束用已通过 TAA 的颜色。只允许和它相符的细节进入历史，防止沿遮挡边闪烁。
  let band = vec3f( 0.12 );
  let clamped = clamp( old, base - band, base + band );
  // 细草与远处的高光小于一个采样格，孤立亮点不能盖过已经收敛的邻域。
  let span = mix( 1.0, 0.085, smoothstep( 0.45, 1.45, past ) * ( 1.0 - moving ) );
  ${OPEN ? 'let fine = cur.rgb / ( 2.0 * textureLoad( tBase, ip, 0 ).a );' : 'let fine = cur.rgb;'}
  let sampleColor = clamp( mix( fine, base, orbit * ${dense ? '0.88' : '0.76'} ), old - span, old + span );
  let color = mix( mix( old, clamped, moving ), sampleColor, w / ( mass + w ) );
  // 光柱照在连续的背板上时快速追光。边缘和来回穿过的细叶按原有的分相权重收敛。
  var output = mix( color, base, moving * ${dense ? '0.12' : '0.22'} );
  let area = min( mass + w, 5.95 ) / 6.0;
  if( ${OPEN ? 'false' : 'cur.a > 0.5 && ( cur.a < 0.8 || moving < 1.0 )'} ){
    // 1/2 到 3/4 表示已经虚焦。底图已在固定网格上做过景深，按相位更新会
    // 把不同时刻的亮度排成格子。转镜时限制回投颜色并加快跟随，仍逐帧更新。
    if( cur.a < 0.8 ){
      let soft = clamp( 4.0 * ( cur.a - 0.5 ), 0.0, 1.0 );
      let follow = mix( old, base, 0.17 );
      let track = mix( clamped, base, 0.35 );
      return vec4f( mix( output, mix( follow, track, moving ), soft ), area );
    }
    let at = uv + jitter / res;
    let a = vec2f( 0.82, 0.82 ) / res; let b = vec2f( a.x, -a.y );
    let rays = ( textureSampleLevel( tFine, S, at+a, 0.0 ) + textureSampleLevel( tFine, S, at-a, 0.0 )
               + textureSampleLevel( tFine, S, at+b, 0.0 ) + textureSampleLevel( tFine, S, at-b, 0.0 ) ) * 0.25;
    let flat = smoothstep( 0.80, 1.0, rays.a ) * ( 1.0 - moving );
    let light = mix( base, clamp( rays.rgb, base-0.025, base+0.025 ), 0.60 * flat );
    let edge = smoothstep( 0.05, 0.13, length( old - base ) );
    // 触手擦过背板时不从前景取追光颜色，否则水里会出现第二条轮廓。
    let follow = max( flat, ( 1.0 - edge ) * ( 1.0 - moving ) );
    output = mix( output, mix( old, light, 0.24 ), follow${coral ? ' * mix(1.0,smoothstep(0.91,0.998,rays.a),steady)' : ''} );
  }
  return vec4f( output, area );
}`,coral ? [driftHistory] : []);

// 波面偏移先去掉投影抖动，再沿几何速度重投影。用近几帧的偏移离差估计反射像的采样范围，
// 避免细枝在两个相位之间跳动。离开水面后偏移自然收回。
const makeWave = coral => wgslFn(/* wgsl */`fn filterWave( uv: vec2f, res: vec2f, jitter: vec2f, reset: f32, par: f32,
    tVel: texture_2d<f32>, offset: texture_2d<f32>, previous: texture_2d<f32>, light: texture_2d<f32>, mask: texture_2d<f32>, S: sampler ) -> vec4f {
  let at = uv + jitter / res;
  let off = textureSampleLevel( offset, S, at, 0.0 ).rg;
  let v = textureLoad( tVel, vec2i( at * res ), 0 ).xy;
  let was = textureSampleLevel( previous, S, uv - v, 0.0 );
  let k = max( reset, mix( 0.075, 0.22, smoothstep( 0.05, 1.2, par ) ) );
  let delta = mix( was.xy, off, k );
  ${OPEN ? `let p = at + delta; let s = vec2f( 0.56 ) / res; let t = vec2f( s.x, -s.y );
  let ca = ( textureSampleLevel( light, S, p+s, 0.0 ).a + textureSampleLevel( light, S, p-s, 0.0 ).a
           + textureSampleLevel( light, S, p+t, 0.0 ).a + textureSampleLevel( light, S, p-t, 0.0 ).a ) * 0.5;
  let spread = mix( was.z, length( ( delta - off ) * res ), k );
  // 滤波会削弱细光纹的对比，只补回偏离平均照度的部分，恒定光不变。
  // 浮叶和岸线接近水面，水底亮纹不能从周围四个采样点铺到叶片上。
  let submerged = smoothstep( 0.4, 1.0, textureSampleLevel( mask, S, at, 0.0 ).a );
  let ripple = clamp( 1.0 + ( ca - 1.0 ) * 1.28 * submerged, 0.4, 1.85 );
  return vec4f( delta, min( spread, 1.4 ), mix( was.w, ripple, max( k, 0.16 ) ) );` :
  `var spread = mix( was.zw, abs( delta - off ), k );${coral ? `
  // 只在同一格里同时看到软珊瑚和背板时，稍微拉开成片的四个采样点。
  // 全屏 4.5 倍重建时半径从 0.24 增到约半个显示像素，不把模糊写回颜色历史。
  let flags = textureGather( 3, mask, S, at );
  if( any( abs( flags - vec4f(0.25) ) < vec4f(0.01) ) && any( flags > vec4f(0.99) ) ){
    spread = max( spread, 0.16 / res );
  }` : ''}
  return vec4f( delta, min( spread, 1.4 / res ) );`}
}`);

// 各相位采到的材质细节属于同一表面，水光却一直在变。用工作分辨率单独跟踪光照，
// 最后让同一片表面在同一时刻受光。切镜丢弃历史，转镜时加快跟随。
const filterLight = wgslFn(/* wgsl */`fn filterLight( uv: vec2f, res: vec2f, jitter: vec2f, reset: f32, par: f32,
    tVel: texture_2d<f32>, previous: texture_2d<f32>, light: texture_2d<f32>, S: sampler ) -> f32 {
  let at = uv + jitter / res;
  let v = textureLoad( tVel, vec2i( at * res ), 0 ).xy;
  let was = textureSampleLevel( previous, S, uv - v, 0.0 ).r;
  let now = textureSampleLevel( light, S, at, 0.0 ).a * (255.0 / 128.0);
  return mix( was, now, max( reset, mix( 0.145, 0.22, smoothstep( 0.05, 1.2, par ) ) ) );
}`);

export function createResolve({ post, display, tVel, reset, base, fine, front, offset, meadow, coral }){
  const inputs = coral && coralInputs(coral);
  const resolveFn = makeResolve(meadow,coral), filterWave = makeWave(coral);
  const opt = { depthBuffer:false, minFilter:LinearFilter, magFilter:LinearFilter, generateMipmaps:false };
  const sample = new RenderTarget(1,1,{...opt,count:2}), history = [0,1].map(()=>new RenderTarget(1,1,opt));
  sample.textures[0].name = 'stable'; sample.textures[1].name = 'detail';
  // 除去本帧水光后再把细节写进历史。底图的空闲字节以 128 表示无变化，标签仍在细节图。
  const low = base.toVar(), high = fine.toVar();
  const split = post(mrt(OPEN ? { stable:base, detail:fine } : {
    stable:vec4(low.rgb,low.a.mul(128/255)), detail:vec4(high.rgb.div(low.a),high.a),
  }));
  const tBase = texture(sample.textures[0]), tFine = texture(sample.textures[1]);
  const waves = [0,1].map(()=>{
    const rt = new RenderTarget(1,1,{...opt,type:HalfFloatType,count:OPEN ? 1 : 2});
    if(!OPEN){
      rt.texture.name = 'wave';
      rt.textures[1].name = 'caustic'; rt.textures[1].format = RedFormat;
    }
    return rt;
  });
  const filter = waves.map((_,i)=>{
    const args = {uv:screenCoordinate.xy.div(F.res),res:F.res,jitter:F.jitter,reset,par:F.par,tVel,light:tBase,S:sampler(offset)};
    const prev = waves[1-i];
    const wave = filterWave({...args,offset,mask:tFine,previous:texture(prev.texture)});
    return post(OPEN ? wave : mrt({wave,caustic:filterLight({...args,previous:texture(prev.textures[1])})}));
  });
  const uv = screenCoordinate.xy.div(display);
  const resolve = history.map((_,i)=>post(resolveFn({ uv, res:F.res, jitter:F.jitter, reset, par:F.par, tVel, tBase, tFine,
    ...inputs, tPrev:texture(history[1-i].texture), S:sampler(tBase) })));
  const show = history.map((rt,i)=>post(Fn(()=>{
    const t = texture(rt.texture), wave = texture(waves[i].texture).sample(uv).toVar(), p = uv.add(wave.xy).toVar();
    // 归一化的小核压掉单个采样点的亮度噪声，不在每一轮历史里反复卷积。
    const blur = OPEN ? wave.z.mul(0.25).div(F.res) : wave.zw.mul(meadow ? 0.62 : 0.36);
    const dx = vec2(0.24,0.24).div(display).add(blur), dy = dx.mul(vec2(1,-1));
    const bg = t.sample(p.add(dx)).rgb.add(t.sample(p.sub(dx)).rgb)
      .add(t.sample(p.add(dy)).rgb).add(t.sample(p.sub(dy)).rgb).mul(0.25);
    const light = OPEN ? wave.w : texture(waves[i].textures[1]).sample(p).r;
    return vec4(front.compose(bg.mul(light),p,i),1);
  })()));
  return {
    resize(w,h,width,height){
      for(const t of [sample,...waves]) t.setSize(w,h);
      for(const t of history) t.setSize(width,height);
      return [sample,...waves,...history];
    },
    render(full,i){ full(sample,split,'grade'); full(waves[i],filter[i],'resolve'); full(history[i],resolve[i],'resolve'); },
    show,
  };
}
