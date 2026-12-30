/* 珍珠马甲的腹须和神仙鱼的腹鳍。以两条真实边界求半宽和横向位置，给小于一个像素的鳍丝计算面积覆盖。
 * 只扩前向混合的取样面。实体网格、阴影、碰撞和鳍根仍用原网格。 */
import { BufferAttribute } from 'three/webgpu';
import { attribute, clamp, dFdx, dFdy, length, max, min, mix, smoothstep, varying, vec2, wgslFn } from 'three/tsl';
import { F } from '../frame.js';

/** 横向坐标来自图集。细分后两条边未必在同一行，沿鳍根到鳍梢的弧长权重配对。 */
export function sections({ position:p, uv, _fin:f, _piv:pivot }){
  const tape = new BufferAttribute(new Float32Array(p.count*4),4);
  for(const side of [-1,1]){
    let lo = Infinity, hi = -Infinity;
    const strip = [];
    for(let i=0;i<p.count;i++) if(f.getX(i)===5 && pivot.getY(i)*side>0){
      strip.push(i);
      lo = Math.min(lo,uv.getX(i)); hi = Math.max(hi,uv.getX(i));
    }
    if(!(hi>lo)) continue;
    strip.sort((a,b)=>f.getY(a)-f.getY(b));
    const edge = u=>{
      const row = strip.filter(i=>Math.abs(uv.getX(i)-u)<1e-5);
      let j = 0;
      return (t,c)=>{
        while(j<row.length-1 && f.getY(row[j+1])<=t) j++;
        const a = row[j], b = row[j+1] ?? a;
        const k = a===b ? 0 : Math.max(0,(t-f.getY(a))/(f.getY(b)-f.getY(a)));
        return p.getComponent(a,c)*(1-k)+p.getComponent(b,c)*k;
      };
    };
    const left = edge(lo), right = edge(hi);
    for(const i of strip){
      const t = f.getY(i);
      for(let c=0;c<3;c++) tape.setComponent(i,c,(right(t,c)-left(t,c))*0.5);
      tape.setW(i,2*(uv.getX(i)-lo)/(hi-lo)-1);
    }
  }
  return tape;
}

// 用当前视口估算须的半宽。流畅模式会裁剪视口，去掉投影中心偏移，像素尺度才不会跟着裁区跳动。
const spread = wgslFn(`fn spread( axis:vec4f, body:vec4f, vp:mat4x4f, res:vec2f ) -> vec4f {
  let r = length( axis.xyz );
  if( r < 1e-7 || body.w <= 0.0 ){ return vec4f( 0.0, 0.0, 0.0, 1.0 ); }
  let rows = transpose( vp );
  let scale = length( cross( rows[1].xyz, rows[3].xyz ) ) * res.y * 0.5;
  let z = max( 0.01, dot( rows[3], vec4f( body.xyz, 1.0 ) ) );
  let px = max( 0.01, r * body.w * scale / z );
  let gain = clamp( 1.35 / px, 1.0, 40.0 );
  return vec4f( axis.xyz * axis.w * ( gain - 1.0 ), 1.0 / gain );
}`);

export function feelers(now, prev){
  const axis = attribute('_feeler','vec4');
  const a = spread(axis,now,F.vp,F.res), b = spread(axis,prev,F.pvp,F.res);
  const sample = varying(vec2(axis.w,a.w));
  // 横向梯度给出一个屏幕像素跨过的距离。取像素与须实际宽度的重合长度，不加亮膜内。
  const slope = max(length(vec2(dFdx(sample.x),dFdy(sample.x))),1e-5);
  const r = sample.y.div(slope), d = sample.x.abs().div(slope);
  const cover = min(r.mul(2),clamp(r.sub(d).add(0.5),0,1));
  return { now:a.xyz, prev:b.xyz, alpha:mix(cover,1,smoothstep(0.62,1,sample.y)) };
}
