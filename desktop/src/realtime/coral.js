/* 稳定机位的软珊瑚。先在显示像素确定可见性，再在同一片表面内插值光照。 */
import { Fn, If, bool, vec2, wgsl, texture } from 'three/tsl';

// 细节图为 RGBA8。给靠近软珊瑚的背板留一个能和 1 区分的编码。
export const RIM_ALPHA = 254/255;

// 背板沿着触手轮廓露出时，低分辨率的景深和时间滤波已经混入了前景色。
// 在光照网格上检查两格内的软珊瑚（粗糙度为负），两张重建输入共用一次判定。
export function coralBorder(coral,screen,tN,px,res){
  return Fn(()=>{
    const rim = bool(false).toVar();
    If(coral.steady.greaterThan(0).and(screen).and(coral.covered.not()),()=>{
      const near = (x,y)=>tN.load(px.add(vec2(x,y)).clamp(0,res.sub(1))).w.lessThan(0);
      rim.assign(near(-2,0).or(near(2,0)).or(near(0,2)).or(near(0,-2))
        .or(near(-2,-2)).or(near(2,2)).or(near(2,-2)).or(near(-2,2)));
    });
    return rim;
  })().toVar('coralBorder');
}

export function coralInputs({back,box,steady,dynamic,source}){
  const [a,n,,v] = dynamic.textures;
  return {steady,back,box,depth:texture(dynamic.depthTexture),
    motion:texture(v),colors:texture(a),normals:texture(n),coarse:source.tD,albedo:source.tA,orient:source.tN};
}

export const coralParams = /* wgsl */`steady: f32, box: vec4f, depth: texture_depth_2d, back: texture_depth_2d,
    motion: texture_2d<f32>, colors: texture_2d<f32>, normals: texture_2d<f32>,
    coarse: texture_depth_2d, albedo: texture_2d<f32>, orient: texture_2d<f32>,`;

// 触手的位移常常不足一个显示像素。每帧双线性插值会逐渐磨掉纹理，沿两轴用三次插值还原。
export const driftHistory = wgsl(/* wgsl */`fn driftHistory( t: texture_2d<f32>, S: sampler, uv: vec2f ) -> vec4f {
  let size = vec2f( textureDimensions( t ) );
  let p = uv * size - 0.5;
  let f = fract( p ); let q = floor( p ) + 0.5;
  let a = -0.5 * f * ( 1.0 - f ) * ( 1.0 - f );
  let b = -0.5 * f * f * ( 1.0 - f );
  let c = 1.0 - a - b;
  let center = ( q + ( f + a - 2.0 * b ) / c ) / size;
  let l = ( q - 1.0 ) / size; let r = ( q + 2.0 ) / size;
  let mid = textureSampleLevel( t, S, center, 0.0 );
  let col = mid * c.x * c.y
          + textureSampleLevel( t, S, vec2f( l.x, center.y ), 0.0 ) * a.x * c.y
          + textureSampleLevel( t, S, vec2f( r.x, center.y ), 0.0 ) * b.x * c.y
          + textureSampleLevel( t, S, vec2f( center.x, l.y ), 0.0 ) * c.x * a.y
          + textureSampleLevel( t, S, vec2f( center.x, r.y ), 0.0 ) * c.x * b.y;
  let val = col / ( c.x + c.y - c.x * c.y );
  // 只补回插值损失的一小部分，对比度变化最多两个编码级。
  return vec4f( val.rgb + clamp( 0.185*(val.rgb-mid.rgb), vec3f(-0.008), vec3f(0.008) ), val.a );
}`);

// 嵌入 resolveScene，非珊瑚缸不增加纹理绑定。
// 历史 alpha 的字节值 0 表示软珊瑚，1、2 标记刚刚露出的背景。普通像素的最小质量为 0.1/6（编码值 4）。
export const coralResolve = /* wgsl */`
  var prior = vec4f(0.0);
  if( steady > 0.5 ){
    let pix = vec2i( uv * vec2f( textureDimensions( back ) ) );
    let cell = pix - vec2i( box.xy );
    var z = 1.0;
    if( all(cell >= vec2i(0)) && all(cell < vec2i(box.zw)) ){ z = textureLoad( depth, cell, 0 ); }
    if( z < 1.0 && z < textureLoad( back, pix, 0 ) ){
      let dir = textureLoad( normals, cell, 0 ).rgb;
      let alb = textureLoad( colors, cell, 0 );
      let pigment = alb.rgb;
      let vel = textureLoad( motion, cell, 0 ).xy;
      // 不跨触手借用颜色。深度容差随距离变化，法线和底色进一步区分相交处的表面。
      let center = vec2i( floor(p - 0.5) );
      var c = vec3f( 0.0 ); var total = 0.0; var avg = vec4f(0.0); var lit = 0.0;
      let tol = 0.002 * max( 1.0-z, 0.001 );
      for( var j = 0; j < 2; j++ ){ for( var i = 0; i < 2; i++ ){
        let at = clamp( center + vec2i( i, j ), vec2i(0), vec2i(res)-1 );
        let d = abs( textureLoad( coarse, at, 0 ) - z ) / tol;
        let n = textureLoad( orient, at, 0 ).rgb;
        let sample = textureLoad( albedo, at, 0 ); let a = sample.rgb;
        let delta = vec2f( at ) + 0.5 - p;
        let w = exp2( -5.65 * dot( delta, delta ) - 0.43*d - 3.8*(1.0-dot(dir,n)) - 16.0*dot(a-pigment,a-pigment) );
        let litSample = textureLoad( tFine, at, 0 );
        let weight = select( 0.0, w, litSample.a>0.0 && litSample.a<0.5 );
        c += litSample.rgb * weight; total += weight;
        avg += sample * weight; lit += max( n.y, -0.18*n.y ) * weight;
      } }
      // 用真实色素、遮蔽和朝向的差值还原细纹。缸灯在上方，向下的软组织只透过部分光。
      // 补偿受各通道实际亮度约束，关灯时不会把底色加成自发光。
      let norm = 1.0 / max( total, 0.00001 );
      let slope = clamp( max( dir.y, -0.18*dir.y ) - lit * norm, -0.5, 0.5 );
      let diff = alb - avg * norm;
      let detail = clamp( diff.rgb + vec3f(0.31*slope + 0.16*diff.a), vec3f(-0.16), vec3f(0.16) );
      let light = c * norm;
      let col = select( base, light + min( vec3f(1.0), light*6.0 ) * detail, total>0.00001 );
      // 单帧位移很小时也要完整回投。新覆盖的轮廓按位移渐入，出界后重新取样。
      let was = uv-vel;
      if( any(was<vec2f(0.0)) || any(was>=vec2f(1.0)) ){ return vec4f(col,0.0); }
      let prev = driftHistory( tPrev, S, was );
      let keep = (1.0 - smoothstep( 0.0, 0.16, prev.a )) * (1.0-reset);
      let travel = length(vel * vec2f(textureDimensions(tPrev)));
      // 缓慢摆动时多帧共享光照，近景快速扫过时加快更新，避免旧亮斑跟着触手移动。
      let brisk = smoothstep( 0.0, 1.2, travel );
      let blend = ( 0.024 + 0.072 * min(total,1.0) ) * ( 1.0 + 0.48 * brisk );
      let k = mix( mix(0.28,0.85,brisk), blend, keep );
      let limit = mix(0.56, mix( 0.50, 0.23, smoothstep(0.03,0.70,total) ),keep );
      return vec4f( mix( clamp( prev.rgb, col-limit, col+limit ), col, max(k,reset) ), 0.0 );
    }
    // 触手已经挪开，中心的稀疏样本可能还在前景，不能用它覆盖背景。
    prior = textureLoad( tPrev, vec2i( uv * vec2f(textureDimensions(tPrev)) ), 0 );
    // 轮廓旁的背板也要逐帧追光。沿用整块旧颜色，会在触手移开的位置多留一道亮线。
    let rim = abs( cur.a - ${RIM_ALPHA} ) < 0.5 / 255.0;
    if( rim || (cur.a>0.0 && cur.a<0.5) || prior.a < 0.01 ){
      let known = prior.a >= 0.01 && reset < 0.5;
      if( !rim && known ){ return prior; }
      let bg = textureLoad( back, pix, 0 );
      var c = vec3f(0.0); var total = 0.0;
      for( var j=-1; j<=1; j++ ){ for( var i=-1; i<=1; i++ ){
        let at = clamp( ip + vec2i(i,j), vec2i(0), vec2i(res)-1 );
        let d = abs( textureLoad( coarse, at, 0 ) - bg ) / max( 0.000005, (1.0-bg)*0.006 );
        let dr = vec2f(at)+0.5-p;
        let sample = textureLoad( tFine, at, 0 );
        let w = select( exp2( -d - 2.0*dot(dr,dr) ), 0.0, sample.a>0.0 && sample.a<0.5 );
        total += w; c += sample.rgb * w;
      } }
      let fresh = select(base, c / max(0.0001,total), total > 0.0001);
      if( known ){ return vec4f( mix(prior.rgb,fresh,0.40), prior.a ); }
      let age = min( 2.0, round( prior.a * 255.0 ) );
      return vec4f( mix(prior.rgb,fresh,max(reset,0.34+0.28*age)), select((age+1.0)/255.0,0.08,age >= 2.0) );
    }
  }`;
