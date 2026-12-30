/* ================================================================
 * 水上物件的远近范围：画面按 8、32 … 1024 像素分块，每块记水上物件最近、最远的视深。
 * 自然水域的水面倒影每个像素要沿反射线走 28 步，九成的线什么也碰不到。先拿整条线、再拿每 7 步去查范围，
 * 深度对不上的整段跳过；查不掉的照原样一步步走，命中的步子和不查时一样。草在动，每帧重建
 * ================================================================ */
import { instancedArray, instanceIndex, wgsl, wgslFn } from 'three/tsl';
import { EYE } from '../dims.js';

/** 分块边长、每层在缓冲里的起点。行距按 4096 像素宽固定，换窗口大小不用重建 */
const TILES = [8,32,64,128,256,512,1024], SPAN = 4096, BASE = TILES.map((_,l)=>TILES.slice(0,l).reduce((s,k)=>s+(SPAN/k)**2,0)), SIZE = TILES.reduce((s,k)=>s+(SPAN/k)**2,0);
const f = v => Number.isInteger(v) ? `${v}.0` : String(v), depthToW = z => `${f(+(EYE.near*EYE.far).toFixed(4))} / ( ${f(EYE.far)} - ${f(+(EYE.far-EYE.near).toFixed(4))} * ${z} )`;

/** tM、tD 要能 gather，S、dS 是各自的采样器 */
export function createRanges({ tM, tD, S, dS, res }){
  const buf = instancedArray(SIZE,'vec2');                       // x = -最近，y = 最远：两个都取最大
  const jobs = TILES.map((k,l)=>{
    const d = l ? TILES[l-1] : 2, n = k/d;                       // 最细一层一次取 2×2 个像素。贴边时取样器自己夹住，不会越界
    const fn = wgslFn(/* wgsl */`fn range${k}( id: u32, res: vec2f, buf: ptr<storage, array<vec2<f32>>, read_write>${l ? '' : ', tM: texture_2d<f32>, tD: texture_depth_2d, S: sampler, dS: sampler'} ) -> void {
      let size = vec2i( res ); let grid = ( size + ${k-1} ) / ${k}; if( id >= u32( grid.x * grid.y ) ){ return; }
      let p = vec2i( i32( id ) % grid.x, i32( id ) / grid.x ); var r = vec2f( -1e9 );
      for( var y = 0; y < ${n}; y++ ){ for( var x = 0; x < ${n}; x++ ){
        let q = p * ${n} + vec2i( x, y ); if( any( q * ${d} >= size ) ){ continue; }
        ${l ? `r = max( r, (*buf)[ ${BASE[l-1]} + q.y * ${SPAN/d} + q.x ] );`
          : `let at = ( vec2f( q * 2 ) + 1.0 ) / res; let dry = textureGather( 3, tM, S, at ) < vec4f( 0.004 );
        if( any( dry ) ){ let z = textureGather( tD, dS, at ); let hit = dry & ( z < vec4f( 1.0 ) ); let w = ${depthToW('z')}; let near = select( vec4f( 1e9 ), w, hit ); let far = select( vec4f( -1e9 ), w, hit );
          r = max( r, vec2f( -min( min( near.x, near.y ), min( near.z, near.w ) ), max( max( far.x, far.y ), max( far.z, far.w ) ) ) ); }`}
      } }
      (*buf)[ ${BASE[l]} + p.y * ${SPAN/k} + p.x ] = r;
    }`);
    return fn({ id:instanceIndex, res, buf, ...(!l && { tM, tD, S, dS }) }).compute([1,1,1]);
  });
  return {
    buf, jobs,
    /** 画面太大或太小时不用：太大缓冲装不下，太小查范围比照走还贵 */
    fits:(w,h)=>w<=SPAN && h<=SPAN && w*h>1e6,
    resize(w,h){ jobs.forEach((j,i)=>{ const k = TILES[i]; j.dispatchSize = [Math.ceil(Math.ceil(w/k)*Math.ceil(h/k)/64),1,1]; }); },
  };
}

/** 第 i 到 e 步这一段碰不碰得到水上物件。返回 x = 1 可以跳过，y = 这一段末步的视深 */
export const rangeCode = wgsl(/* wgsl */`fn rangeMiss( buf: ptr<storage, array<vec2f>, read>, sa: vec3f, sb: vec3f, jit: f32, i: i32, e: i32, w0: f32, res: vec2f ) -> vec2f {
  let a = mix( sa, sb, ( f32( i ) - jit ) / 28.0 ); let b = mix( sa, sb, ( f32( e ) - jit ) / 28.0 ); let w = 1.0 / b.z;
  let u = ( vec2f( a.x, -a.y ) * 0.5 + 0.5 ) * res; let v = ( vec2f( b.x, -b.y ) * 0.5 + 0.5 ) * res; let lo = min( u, v ); let hi = max( u, v );
  if( e < 28 && ( any( lo < vec2f( 2.0 ) ) || any( hi >= res - 2.0 ) ) ){ return vec2f( 0.0 ); }                      // 中途出屏要在出屏那一步停，不能跳
  var p = vec2i( clamp( lo - 1.0, vec2f( 0.0 ), res - 1.0 ) ) / 32; var q = vec2i( clamp( hi + 1.0, vec2f( 0.0 ), res - 1.0 ) ) / 32; var row = ${SPAN/32}; var at = ${BASE[1]};
  while( any( q - p > vec2i( 1 ) ) ){ if( row == ${SPAN/1024} ){ return vec2f( 0.0 ); } at += row * row; row /= 2; p /= 2; q /= 2; }                  // 换到 2×2 块盖得住的那一层
  let y = at + p.y * row; let z = at + q.y * row; let r = max( max( (*buf)[ y + p.x ], (*buf)[ y + q.x ] ), max( (*buf)[ z + p.x ], (*buf)[ z + q.x ] ) );
  return select( vec2f( 0.0 ), vec2f( 1.0, w ), r.y < min( w0, w ) - 0.08 || -r.x > max( w0, w ) + 0.08 );                // 比逐步判断的 0.03 宽，吸收舍入
}`);
