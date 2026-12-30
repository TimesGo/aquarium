/** 花色在图集里排两列，每格和法线图同大 */
export const coatGrid = ({ coats }) => [2,Math.ceil(coats.length/2)];

/** 重做过的鱼必须齐全：颜色、法线、粗糙度、鳍厚度、银色反光层（后三个并在 orm 里），以及步态属性。缺一样就当场报错，不拿旧鱼或空白顶替（规格 F1.3、F3.1）
 * @param {any} spec @param {any} a assets.js 的 loadFishAsset 结果 */
export function checkReal(spec, a){
  if(!a) throw new Error(`没有鱼模型：${spec.id}（assets/models/fish_${spec.model}，先运行 npm run assets:fish）`);
  for(const k of ['alb','nor','orm']) if(!a[k]) throw new Error(`${spec.id} 缺贴图通道：${k}`);
  for(const k of ['position','normal','uv','_fin','_piv','_detail','_eye']) if(!a.geometry?.attributes[k]) throw new Error(`${spec.id} 缺网格属性：${k}`);
  if(!a.meta?.swim) throw new Error(`${spec.id} 缺步态参数`);
  const { portrait, proportions, shoulders, dorsalSweep, sl, coats } = a.meta;
  if((portrait || proportions!==undefined) && (!Array.isArray(proportions) || proportions.length!==coats?.length || !Number.isFinite(sl) || !(sl>0 && sl<1) ||
    proportions.some(r=>!Array.isArray(r) || r.length!==4 || !r.every(Number.isFinite) || sl+r[0]<=0 || sl+r[0]>=1 || r[1]<=0 || r[2]<=0)))
    throw new Error(`${spec.id} 花色与体形参数不匹配`);
  if(shoulders!==undefined && (!proportions || !Number.isFinite(shoulders?.rim) || !Array.isArray(shoulders.weights) ||
    shoulders.weights.length!==coats.length || shoulders.weights.some(r=>!Array.isArray(r) || r.length!==4 || !r.every(Number.isFinite))))
    throw new Error(`${spec.id} 花色与肩部截面不匹配`);
  if(dorsalSweep!==undefined && (!proportions || !Array.isArray(dorsalSweep) || dorsalSweep.length!==coats.length ||
    dorsalSweep.some(r=>!Array.isArray(r) || r.length!==4 || !r.every(Number.isFinite) || r[0]>=r[1] || r[2]<0)))
    throw new Error(`${spec.id} 花色与背鳍展长不匹配`);
  if(a.meta.coats){
    const {width,height} = a.nor.image, [cols,rows] = coatGrid(a.meta);
    if(!a.meta.coats.length || a.meta.coats.length>6 || [a.alb,a.orm].some(t=>t.image.width!==cols*width || t.image.height!==rows*height))
      throw new Error(`${spec.id} 花色数量或图集尺寸不符`);
  }
}
