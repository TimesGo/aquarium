import { vec3, wgslFn } from 'three/tsl';
import { portraitVertex } from './portrait.js';

// 可选的动作文件，仓库不带。别放进 public，也别用 import 打进发布包。
export async function loadGoldfishMotion(species, geometry){
  const { position } = geometry.attributes;
  // 网格重建后旧动作会失配。退回程序步态是对的，但要说出来，否则看图的人不知道游姿已经变差。
  const stale = () => { console.warn(`实拍动作与当前网格对不上，${species} 已退回程序步态。按新网格重做动作文件，或删掉它`); return null; };
  const name = species==='gold' ? 'ryukin' : species==='ranchu' ? 'ranchu' : null;
  const loc = globalThis.location;
  if(!name || !loc || (!import.meta.env?.DEV && loc.protocol!=='app:') || new URLSearchParams(loc.search).get(name+'Motion')==='0') return null;
  try {
    const response = await fetch('/.assets-src/'+name+'-motion.bin');
    if(!response.ok || response.status===204) return null;
    const data = new Float32Array(await response.arrayBuffer());
    if(data.length!==46*position.count*8 || !data.every(Number.isFinite)) return stale();
    // 首帧是原始网格。重建鱼后即使点数没变，顶点次序也可能已变。
    for(let i=0;i<position.count;i++){
      if(Math.abs(position.getX(i)-data[i*8])>1e-5 || Math.abs(position.getY(i)-data[i*8+1])>1e-5 || Math.abs(position.getZ(i)-data[i*8+2])>1e-5) return stale();
    }
    return jointShifts(data,geometry);
  }catch{
    return null;
  }
}

/** 各花色的胸鳍要绕关节再转一个角度，动作会带着关节走。逐帧量出胸鳍根的平面位移，存进该侧胸鳍顶点空着的两个 w。
 * @param {Float32Array} data @param {any} geometry */
export function jointShifts(data, geometry){
  const { position, _fin:fin, _piv:piv } = geometry.attributes, n = position.count;
  for(const side of [1,-1]){
    const fins = [];
    for(let i=0;i<n;i++) if(Math.round(fin.getX(i))===4 && piv.getY(i)*side>0)
      // 枢轴是 Blender 轴序，竖直在 z，横向在 -y。
      fins.push([Math.hypot(position.getX(i)-piv.getX(i),position.getY(i)-piv.getZ(i),position.getZ(i)+piv.getY(i)),i]);
    if(!fins.length) continue;
    const root = fins.sort((a,b)=>a[0]-b[0]).slice(0,Math.ceil(fins.length*0.06)).map(v=>v[1]);
    for(let at=0;at<data.length;at+=n*8) for(const k of [0,1]){
      const shift = root.reduce((sum,i)=>sum+data[at+i*8+k]-data[i*8+k],0)/root.length;
      for(const [,i] of fins) data[at+i*8+(k ? 7 : 3)] = shift;
    }
  }
  return data;
}

// 动作绑在共用的基础网格上，每尾的肩高和比例要在取出动作帧之后再套一遍，否则一播动作，头背就塌回基础网格。
// 当前帧和历史帧共用同一采样规则。片段首尾让回程序步态，避免回卷跳帧。
// 返回位置、法线、（关节位移 x、y，权重）。没有权重时原样交回静息顶点。
const frameV = wgslFn(`
fn goldfishFrame(p0:vec3f, n0:vec3f, buf:ptr<storage, array<vec4<f32>>,read>, v:u32, count:u32, time:f32, id:f32, weight:f32)->mat3x3<f32>{
  if(weight<=0.0){ return mat3x3<f32>(p0,n0,vec3f(0)); }
  let frame = fract(time*(0.313+0.04*fract(id*0.38))+id*0.618034)*45.0;
  let w = weight*smoothstep(0.0,4.0,min(frame,45.0-frame));
  let a = (u32(floor(frame))*count+v)*2u;
  let b = (u32(ceil(frame))*count+v)*2u;
  let p = mix(buf[a],buf[b],fract(frame));
  let n = mix(buf[a+1u],buf[b+1u],fract(frame));
  return mat3x3<f32>(p.xyz,n.xyz,vec3f(p.w,n.w,w));
}`);
const placeV = wgslFn(`
fn goldfishPlace(base:mat3x3<f32>, p0:vec3f, n0:vec3f, w:f32, iq:vec4f, center:vec4f, form:vec3f)->mat3x3<f32>{
  if(w<=0.0){ return base; }
  let p = p0*form;
  let n = normalize(n0/form);
  let P = p+2.0*cross(iq.xyz,cross(iq.xyz,p)+iq.w*p);
  let N = n+2.0*cross(iq.xyz,cross(iq.xyz,n)+iq.w*n);
  return mat3x3<f32>(mix(base[0],center.xyz+center.w*P,w),normalize(mix(base[1],N,w)),base[2]);
}`);

/** 静息网格 rest = { p, n, pivot } 是未套体形的原始顶点。 */
export function goldfishPose({ base, meta, rest, fin, motion, vertex, count, time, id, weight, turn, center, form }){
  const frame = frameV(rest.p,rest.n,motion,vertex,count,time,id,weight), extra = frame.element(2);
  const own = portraitVertex(meta,id,frame.element(0),frame.element(1),rest.pivot.add(vec3(extra.x,0,extra.y)),fin);
  return placeV(base,own.p,own.n,extra.z,turn,center,form);
}
