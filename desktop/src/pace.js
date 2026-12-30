// @ts-check
/* 主循环的节拍：默认每次屏幕刷新都画；限了帧率就挑离预定时刻最近的那次刷新画，其余跳过。只管时间，不碰界面 */

/** 可选的上限，0 = 跟随显示器 */
export const CAPS = [0, 80, 60];

/** 这次刷新画不画。画就返回走多少秒，不画返回 null。
 * now 要用刷新回调给的时刻，不用回调里现取的时间：现取的带着排队的零头，160 Hz 下一步 6 毫秒能差出一两毫秒，匀速的东西看着一顿一顿
 * @param {{ last:number, tick?:number, due?:number }} clock @param {number} now 毫秒 @param {number} cap 每秒最多几帧，0 不限 @returns {number|null} */
export function pace(clock, now, cap){
  const gap = Math.max(0, now-(clock.tick ?? now)); clock.tick = now;
  if(cap>0){
    const T = 1000/cap, due = clock.due ?? now; if(now<due-Math.min(gap, T)/2) return null;
    clock.due = now-due>T ? now+T : due+T;                                  // 落后超过一帧就从现在重新排，不连着补画
  } else clock.due = undefined;
  const dt = Math.min(Math.max(0, now-clock.last)/1000, 0.05); clock.last = now; return dt;
}

/** 数实际画了几帧，每半秒给一个整数，其余时候给 null */
export function createCounter(span=500){
  let from = NaN, n = 0;
  return (/** @type {number} */ now) => {
    if(!(now-from<span*4)){ from = now; n = 0; return null; }                // 第一帧，或停了很久才回来：重新数
    n++; if(now-from<span) return null; const v = Math.round(n*1000/(now-from)); from = now; n = 0; return v;
  };
}
