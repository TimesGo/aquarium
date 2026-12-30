// @ts-check
/* ================================================================
 * 水族箱尺寸：纯常量，无任何依赖
 * 鱼群、边界和缸体都从这里读
 * ================================================================ */
/** @type {Readonly<{ W:number, H:number, D:number, glass:number, waterY:number }>} */
export const TANK = Object.freeze({
  W: 4.6, H: 2.2, D: 1.8,          // 玻璃外尺寸
  glass: 0.035,                    // 玻璃厚
  waterY: 1.84,                    // 水面高度
});
