/* 鱼的模型与贴图由 assets.js 按场景名单载入，这里核对通道、量体形 */
import { photoShape } from './body.js';
import { checkReal } from './check.js';
import { loadGoldfishMotion } from './goldfish-motion.js';

// 实测波形写回 meta：着色、碰撞、鱼间接触和验收工具读的是同一份
const realFish = (spec, a) => { checkReal(spec, a); if(spec.wave) a.meta.swim = { ...a.meta.swim, ...spec.wave }; const swim = a.meta.swim; return { ...a, swim, shape:photoShape(a.geometry, swim), k:spec.L/swim.length }; };
/** @param {any} spec 物种 @param {Record<string,any>} [assets] @returns {Promise<any>} { geometry, meta, alb, nor, orm, swim, shape, k, motion? } */
export async function loadFish(spec, assets={}){
  const fish = realFish(spec, assets[`fish_${spec.model}`]);
  fish.motion = await loadGoldfishMotion(spec.id,fish.geometry);
  return fish;
}
