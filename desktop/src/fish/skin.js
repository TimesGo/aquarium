/* ================================================================
 * 鱼皮材质：与造景同一套 G-buffer，光照、阴影、焦散、GI、水吸收自动一致（规格 T6.3）
 * 鳞片下的鸟嘌呤片层是真正的镜面反射体，水下几乎只有它还有高光 → 只用 F0（金属度）表达银光与虹彩，没有任何自发光
 *   一张 albedo 要同时装漫反射 D 与镜面 S：albedo = D + S，metal = 亮度(S) / 亮度(D + S)，光照侧拆开后两项各归各
 * ================================================================ */
import { Mesh, InstancedBufferGeometry, Sphere, StorageBufferAttribute, Vector3 } from 'three/webgpu';
import { Fn, abs, clamp, dot, max, normalLocal, normalize, positionWorld, storage, vec3 } from 'three/tsl';
import { DYN_LAYER } from '../lamps.js';
import { F } from '../frame.js';

export const lum = c => dot(c, vec3(0.2126,0.7152,0.0722));
export const store = (a, n) => storage(new StorageBufferAttribute(a, 4), 'vec4', n).toReadOnly();

/** 顶点函数返回 mat3：位置给 positionNode，法线写进 normalLocal（gbuffer 的双面判断读它） */
export const placed = now => Fn(()=>{ const r = now.toVar(); normalLocal.assign(r.element(1)); return r.element(0); })();

export function meshOf(geometry, names, mat, count){
  const g = new InstancedBufferGeometry(); g.index = geometry.index; for(const n of names) g.setAttribute(n, geometry.attributes[n]); g.instanceCount = count;
  g.boundingSphere = new Sphere(new Vector3(0,1,0), 2.6); g.computeBoundingSphere = () => {};
  const m = new Mesh(g, mat); m.name = 'fish'; m.frustumCulled = false; m.layers.set(DYN_LAYER); return m;
}
/** 漫反射 + 镜面反射体合成 albedo / metal */
export const split = (D, S) => { const a = clamp(D.add(S), 0.004, 0.85); return { albedo:a, metal:clamp(lum(S).div(max(lum(a), 1e-3)), 0, 0.92) }; };
export const viewCos = N => abs(dot(N, normalize(F.cam.sub(positionWorld))));
