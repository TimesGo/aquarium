import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { PerspectiveCamera, Vector3 } from 'three';
import { HD, HW, WY } from '../desktop/src/dims.js';
import { clear, createFollow, settle } from '../desktop/src/follow.js';

describe('跟随镜头的算法', () => {
  it('缓动不过冲，步长不同轨迹相同', () => {
    const run = (n, dt) => { const s = { v:0 }; let g = 1, low = 1; for(let i=0;i<n;i++){ g = settle(g, s, 0.35, dt); low = Math.min(low, g); } return [g, low]; };
    const [a, low] = run(30, 1/30), [b] = run(120, 1/120); expect(low).toBeGreaterThanOrEqual(0); expect(a).toBeCloseTo(b, 6); expect(run(180, 1/60)[0]).toBeLessThan(1e-4);
  });
  it('退到水外的距离：正面、侧面、斜角都在玻璃外；自然水域在水面上', () => {
    for(const a of [0,0.5,1,1.25,-1.25]) for(const x of [-2,0,2]) for(const z of [-0.8,0.8]){
      const u = new Vector3(Math.sin(a),0.05,Math.cos(a)).normalize(), p = new Vector3(x,1,z).addScaledVector(u, clear({ x, y:1, z }, u, false)); expect(p.z>HD+0.2 || Math.abs(p.x)>HW+0.2).toBe(true);
    }
    const u = new Vector3(0,0.56,0.83).normalize(); expect(WY-0.8+u.y*clear({ x:0, y:WY-0.8, z:0 }, u, true)).toBeCloseTo(WY+0.5);
  });
});

describe('跟随一条鱼', () => {
  beforeEach(() => { vi.stubGlobal('matchMedia', () => ({ matches:false })); }); afterEach(() => { vi.unstubAllGlobals(); });
  const rig = () => {
    const camera = new PerspectiveCamera(30, 16/9, 0.05, 40); camera.position.set(0,1.15,9);
    const controls = { target:new Vector3(0,0.8,0), minDistance:0.4, minPolarAngle:0, maxPolarAngle:Math.PI*0.56, enablePan:true, enableRotate:true, enableZoom:true };
    const p = new Vector3(1.2,1,-0.4), school = { spec:{ L:0.2 }, sim:{ pos:[p], growth:[1] } }, aim = { value:0 }, home = vi.fn(), f = createFollow({ def:{}, camera, controls, aim, cut(){}, seen:q=>[q.x,q.y,q.z], onHome:home });
    return { camera, controls, p, aim, home, f, hit:{ school, i:0 }, run:(sec, move=()=>{}) => { for(let i=0;i<sec*60;i++){ move(i/60); f.update(1/60); } } };
  };
  it('推近并跟住游动的鱼，镜头不进水；放手后分毫不差地回去', () => {
    const { camera, controls, p, aim, home, f, hit, run } = rig(), was = camera.position.clone(); f.begin(hit); run(4); expect(controls.target.distanceTo(p)).toBeLessThan(0.01); expect(camera.position.z).toBeGreaterThan(HD+0.2); expect(aim.value).toBeCloseTo(camera.position.distanceTo(p), 2);
    let far = 0; run(10, t=>{ p.set(1.2*Math.cos(t*0.4),1,-0.6*Math.cos(t)); far = Math.max(far, controls.target.distanceTo(p)); }); expect(far).toBeLessThan(0.3); expect(camera.position.z).toBeGreaterThan(HD+0.2);
    f.end(); expect(f.fish).toBe(null); expect(f.away).toBe(true); run(1.3); expect(camera.position.distanceTo(was)).toBe(0); expect(controls.target.toArray()).toEqual([0,0.8,0]); expect(aim.value).toBe(0); expect(home).toHaveBeenCalledOnce();
    expect(controls).toMatchObject({ enablePan:true, enableRotate:true, enableZoom:true, minPolarAngle:0, maxPolarAngle:Math.PI*0.56 });
  });
  it('换一条鱼跟，放手仍回最初的机位；用户滚轮拉远后停在那里', () => {
    const { camera, controls, f, hit, run } = rig(), was = camera.position.clone(); f.begin(hit); run(3); const d = camera.position.distanceTo(controls.target);
    camera.position.sub(controls.target).multiplyScalar(1.5).add(controls.target); run(2); expect(camera.position.distanceTo(controls.target)).toBeCloseTo(d*1.5, 2);
    const other = { school:{ spec:{ L:0.3 }, sim:{ pos:[new Vector3(-1,0.3,0)], growth:[1] } }, i:0 }; f.begin(other); expect(f.is(other)).toBe(true); expect(f.is(hit)).toBe(false); run(2); f.end(); run(1.3); expect(camera.position.distanceTo(was)).toBe(0);
  });
});
