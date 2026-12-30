/* 玻璃水管的材质，ADA 缸和用玻璃滤水管的缸共用 */
import { dot, float, fract, mix, normalize, normalWorldGeometry, positionWorld, screenCoordinate, smoothstep, vec2, vec3 } from 'three/tsl';
import { F } from '../frame.js';
import { gMaterial } from '../gbuffer.js';

/** 管壁只在掠射处看得见：延迟管线没有透明通道，用轮廓遮罩留出管壁与高光，中间透出后面的东西 */
export function glassMat(interior=false){
  const V = normalize(F.cam.sub(positionWorld)), N = normalize(normalWorldGeometry), nv = dot(N,V).abs(), n = fract(dot(screenCoordinate.xy.add(vec2(5.588238,5.588238).mul(F.frame.mod(64))), vec2(0.06711056,0.00583715))).mul(52.9829189).fract();
  // 竖管上一条窄高光：柱面把侧上方的灯面压成一道亮线
  const h = normalize(normalize(V.xz).add(vec2(0.62,0.30))), line = smoothstep(0.975, 0.992, dot(normalize(N.xz.add(1e-4)), h)).mul(smoothstep(0.35, 0.05, N.y.abs()));
  const m = gMaterial({ interior, albedo:mix(vec3(0.085,0.145,0.130), vec3(0.50,0.56,0.55), line), rough:float(0.06), trans:float(0.5), mask:smoothstep(0.86, 0.50, nv).max(line.mul(0.75)).greaterThan(n.mul(0.9).add(0.05)) });
  m.userData.grainy = true;          // 网点逐帧变，静物复用时要照画（realtime/scenery.js）
  return m;
}
