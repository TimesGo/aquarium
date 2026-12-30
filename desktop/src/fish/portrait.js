/* 同种鱼按各自原片调整体形。输入和输出均在静息坐标，之后再由 photoV 统一驱动口鳃、划水和转身。 */
import { Vector4 } from 'three/webgpu';
import { float, uint, uniformArray, vec3, wgslFn } from 'three/tsl';

// 金鱼各花色的肩部截面来自本尾侧照。先按静息体长放样，后续体长、体高和游动共用这套顶点。
// 四个紧支撑基函数及眼眶遮罩与 loft.shoulder_lift 一致。法线随两方向偏导同步转动。
const shoulderV = wgslFn(`fn shoulderV(p:vec3f, n:vec3f, part:f32, sl:f32, rim:f32, weights:vec4f) -> mat3x3<f32>{
  let s = (0.5-p.x)/sl;
  let h = p.y/sl;
  let nose = max(0.11-s,0.0);
  let lower = rim-2.9*nose*nose;
  if(part!=0.0 || s>=0.5 || h<=lower){ return mat3x3<f32>(p,n,vec3f(0)); }
  let t = (vec4f(s)-vec4f(0.09,0.18,0.27,0.36))/0.14;
  let b = max(vec4f(0.0),vec4f(1.0)-t*t);
  let w = weights*b*b;
  let lift = dot(w,b);
  let span = max(0.021,0.52*s-0.04);
  let a = saturate((h-lower)/span);
  let mask = a*a*(3.0-2.0*a);
  let dh = lift*6.0*a*(1.0-a)/span;
  let ds = -6.0/0.14*dot(w,t)*mask - dh*(5.8*nose + a*select(0.0,0.52,span>0.021));
  let ny = n.y/(1.0+dh);
  return mat3x3<f32>(p+vec3f(0,sl*lift*mask,0),vec3f(n.x+ds*ny,ny,n.z),vec3f(0));
}`);

// 红礼服与蓝草的背鳍后缘不同。只拉开超过鳍基的后半扇，法线按伸缩的倒数变换。
const dorsalV = wgslFn(`fn dorsalV(p:vec3f, n:vec3f, part:f32, sl:f32, sweep:vec4f) -> vec2f{
  if(part!=1.0 || sweep.z==0.0){ return vec2f(p.x,n.x); }
  let span = sweep.y-sweep.x;
  let t = saturate(((0.5-p.x)/sl-sweep.x)/span);
  let stretch = 1.0+6.0*t*(1.0-t)*sweep.z/span;
  return vec2f(p.x-sl*sweep.z*t*t*(3.0-2.0*t),n.x/stretch);
}`);

// 原片记录尾柄相对标准模型的位移、背腹高度比、俯视体宽比、胸鳍相对鳃盖的夹角差。
// 吻和尾尖固定。躯干、尾段在尾柄处衔接，眼和关节随它一起走。关节坐标仍使用 Blender 的轴序。
const portraitV = wgslFn(`fn portraitV(p0:vec3f, n0:vec3f, pivot:vec3f, part:f32, sl:f32, fit:vec4f) -> mat3x3<f32>{
  let stretch = vec2f(1.0+fit.x/sl, 1.0-fit.x/(1.0-sl));
  let d = vec2f(0.5)-vec2f(p0.x,pivot.x);
  let x = vec2f(p0.x,pivot.x) - fit.x*min(d/sl,(vec2f(1.0)-d)/(1.0-sl));
  let joint = vec3f(x.y, pivot.y*fit.z, pivot.z*fit.y);
  var p = vec3f(x.x, p0.yz*fit.yz);
  var n = normalize(n0 / vec3f(select(stretch.x,stretch.y,d.x>sl),fit.yz));
  if(part==4.0){
    let c = cos(fit.w); let s = sin(fit.w);
    let turn = mat2x2f(c,s,-s,c);
    p = vec3f(joint.xz+turn*(p.xy-joint.xz),p.z);
    n = vec3f(turn*n.xy,n.z);
  }
  return mat3x3<f32>(p,n,select(joint,pivot,dot(pivot,pivot)==0.0));
}`);

/** 图集按实例编号循环，体形与花色用同一编号。旧版网格没有这张表。 */
export function portraitVertex(meta, index, p, n, pivot, fin){
  if(!meta.proportions) return { p, n, pivot };
  const coat = uint(float(index).mod(meta.proportions.length));
  const row = table=>uniformArray(table.map(v=>new Vector4(...v)), 'vec4').element(coat);
  if(meta.shoulders){
    const surface = shoulderV(p,n,fin.x,float(meta.sl),float(meta.shoulders.rim),row(meta.shoulders.weights));
    p = surface.element(0);
    n = surface.element(1);
  }
  if(meta.dorsalSweep){
    const dorsal = dorsalV(p,n,fin.x,float(meta.sl),row(meta.dorsalSweep));
    p = vec3(dorsal.x,p.yz);
    n = vec3(dorsal.y,n.yz);
  }
  const vertex = portraitV(p,n,pivot,fin.x,float(meta.sl),row(meta.proportions));
  return { p:vertex.element(0), n:vertex.element(1), pivot:vertex.element(2) };
}
