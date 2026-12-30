/* ================================================================
 * 鱼的顶点着色：弯体、摆尾、划鳍、呼吸和眼动
 * 逐实例数据在只读存储缓冲里（布局见 world.js），half = 0 取当前帧、4 取上一帧 → 同一套函数算两次就是运动向量
 * 返回 mat3x3：[世界位置, 世界法线, (视线偏离体侧多少, 呼吸相位, 实例色偏)]
 * ================================================================ */
import { wgsl, wgslFn } from 'three/tsl';
import { FINE } from './body.js';

const common = wgsl(/* wgsl */`
fn qRot( q: vec4f, v: vec3f ) -> vec3f { return v + 2.0 * cross( q.xyz, cross( q.xyz, v ) + q.w * v ); }
fn axRot( a: vec3f, t: f32, v: vec3f ) -> vec3f { let c = cos( t ); let s = sin( t ); return v * c + cross( a, v ) * s + a * ( dot( a, v ) * ( 1.0 - c ) ); }`);

const swim = wgsl(/* wgsl */`
fn fWave( s: f32, cyc: f32, amp: f32, A: vec4f, e: vec4f ) -> f32 { return A.y * amp * ( e.x + e.y * s + e.z * s * s ) * sin( 6.2831853 * ( s / A.z - cyc ) ); }
fn fRamp( u: f32, a: f32, b: f32 ) -> f32 { let c = clamp( u, a, b ) - a; return c * c / ( 2.0 * ( b - a ) ) + max( u - b, 0.0 ); }
// 转弯的弯曲。H = 头部不弯到哪、哪里弯足、从哪到哪换成尾段的弯曲 aft；H.y = 0 时整条弯成一段圆弧。说明见 body.js 的 spineAt
fn fArc( u: f32, bend: f32, aft: f32, H: vec4f ) -> f32 {
  if( H.y <= 0.0 ){ return bend * ( u - 0.35 ); }
  let t = fRamp( u, H.z, H.w ); return bend * ( fRamp( u, H.x, H.y ) - 0.5 * ( H.y - H.x ) - t ) + aft * t;
}
fn fSlope( x: f32, cyc: f32, amp: f32, bend: f32, aft: f32, A: vec4f, e: vec4f, H: vec4f ) -> f32 {
  let s = ( A.x - x ) / A.y; let f = 6.2831853 * ( s / A.z - cyc ); return -amp * ( ( e.y + 2.0 * e.z * s ) * sin( f ) + ( e.x + e.y * s + e.z * s * s ) * 6.2831853 / A.z * cos( f ) ) - fArc( s, bend, aft, H ) * A.y;
}
// 体轴弯成的弧线：沿弧长积分斜率 → 中线不伸长，截面只转不剪。返回 (x, z, 该处斜率)。碰撞用的同一算法在 body.js 的 spineAt
fn fSpine( x: f32, cyc: f32, amp: f32, bend: f32, aft: f32, A: vec4f, e: vec4f, H: vec4f ) -> vec3f {
  // 展开同一组五点积分，避免每个顶点两套动态索引数组。
  let x0 = A.x - 0.35 * A.y; let h = x - x0; var c = vec2f( 0.0 );
  ${[[0.0469101,0.1184634],[0.2307653,0.2393143],[0.5,0.2844444],[0.7692347,0.2393143],[0.9530899,0.1184634]].map(([x,w])=>
    `{ let m = fSlope( x0 + h * ${x}, cyc, amp, bend, aft, A, e, H ); c += ${w} * inverseSqrt( 1.0 + m * m ) * vec2f( 1.0, m ); }`).join('\n  ')}
  return vec3f( x0 + h * c.x, fWave( 0.35, cyc, amp, A, e ) + h * c.y, fSlope( x, cyc, amp, bend, aft, A, e, H ) );
}
fn fHash( n: f32 ) -> f32 { return fract( sin( n * 12.9898 + 4.1414 ) * 43758.5453 ); }
// 眼动：停在一个随机方向，约 80 ms 跳到下一个；两只眼各有节奏
fn gaze( id: f32, t: f32 ) -> vec2f {
  let T = 0.8 + 1.6 * fHash( id ); let k = t / T + fHash( id + 1.0 ) * 7.0; let g = floor( k );
  let a = vec2f( fHash( g * 1.7 + id ), fHash( g * 2.3 + id + 11.0 ) ); let b = vec2f( fHash( g * 1.7 - 1.7 + id ), fHash( g * 2.3 - 2.3 + id + 11.0 ) );
  return mix( b, a, smoothstep( 0.0, 0.08 / T, fract( k ) ) ) - 0.5;
}`, [common]);

/** 眼睛的注视方向（向前、向上，弧度）：眼眶不动，只挪瞳孔 */
export const gazeV = wgslFn(/* wgsl */`fn gazeV( pv: vec3f, inst: ptr<storage, array<vec4<f32>>, read>, id: u32, len: f32, t: f32 ) -> vec2f {
  let bend = inst[ id * 8u + 2u ].z; let sd = sign( -pv.y );
  let g = gaze( f32( id ) * 7.13 + select( 3.7, 0.0, sd > 0.0 ), t );
  return vec2f( g.x * 0.56 + sd * clamp( bend * len, -1.0, 1.0 ) * 0.24, g.y * 0.26 );
}`, [swim]);

// 正式渲染与顶点回读共用动作档位。1 为普通鳍，2 为柔鳍，3 为琉金双尾。
export function finMode(id, meta){
  if(id==='gold') return 3;
  return id==='angelfish' || meta.softFins ? 2 : 1;
}

/** 着色器用的转弯分段，没有 hinge 的鱼给零 @param {any} swim */
export const hingeOf = swim => swim.hinge ?? [0,0,0,0];
/** A = (吻端, 体长, 波长, 幅度)，e = (包络 c0 c1 c2, 胸鳍静止角)，H = hinge，action = (finMode, 张口, 胸鳍游泳权重)。部位：1 背鳍 2 臀鳍 3 尾鳍 4 胸鳍 5 腹鳍 6 眼 7 鳃膜 */
export const photoV = wgslFn(/* wgsl */`fn photoV( pos: vec3f, nor: vec3f, fin: vec3f, pv: vec3f, det: vec4f, inst: ptr<storage, array<vec4<f32>>, read>, id: u32, half: u32, A: vec4f, e: vec4f, H: vec4f, t: f32, cam: vec3f, action: vec3f ) -> mat3x3<f32> {
  let I0 = inst[ id * 8u + half ]; let q = inst[ id * 8u + half + 1u ]; let sw = inst[ id * 8u + half + 2u ]; let fs = inst[ id * 8u + half + 3u ];
  let len = A.y; let turns = floor( sw.x ); let cyc = sw.x - turns; let amp = sw.y * A.w; let bend = sw.z; let aft = bend + turns / ( ${FINE}.0 * len );   // 整数部分是尾段晚弯的量，见 body.js 的 pack
  let seed = f32( id );
  var p = pos; var n = nor; let part = floor( fin.x + 0.5 ); let w = fin.y; let piv = vec3f( pv.x, pv.z, -pv.y ); let has = dot( pv, pv ) > 1e-10; let sd = sign( piv.z );
  // action.z 与 CPU 步态共用胸鳍游泳权重。慢划悬停和短冲滑行的鱼换气不踩同一拍。
  let respiration = 4.2 * t + seed * 3.1 + 3.6 * action.z + t * ( 0.48 - action.z + 0.32 * ( fHash( seed + 7.1 ) - 0.5 ) );
  let br = pow( max( 0.5 + 0.5 * sin( respiration ), 1e-4 ), 1.6 ); let breath = 0.004 * len;
  var ax = vec3f( 0.0, 0.0, 1.0 ); var an = 0.0; var lift = 0.0;
  if( part == 5.0 ){ ax = vec3f( 1.0, 0.0, 0.0 ); an = -sd * w * ( mix( -0.12, 0.55, fs.w ) + 0.04 * sin( 4.4 * t + seed ) ); }
  else if( ( part == 1.0 || part == 2.0 ) && has ){ an = fin.z * ( 1.0 - fs.z ); }                                                              // 背鳍 / 臀鳍像折扇一样收拢
  else if( part == 3.0 && has ){ an = fin.z * 0.22 * ( 1.0 - clamp( amp * 1.5, 0.0, 1.0 ) ); }
  if( part == 4.0 ){
    let inside = clamp( sd * bend * len * 1.9, -1.0, 1.0 );
    let brake = smoothstep( 0.42, 0.86, sw.w );
    if( action.x > 2.5 ){
      ax = normalize( vec3f( 0.2 + brake * 0.75, 1.0, -0.32 * brake ) );
      // 胸鳍先向外抬平，随后下压回划。转弯时内侧撑开，外侧回收。
      let beat = 6.2831853 * fs.x - w * 0.86 + sd * 0.32 + inside * 0.54;
      let sweep = 0.5 - 0.5 * cos( beat );
      an = sd * w * ( e.w + 0.65 * sw.w + 0.18 * inside + fs.y * sweep );
      lift = -sd * w * ( 0.13 * brake + fs.y * ( 0.38 + 0.62 * sin( beat ) ) );
    }else{
      // 小丑鱼、宝莲灯左右胸鳍交替划水（相差约半拍），神仙鱼仍近于同拍。
      let apart = select( 0.71, 1.45, action.x < 1.5 );
      // 刹车从左右交替划水转到双鳍一起兜水，根部先抬、梢部随后压回。
      let reach = mix( apart, 0.24, brake );
      let beat = 6.2831853 * fs.x - w * 1.18 + sd * reach + inside * 0.38;
      let stroke = 0.5 - 0.5 * cos( beat );
      an = sd * w * ( e.w + sw.w + 0.22 * max( inside, 0.0 ) + fs.y * ( 1.0 - inside * 0.65 ) * stroke );
      // 转弯时内鳍兜水，外鳍顺流收拢。刹车回划从鳍根传至外缘。
      // 支点沿肩带，刹车靠兜水和向外抬平。左右两根转轴应关于鱼体中面对称。
      ax = normalize( vec3f( 0.19 + 0.12 * brake, 1.0, -sd * 0.23 * brake ) );
      let outside = max( -inside, 0.0 );
      let cup = sin( beat - 0.67 * w );
      let drive = fs.y * ( 0.18 + 0.26 * action.z ) * ( 1.0 - 0.66 * outside );
      // 靠肩的短鳍条几乎竖直，不能像后缘长条那样绕纵轴提拉，否则前缘钻进鱼背。
      let arm = smoothstep( 0.0, 0.68, ( piv.x - p.x ) / max( length( p.xy - piv.xy ), 0.012 * len ) );
      lift = -sd * w * arm * ( 0.12 * brake + ( 0.38 + 0.72 * cup ) * drive );
      an = an * ( 1.0 - 0.62 * outside ) + sd * w * ( 0.13 * brake + 0.09 * abs( inside ) ) * cup;
      // 开到接近直角后软限位，鳍梢继续走回程，不能翻到鳃盖里侧。
      if( abs( an ) > 0.96 ){ an = sign( an ) * ( 0.96 + 0.53 * tanh( ( abs( an ) - 0.96 ) / 0.53 ) ); }
    }
  }
  if( action.x < 1.5 && has ){
    // 短硬鳍只让末端顺水，体轴波沿鳍条走到鳍尖。根部的位移和斜率都为零。
    if( part >= 1.0 && part <= 3.0 ){
      let wave = 6.2831853 * ( ( A.x - p.x ) / ( len * A.z ) - cyc ) + 1.36 * w;
      let trail = 0.008 * clamp( ( aft - bend ) * len, -1.0, 1.0 );
      let flex = select( 0.010, 0.019, part == 3.0 );
      p.z += len * w * w * ( trail + flex * min( amp, 1.2 ) * sin( wave ) );
    }
    if( part == 5.0 ){
      // 同一腹鳍权重下，长腹须需要更长的延迟。按实际长度分配，短腹鳍仍能贴身收拢。
      let reach = smoothstep( 0.15, 0.44, length( p - piv ) / len );
      let phase = 6.2831853 * ( 0.48 * t + seed * 0.31 ) + sd * 1.32 - w * ( 1.5 + 2.1 * reach );
      let drag = clamp( ( aft - bend ) * len, -1.0, 1.0 );
      p.z += len * w * w * ( ( 0.004 + reach * 0.028 ) * sin( phase ) + reach * 0.022 * drag );
      p.y += len * w * w * reach * 0.017 * cos( phase * 0.87 );
    }
  }
  if( action.x > 1.5 && ( ( part >= 1.0 && part <= 3.0 ) || part == 5.0 ) && has ){
    let span = w;
    // 与体轴波同向传播，鳍条远端相对局部体轴继续滞后。
    let phase = 6.2831853 * ( ( A.x - p.x ) / ( len * A.z ) - cyc ) + span * 1.25;
    // 长鳍在水里是软的：悬停时外缘也有看得见的柔波（约 2.5% 体长），摆尾、转弯时更大。再大（试过 4%）波面坡度过 45°，fincheck 判鳍面逐帧翻折，玻璃参照也被斜面遮掉过半。
    let soft = 0.026 + 0.014 * amp + 0.012 * min( abs( bend ) * len, 1.5 );
    if( action.x > 2.5 && part == 3.0 ){
      // 尾柄先行，两叶随水压张合。滑行时只留梢部的小幅余摆。
      let drive = smoothstep( 0.03, 0.36, amp + 0.14 * abs( bend ) * len );
      // 上缘长短鳍条相邻，按真实距离传播，避免同一高度处因展向权重突变而翻面。下叶回摆稍晚。
      let reach = smoothstep( 0.04, 0.44, length( p.xy - piv.xy ) / len );
      let lag = 6.2831853 * ( ( A.x - p.x ) / ( len * A.z ) - cyc ) + reach * ( 1.61 - 1.55 * ( p.y - piv.y ) / len );
      p.z += len * reach * ( ( 0.007 + 0.045 * drive ) * sin( lag ) + sd * 0.016 * drive * cos( lag * 2.0 ) );
    }else{
      p.z += len * span * span * soft * sin( phase );
    }
  }
  if( det.w > 0.0 ){
    let inhale = 0.5 + 0.5 * sin( respiration + 1.28 );
    let hinge = vec3f( A.x - 0.045 * len, 0.0, 0.0 );
    // 吸水时开口更明显，咬合时让位于吞咽，最大开角仍为 0.425 rad。
    let angle = -det.w * ( ( 0.065 + 0.04 * ( 1.0 - action.y ) ) * inhale + 0.36 * action.y );
    p = hinge + axRot( ax, angle, p - hinge ); n = axRot( ax, angle, n );
  }
  if( an != 0.0 ){ p = piv + axRot( ax, an, p - piv ); n = axRot( ax, an, n ); }
  if( lift != 0.0 ){
    let X = vec3f( 1.0, 0.0, 0.0 );
    p = piv + axRot( X, lift, p - piv ); n = axRot( X, lift, n );
  }
  if( part == 3.0 && w < 0.0 ){ // 双尾负权重是左右收角，停游时两片靠拢；原单尾权重恒为 1
    let yaw = sd * w * ( 1.0 - clamp( amp * 1.5, 0.0, 1.0 ) ); let Y = vec3f( 0.0, 1.0, 0.0 );
    p = piv + axRot( Y, yaw, p - piv ); n = axRot( Y, yaw, n );
  }
  if( part == 7.0 ){ p.z += sign( p.z ) * w * breath * ( 0.5 + 0.5 * sin( 4.712 * t + seed ) ); }
  if( det.x > 0.001 ){                                                                                                                       // 鳃盖随呼吸外掀
    p.z += sign( p.z ) * det.x * breath * ( 1.6 + 0.9 * clamp( amp, 0.0, 1.5 ) ) * br; n = normalize( vec3f( n.x - det.x * br * 0.25, n.y, n.z ) + vec3f( 0.0, 1e-5, 0.0 ) );
  }
  let ex = select( p.x, piv.x, part == 6.0 && has ); let C = fSpine( ex, cyc, amp, bend, aft, A, e, H ); let ct = inverseSqrt( 1.0 + C.z * C.z ); let st = C.z * ct;                // 眼球是硬的：整颗按眼心处的朝向转
  p = vec3f( C.x + ct * ( p.x - ex ) - st * p.z, p.y, C.y + st * ( p.x - ex ) + ct * p.z ); let N = normalize( vec3f( ct * n.x - st * n.z, n.y, st * n.x + ct * n.z ) );
  let P = I0.xyz + qRot( q, p ) * I0.w; let ridge = smoothstep( 0.15, 0.6, 1.0 - abs( dot( qRot( q, vec3f( 0.0, 0.0, 1.0 ) ), normalize( cam - I0.xyz ) ) ) );
  return mat3x3<f32>( P, qRot( q, N ), vec3f( ridge, br, 0.0 ) );
}`, [swim]);

/** 鸟嘌呤片层的薄膜干涉色：光程差随视角缩短，掠视偏蓝 */
export const filmAt = wgslFn(/* wgsl */`fn filmAt( nv: f32, d: f32 ) -> vec3f {
  let ct = sqrt( 1.0 - ( 1.0 - nv * nv ) * 0.55 ); let k = 6.2831853 * d * ct / vec3f( 0.62, 0.54, 0.46 ); return 0.5 + 0.5 * cos( k );
}`);
