import { describe, it, expect, vi } from 'vitest';
import { BufferAttribute, BufferGeometry, DataTexture } from 'three';
import { float, mat3, uint, vec3, vec4 } from 'three/tsl';

const shaped = vi.hoisted(()=>/** @type {any[]} */ ([]));
vi.mock('../desktop/src/fish/portrait.js', async load => {
  const real = /** @type {any} */ (await load());
  return { ...real, portraitVertex:(...a)=>{ shaped.push(a); return real.portraitVertex(...a); } };
});
const { goldfishPose, jointShifts } = await import('../desktop/src/fish/goldfish-motion.js');
const { realMesh } = await import('../desktop/src/fish/skin-real.js');
const { speciesOf } = await import('../desktop/src/fish/species.js');
const { specShape } = await import('../desktop/src/fish/body.js');
const { FishState } = await import('../desktop/src/fish/world.js');

describe('金鱼实拍动作', () => {
  it('动作帧套用本尾的肩高和比例，不塌回共用网格', () => {
    const meta = { sl:0.65, proportions:[[0.03,1,1,-0.6]], shoulders:{ rim:0.038, weights:[[0.01,0.02,0.04,0.03]] } };
    const rest = { p:vec3(1), n:vec3(0,1,0), pivot:vec3(0) };
    goldfishPose({ base:mat3(1), meta, rest, fin:vec3(0), motion:vec4(0), vertex:uint(0), count:uint(1), time:float(0), id:float(0),
      weight:float(1), turn:vec4(0), center:vec4(0), form:vec3(1) });
    expect(shaped).toHaveLength(1);
    expect(shaped[0][0]).toBe(meta);
    expect(shaped[0][2]).not.toBe(rest.p);      // 输入是动作帧里的顶点，不是静息顶点
  });

  it.each(['gold','ranchu'])('%s 整条鱼的材质在有动作和没动作时用同一份体形参数', id => {
    const spec = { ...speciesOf(id), count:2, slice:true };
    const meta = { studio:true, portrait:true, sl:0.65, eyeRect:[256,256], coats:['甲','乙'], slice:3, swim:{ snout:0.5, length:1, lambda:1, amp:0.4, env:[0.01,-0.07,0.16], pect_rest:0.06 },
      proportions:[[0.03,1,1,-0.6],[0,1,1,0]], shoulders:{ rim:0.038, weights:[[0.01,0.02,0.04,0.03],[0.01,0.02,0.04,0.03]] } };
    const geometry = new BufferGeometry();
    for(const [name,size] of /** @type {[string,number][]} */ ([['position',3],['normal',3],['uv',2],['_fin',3],['_piv',3],['_detail',4],['_eye',3]])) geometry.setAttribute(name,new BufferAttribute(new Float32Array(3*size),size));
    geometry.setIndex([0,1,2]);
    const map = ()=>new DataTexture(new Uint8Array(4),1,1), swim = { ...meta.swim, freq:2 };
    for(const motion of [null,new Float32Array(46*3*8)]){
      shaped.length = 0;
      const m = { name:'fish_'+id, geometry, meta, swim, motion, alb:map(), nor:map(), orm:map() };
      realMesh(spec,m,new FishState(spec,specShape(spec),{ spec, k:1, meta, swim, geometry, motion }));
      expect(shaped.length).toBeGreaterThan(motion ? 1 : 0);
      for(const call of shaped) expect(call[0]).toBe(meta);
    }
  });

  it('胸鳍关节跟着动作平移，两侧各算各的，别的部位不写', () => {
    // 躯干一点，左右胸鳍各两点（根、梢）。枢轴为 Blender 轴序：x、-横向、竖直。
    const pos = [0,0,0, 0.2,-0.1,0.1, 0.1,-0.1,0.2, 0.2,-0.1,-0.1, 0.1,-0.1,-0.2];
    const g = new BufferGeometry(), set = (name,v)=>g.setAttribute(name,new BufferAttribute(new Float32Array(v),3));
    set('position',pos); set('_fin',[0,0,0, 4,0,0, 4,1,0, 4,0,0, 4,1,0]);
    set('_piv',[0,0,0, 0.2,-0.1,-0.1, 0.2,-0.1,-0.1, 0.2,0.1,-0.1, 0.2,0.1,-0.1]);
    const data = new Float32Array(2*5*8);
    for(let k=0;k<2;k++) for(let i=0;i<5;i++) for(let c=0;c<3;c++) data[(k*5+i)*8+c] = pos[i*3+c];
    const move = (i,x,y)=>{ data[(5+i)*8] += x; data[(5+i)*8+1] += y; };
    move(1,0.03,0.01); move(2,0.2,0.2); move(3,-0.02,0.04); move(4,0.3,0.3);
    jointShifts(data,g);
    const joint = (k,i)=>[data[(k*5+i)*8+3],data[(k*5+i)*8+7]];
    for(let i=0;i<5;i++) expect(joint(0,i)).toEqual([0,0]);
    expect(joint(1,0)).toEqual([0,0]);
    for(const i of [1,2]){ expect(joint(1,i)[0]).toBeCloseTo(0.03,5); expect(joint(1,i)[1]).toBeCloseTo(0.01,5); }
    for(const i of [3,4]){ expect(joint(1,i)[0]).toBeCloseTo(-0.02,5); expect(joint(1,i)[1]).toBeCloseTo(0.04,5); }
  });
});
