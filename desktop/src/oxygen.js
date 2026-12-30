/* 水草产氧：缸灯照到草丛顶上有多少光 → 溶氧（core/oxygen.js）→ 叶面冒多少泡（F.pearl，pearls.js 照着画）
 * 跟随时间与“看一天”按整天的曲线走，某个钟点总是同一个值，随时开关页面都接得上。手动选灯时水里一小时缩成一分钟，换了灯很快看得到变化 */
import { HX, HZ, UNIT_M, WY } from './dims.js';
import { F } from './frame.js';
import { EFF_Y, SEG } from './lamps.js';
import { balance, curveAt, dayCurve, pearling, saturation, settle } from './core/oxygen.js';
import { calibrate, flux, ppfd } from './light/photometry.js';
import { kindOf } from './light/presets.js';
import { lightAt } from './light/schedule.js';
import { foliage } from './pearls.js';

const FAST = 60;                                          // 手动选灯时水里的时间快多少倍
const FOLLOW = 3, SWELL = 6, PREVIEW = 0.3;               // 秒：靠向整天曲线、气泡增减各要多久；“看一天”时钟走得快，两样都用最后一个

/** 草丛顶上的 PPFD。沿用测光探头那套换算，只是不算阴影，取全缸平均 @param {{ def:any, light:any, top:number }} o top 草丛平均高度 @returns {(s:{ master:number, zones:number[], ch:Record<string,number>, tint:number[] })=>number} */
export function canopyLight({ def, light, top }){
  const names = light.channels, table = light.table(), white = def.lamp.col, { colors, photons, unit } = calibrate({ table, names, kind:kindOf(names), white, lamps:SEG, effY:EFF_Y });
  const share = SEG.map(l=>flux([l], EFF_Y).into/(4*HX*HZ)), fade = def.water.sigma.map(s=>Math.exp(-s*Math.max(0, WY-top)));
  return ({ master, zones:[l,m,r], ch, tint }) => {
    const T = share[0]*m+share[1]*l+share[2]*r, on = Object.fromEntries(names.map(c=>[c, (ch[c] ?? 0)*master])), mix = [0,1,2].map(i=>names.reduce((a,c)=>a+table[c].color[i]*table[c].gain*on[c]*tint[i], 0));
    return mix.some(v=>v>0) ? ppfd(mix.map((v,i)=>v*T*fade[i]), { mix, intensity:1, ch:on, tint, colors, photons, perUnit:unit }) : 0;
  };
}

/** @param {{ def:any, light:any, tank:any, fish:any, pearls:{ sync:()=>void } }} o */
export function createOxygen({ def, light, tank, fish, pearls }){
  const { leaf, vigor, top } = foliage(tank.leaves()), at = canopyLight({ def, light, top }), M2 = UNIT_M*UNIT_M;
  let bed = 0; for(let i=0;i<24;i++) for(let j=0;j<10;j++) bed += tank.bedY(((i+0.5)/12-1)*HX, ((j+0.5)/5-1)*HZ)/240;
  // 体重按体长的立方估，体长用不含尾鳍的厘米数
  const ground = 4*HX*HZ*M2, water = { leaf, ground, vigor, litres:ground*(WY-bed)*UNIT_M*1000, fish:fish.schools.reduce((a,s)=>a+s.pos.length*0.02*s.spec.sl**3/1000, 0) };
  let mg = NaN, ppf = 0, foam = NaN, curve = /** @type {Float32Array|null} */ (null), from = /** @type {any[]} */ ([]);
  /** 作息、总亮度或分区改了才重算整天 @param {any} d 灯光控制器 */
  const day = d => { const now = [d.plan, d.saved.dim, ...d.saved.zones]; if(!curve || now.some((v,i)=>v!==from[i])){ from = now; curve = dayCurve(water, m=>{ const p = lightAt(d.plan, m); return p ? at({ ch:p.ch, tint:p.tint, master:d.saved.dim, zones:d.saved.zones }) : 0; }); } return curve; };
  return {
    water,
    /** 每帧一次。没有灯光控制器（验收页）时直接取这盏灯长时间照下去的样子，画面只由灯决定 @param {number} dt @param {any} [director] @param {boolean} [show] 画不画气泡 */
    update(dt, director=null, show=true){
      ppf = at(director?.state ?? light.state()); const { rest } = balance(water, ppf), first = Number.isNaN(mg);
      const quick = !!director?.previewing;
      if(!director) mg = rest;
      else if(quick || director.saved.mode==='plan'){ const want = curveAt(day(director), director.minute); mg = first ? want : mg+(want-mg)*(1-Math.exp(-dt/(quick ? PREVIEW : FOLLOW))); }
      else mg = first ? rest : settle(mg, rest, dt*FAST/60);
      const want = pearling(mg, ppf); foam = !director || first ? want : foam+(want-foam)*(1-Math.exp(-dt/(quick ? PREVIEW : SWELL)));
      F.pearl.value = show && foam>0.002 ? foam : 0; pearls.sync();
    },
    /** 面板上的读数：溶氧 mg/L、饱和度、草丛顶上的 PPFD、净产氧 mg/h、冒泡程度 */
    get now(){ const { make, spend } = balance(water, ppf); return { mg, full:mg/saturation(), ppfd:ppf, net:make-spend, foam }; },
  };
}
