import { describe, expect, it } from 'vitest';
import { BoxGeometry, BufferAttribute, Matrix4, SphereGeometry, Vector3 } from 'three';
import { lipPoint, swallowPoint } from '../desktop/src/fish/pellet-contact.js';
import { attend } from '../desktop/src/fish/attention.js';
import { photoShape } from '../desktop/src/fish/body.js';
import { speciesOf } from '../desktop/src/fish/species.js';
import { createWorld } from '../desktop/src/fish/world.js';

const dt = 1/60;
function aquarium(id, count=1, solids=[]){
  // 头朝局部 +X 的椭球，使用成品物种的速度、体长、水层和休息习性。
  const geometry = new SphereGeometry(0.5,24,16).scale(1,0.30,0.16);
  geometry.setAttribute('_fin', new BufferAttribute(new Float32Array(geometry.attributes.position.count*3),3));
  const swim = { snout:0.5, length:1, freq:3.8, lambda:1.04, amp:0.59, env:[0.013,-0.055,0.155] };
  const spec = { ...speciesOf(id), count, slice:true };
  const world = createWorld([{ spec, geometry, swim, shape:photoShape(geometry,swim), k:spec.L, meta:{ studio:true } }], { ground:()=>0.20, rngSeed:40, solids });
  return { world, ...world.schools[0] };
}

function aim(s,i=0,at=[0,1,0],h=[1,0,0]){
  const {sim,view,spec}=s;
  sim.pos[i].set(...at);
  sim.smv[i].set(...h).normalize();
  sim.vel[i].copy(sim.smv[i]).multiplyScalar(spec.minSpeed);
  sim.yaw[i]=Math.atan2(h[0],h[2]); sim.growth[i]=sim.growthTarget[i]=1;
  sim.gulpCool[i]=0;
  view.orient(sim,i,0);
  view.write(sim,i,view.k);
}

describe('鱼对同一次操作可以有不同选择', () => {
  it('只惊醒贴近敲击处的熊猫鼠，远端保持原先的休息计时', () => {
    const { world, pos, sim } = aquarium('panda',2);
    pos[0].set(-1.85,0.27,0.63);
    pos[1].set(1.85,0.27,-0.45);
    for(const state of sim.rest) Object.assign(state,{ on:1, dur:2, t:5 });
    world.startle(new Vector3(-1.85,0.27,0.865));
    expect(sim.rest[0].on).toBe(0);
    expect(sim.rest[1]).toMatchObject({ on:1, dur:2, t:5 });
  });

  it('远处敲击不能使本来没有反应的鱼全程加速或失去滑行', () => {
    const replay = tap=>{
      const { world, view, pos } = aquarium('cardinal');
      const far = pos[0].x<0 ? 2.26 : -2.26;
      if(tap) world.startle(new Vector3(far,1,0.86));
      for(let i=1;i<=36;i++) world.step(dt,i*dt,{ fear:tap ? 1-i*dt/2.4 : 0 });
      return Array.from(view.inst);
    };
    expect(replay(true)).toEqual(replay(false));
  });

  it('同一群五尾宝莲灯与光等距，胆小的退、谨慎的看、大胆的靠近',()=>{
    const s = aquarium('cardinal',5);
    const light = { p:new Vector3(0,1,0), on:true, k:1, range:1.25 };
    for(let i=0;i<5;i++){
      const t = i*2*Math.PI/5, c = Math.cos(t), d = Math.sin(t);
      aim(s,i,[-0.25*c,1,-0.25*d],[c,0,d]);
    }
    for(let f=1;f<=20;f++) s.world.step(dt,dt*f,{lure:light});
    const paths = s.view.attention.map((a,i)=>({ mode:a.light, d:s.pos[i].distanceTo(light.p) }));
    expect(paths.find(p=>p.mode===-1).d).toBeGreaterThan(0.28);
    expect(paths.find(p=>p.mode===1).d).toBeGreaterThan(0.20);
    expect(paths.find(p=>p.mode===2).d).toBeLessThan(0.20);
  });

  it('熊猫鼠等沉底片落到活动层才开始观察，随后再追',()=>{
    const s = aquarium('panda');
    aim(s,0,[0,0.32,0]);
    const wafer = { p:new Vector3(0.48,1,0), bottom:true, age:0, r:0.006, eaten:false };
    const env = { pellets:[wafer] };
    for(let f=1;f<=66;f++) s.world.step(dt,dt*f,env);
    expect(s.view.attention[0].target).toBeNull();
    wafer.p.y = 0.34;
    s.world.step(dt,67*dt,env);
    expect(s.view.attention[0].target).toBe(wafer.p);
    expect(s.view.attention[0].prey).toBeNull();
    expect(s.sim.gulpCool[0]).toBeGreaterThan(0);
    for(let f=68;f<=111;f++) s.world.step(dt,dt*f,env);
    expect(s.view.attention[0].prey).toBe(wafer);
  });

  it('已关闭的光点即使还有淡出亮度，也不再吸引鱼或产生咬光反馈', () => {
    const replay = withLight=>{
      const { world, pos, view } = aquarium('guppy');
      let bites = 0;
      const lure = { p:pos[0].clone().add(new Vector3(0.14,0.03,0)), k:0.8, on:false, range:1.25, nibble:()=>bites++ };
      for(let i=1;i<=18;i++) world.step(dt,i*dt,withLight ? { lure } : {});
      return { pose:Array.from(view.inst), bites };
    };
    expect(replay(true)).toEqual(replay(false));
  });
});

describe('交互时的身体和鳍', () => {
  it.each(['gold','guppy','koi','tanichthys','ranchu','angelfish','clown'])('%s 先看再追，减速到吻端碰到饵，吞咽后自然合口',id=>{
    const s = aquarium(id), { world, view, spec, sim } = s;
    aim(s);
    const pel = { p:new Vector3(2*spec.L,1,0), r:0.004, eaten:false };
    const env = { pellets:[pel], feeder:{ consume(p){ p.eaten = true; return true; } } };
    let peak = 0, closed = 0, spread = 0;
    for(let f=1;f<=360;f++){
      world.step(dt,f*dt,env);
      if(f===5){
        expect(view.focus[3]).toBeGreaterThan(0.7);
        expect(view.focus[0]).toBeGreaterThan(0.8);
        expect(sim.gulpCool[0]).toBeGreaterThan(0);
      }
      if(pel.eaten) break;
      if(sim.vel[0].length()>peak){ peak = sim.vel[0].length(); closed = view.inst[11]; }
      if(view.jaw[0]>0.1) spread = Math.max(spread,view.inst[11]);
    }
    const mouth = view.mouth(sim,0,sim.smv[0],new Vector3());
    expect(pel.eaten).toBe(true);
    // 任何物种吞下的颗粒都沿口腔局部坐标移动，转身后不会停在水里缩小。
    const contact = pel.p.clone();
    swallowPoint(pel.mouth,0,pel.r,contact);
    expect(contact.distanceTo(pel.p)).toBeLessThan(1e-5);
    expect(mouth.distanceTo(pel.p)-pel.r).toBeLessThanOrEqual(0.02001*spec.L);
    expect(sim.vel[0].length()).toBeLessThan(0.72*peak);
    expect(spread).toBeGreaterThan(closed);
    expect(view.jaw[0]).toBeGreaterThan(0.97);
    for(let f=1;f<=24;f++) world.step(dt,6+f*dt,{});
    expect(view.jaw[0]).toBeLessThan(0.04);
  });

  it('从加权的下唇量口位，向前伸的口须不能抢走吻端',()=>{
    const geometry = { attributes:{
      position:new BufferAttribute(new Float32Array([.525,-.061,0, .499,-.021,.01, .499,-.023,-.01, .48,-.055,0]),3),
      _fin:new BufferAttribute(new Float32Array(12),3),
      _detail:new BufferAttribute(new Float32Array([0,0,0,0, 0,0,0,.9, 0,0,0,.9, 0,0,0,.6]),4),
    } };
    const lip = lipPoint(geometry,{ length:1,snout:.5 });
    expect(lip.x).toBeCloseTo(.499,5);
    expect(lip.y).toBeCloseTo(-.022,5);
  });

  it('熊猫鼠在沉底片前收住，吸流能抵消沉速，不在须前反复空咬',()=>{
    const s = aquarium('panda'), { view, sim, spec } = s;
    aim(s,0,[.9,.47,.58],[0,-.42,.9]);
    const nose = view.mouth(sim,0,sim.smv[0],new Vector3());
    const pel = {p:nose.clone().addScaledVector(sim.smv[0],.07*spec.L),r:.0026,bottom:true,v:new Vector3(0,-.34,0),eaten:false};
    const ctx = {sleep:0,fear:0,appetite:1,pellets:[pel],feeder:{consume(p){ p.eaten=true; return true; }}};
    for(let f=0;f<30 && !pel.eaten;f++){
      pel.v.y += (-.34-pel.v.y)*dt*2.2;
      pel.p.addScaledVector(pel.v,dt);
      view.feed(s,ctx,dt);
    }
    expect(pel.eaten).toBe(true);
    expect(pel.p.distanceTo(nose)).toBeLessThanOrEqual(pel.r+.02*spec.L);
  });

  it('兰寿能接住低头前方仍在下沉的食物',()=>{
    const s = aquarium('ranchu'), { world, view, spec, sim } = s;
    aim(s);
    const pel = { p:new Vector3(spec.L,0.88,0.01), v:new Vector3(0,-0.10,0), r:0.002, eaten:false };
    for(let f=1;f<=144 && !pel.eaten;f++){
      pel.p.addScaledVector(pel.v,dt);
      world.step(dt,f*dt,{ pellets:[pel],feeder:{ consume(p){ p.eaten = true; return true; } } });
    }
    expect(pel.eaten).toBe(true);
    expect(view.mouth(sim,0,sim.smv[0],new Vector3()).distanceTo(pel.p)).toBeLessThan(pel.r+0.02001*spec.L);
  });

  it('敲击后向远离落点的方向错身，不在一帧内折返',()=>{
    const s = aquarium('cardinal'), { world, view, spec, sim } = s;
    aim(s);
    const tap = new Vector3(0,1,0.28), prev = sim.vel[0].clone();
    world.startle(tap);
    let change = 0, bend = 0;
    for(let f=1;f<=28;f++){
      world.step(dt,f*dt,{ fear:1-f/144 });
      change = Math.max(change,prev.distanceTo(sim.vel[0])/spec.maxSpeed);
      bend = Math.max(bend,Math.abs(view.inst[10]));
      prev.copy(sim.vel[0]);
    }
    expect(sim.pos[0].z).toBeLessThan(-spec.L*0.5);
    expect(bend).toBeGreaterThan(0.6);
    expect(change).toBeLessThan(0.61);
  });

  it('锦鲤正在蓄力时又敲远端，不把第一次的退避方向改到远处',()=>{
    const s = aquarium('koi');
    aim(s);
    s.world.startle(new Vector3(0,1,0.22));
    for(let f=1;f<=35;f++){
      if(f===5) s.world.startle(new Vector3(-2.2,1,-0.7));
      s.world.step(dt,dt*f,{fear:1-(f-1)/144});
    }
    expect(s.pos[0].z).toBeLessThan(-0.2*s.spec.L);
  });

  it('惊逃时擦过饵粒也不抢食，恢复后重新观察',()=>{
    const s = aquarium('guppy');
    aim(s);
    const { view, sim } = s, pellet = { p:new Vector3(), r:0.009, eaten:false };
    const input = { pellets:[pellet], feeder:{ consume(p){ p.eaten = true; return true; } } };
    view.flee[0] = 0.36;
    view.mouth(sim,0,sim.smv[0],pellet.p);
    s.world.step(dt,dt,input);
    expect(pellet.eaten).toBe(false);
    expect(view.attention[0].watchingFood).toBe(false);
    view.flee[0] = 1.6;
    pellet.p.copy(sim.pos[0]).addScaledVector(sim.smv[0],s.spec.L);
    s.world.step(dt,2*dt,input);
    expect(view.attention[0].watchingFood).toBe(true);
    expect(sim.gulpCool[0]).toBeGreaterThan(0);
  });

  it('已入睡的鱼不会一面休息一面追食，醒来仍先观察',()=>{
    const s = aquarium('guppy');
    aim(s);
    const pellet = { p:new Vector3(0.36,1,0), r:0.004 };
    for(let f=1;f<=24;f++) s.world.step(dt,f*dt,{sleep:1,pellets:[pellet]});
    expect(s.view.attention[0].prey).toBeNull();
    expect(s.view.focus[3]).toBe(0);
    s.world.step(dt,25*dt,{sleep:0,pellets:[pellet]});
    expect(s.sim.gulpCool[0]).toBeGreaterThan(0);
    expect(s.view.focus[3]).toBeGreaterThan(0);
  });

  it('琉金先观察光点再靠近，轻啄只在嘴边触发一次',()=>{
    const s = aquarium('gold'), { world, view, spec, sim } = s;
    aim(s);
    let bites = 0;
    const lure = { p:new Vector3(1.6*spec.L,1,0), radius:0.015, k:1, on:true, range:1.25, nibble:()=>bites++ };
    for(let f=1;f<=240;f++){
      world.step(dt,f*dt,{ lure });
      if(f===5) expect(view.attention[0].light).toBe(1);
      if(f===24) expect(view.attention[0].light).toBe(2);
      if(bites) break;
    }
    const mouth = view.mouth(sim,0,sim.smv[0],new Vector3());
    expect(mouth.distanceTo(lure.p)).toBeLessThan(lure.radius+spec.L*0.02);
    expect(view.jaw[0]).toBeGreaterThan(0.7);
    expect(view.jaw[1]).toBeGreaterThan(0.4);
    for(let f=1;f<=42;f++) world.step(dt,4+f*dt,{ lure });
    expect(bites).toBe(1);
  });
});

describe('青麒麟在礁石上方悬停与啄食',()=>{
  // 同一处水层，岩台在下、竖墙在旁、遮顶在上。只改变可觅食的表面，保留真实距离场。
  const shelf = {geometry:new BoxGeometry(0.52,0.08,0.30), matrix:new Matrix4().makeTranslation(0,0.51,0)};
  const wall = {geometry:new BoxGeometry(0.52,0.42,0.08), matrix:new Matrix4().makeTranslation(0,0.60,-0.083)};
  const roof = {...shelf,matrix:new Matrix4().makeTranslation(0,0.69,0)};

  function watch(solids, active=true){
    const s = aquarium('mandarin',1,solids);
    const {sim,view} = s;
    aim(s,0,[0,0.60,0]);
    sim.vel[0].set(0,0,0);
    sim.spd[0]=0;
    let open=0,down=0;
    const axis = new Vector3();
    for(let f=0;f<360;f++){
      const time=dt*f;
      attend(view,sim,0,dt,{ time, sleep:0, fear:0, pellets:[] },active,null);
      view.orient(sim,0,time,dt);
      view.write(sim,0,view.k,dt);
      open=Math.max(open,view.jaw[0]);
      down=Math.min(down,view.facing(sim,0,axis).y);
    }
    return {open,down};
  }

  it('砂面在很远的下方，吻端下有岩台时也会低头张嘴',()=>{
    const {open,down}=watch([shelf]);
    expect(open).toBeGreaterThan(0.2);
    expect(down).toBeLessThan(-0.08);
  });

  it('不往窄缝里扎，给两边的胸鳍留转身高度，吻端悬空时不啄食',()=>{
    const gap = [-1,1].map(sign=>({
      geometry:new BoxGeometry(0.52,0.08,0.055),
      matrix:new Matrix4().makeTranslation(0,0.51,sign*0.08),
    }));
    const s = aquarium('mandarin',1,gap);
    aim(s,0,[0,0.60,0]);
    attend(s.view,s.sim,0,dt,{time:0,sleep:0,fear:0,pellets:[]},true,null);
    expect(s.view.attention[0].bed).toBeGreaterThan(0.50);
    expect(watch(gap)).toEqual({open:0,down:0});
  });

  it('在岩台停留过久会换点，受惊时立即停止，休息时不催促离开',()=>{
    const s = aquarium('mandarin',1,[shelf]);
    const {view,sim,spec} = s;
    aim(s,0,[0,0.60,0]);
    const a = view.attention[0];
    const step = (f,fear=0,sleep=0)=>attend(view,sim,0,dt,{time:f*dt,fear,sleep,pellets:[]},true,null);
    let f=0;
    while(!a.travel && f<540) step(f++);
    expect(a.travel).toBeGreaterThan(0);
    expect(view.dest[0].distanceTo(sim.pos[0])).toBeGreaterThan(spec.L);
    step(f++,1);
    expect(a.travel).toBe(0);
    for(let j=0;j<540;j++) step(f++,0,1);
    expect(a.travel).toBe(0);
    step(f++);
    expect(a.travel).toBe(0);
  });

  it('旁边的墙、头上的岩顶和悬空的位置都不能引发低头啄食',()=>{
    for(const solids of [[wall],[roof],[]]) expect(watch(solids)).toEqual({open:0,down:0});
    expect(watch([shelf],false)).toEqual({open:0,down:0});
  });
});

describe('桌面版各物种急转与恢复',()=>{
  const residents = [
    'cardinal','rummy','harlequin','tanichthys','bitterling','guppy',
    'pearl','panda','angelfish','gold','ranchu','koi',
    'ytang','btang','chromis','mandarin','clown',
  ];
  it.each(residents)('%s 近处弯身、收鳍、远离敲击，随后解除警觉',id=>{
    const s = aquarium(id), { world,view,spec,sim } = s;
    aim(s,0,[0,spec.hug==null ? 1 : 0.30,0]);
    world.startle(sim.pos[0].clone().add(new Vector3(0,0,0.24)));
    let peak = 0, folded = 1;
    for(let f=1;f<=185;f++){
      world.step(dt,f*dt,{fear:Math.max(0,1-f/144)});
      if(f<=45){
        peak = Math.max(peak,Math.abs(view.inst[10]));
        if(f>=9) folded = Math.min(folded,view.inst[11]);
      }
      if(f===45) expect(sim.pos[0].z).toBeLessThan(-0.2*spec.L);
    }
    expect(peak).toBeGreaterThan(0.45);
    expect(folded).toBeLessThan(0.26);
    expect(view.tap).toBeNull();
    expect(view.focus[3]).toBeLessThan(0.03);
    expect(view.inst.every(Number.isFinite)).toBe(true);
  });
});
