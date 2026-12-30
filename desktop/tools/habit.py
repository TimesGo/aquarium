"""鱼的习性量数，只跑模拟不画：python -X utf8 tools/habit.py [cruise|feed|forage] [--scenes classic,ashy] [--sec 60] [--seeds 3] [--n 24]
cruise  平常巡游，逐种报：
  离底   鱼心到底床的高度 ÷ 体高：中位、九成位；贴底 = 低于 1.5 倍体高的时间占比（只有底栖鱼有意义）
  间距   同种最近一条的距离 ÷ 全长：中位、一成位；叠影 = 正面看去身体挡住同伴一半以上的时间占比
  速度   全长每秒：中位、九五位；停 = 慢于 0.15 的时间占比
  转向   水平转角速度（度/秒）九五位；每条每分钟转过 90° 以上的次数；仰俯 = 身轴仰俯角九五位（度）
  摇头   一秒内左摆右摆各 8° 以上就反向，每条每分钟几次：开阔处 / 贴边处（离活动边界半个缸深以内）；贴边 = 在边上的时间占比
  急     转向加速度（度/秒²）九五位，同样分开阔处 / 贴边处。生硬的转向这里最高
  鳍     胸鳍划幅中位；巡游与减速时鳍面张开程度的中位
forage  底栖鱼从开场逐帧测距，分 10 秒窗口记录贴砂、贴近景物、活动跨度（体长）、俯仰角和自然开口。距离场是保守下界，开口不是吞食计数。
feed    往缸面撒一撮食，报吃掉几粒、沉底片几片、5 秒和 10 秒剩多少，各种鱼吃了几口、抢食时仰俯角九五位
每个种子换一次撒食位置。数是排查线索，好不好看以录像为准（fishclip.py）"""
import argparse
import sys
from types import SimpleNamespace
from playwright.sync_api import sync_playwright
from driver import Run, write
from live import browser
from slot import hold

SCENES = 'classic,planted,reef,iwagumi,donha,yururi,ashy,pond,garden'
HEAD = """const d=__dt, S=d.fish.schools, dt=1/60, env=()=>({ pellets:d.feed.pellets, feeder:d.feed }); let t=d.clock.t;
  const step=()=>{ t+=dt; d.feed.update(dt,t); d.fish.update(dt,t,env()); d.feed.sync(); };
  const tilt=(B,o)=>Math.abs(Math.asin(Math.max(-1,Math.min(1,2*(B[o+4]*B[o+5]+B[o+6]*B[o+7])))))*57.3;
  const at=(v,q)=>{ if(!v.length) return 0; v.sort((a,b)=>a-b); return v[Math.min(v.length-1,Math.floor(v.length*q))]; };"""
CRUISE = "([sec,warm])=>{" + HEAD + """
  for(let f=0;f<warm*60;f++) step();
  const R=S.map(()=>({ gap:[], low:0, near:[], hide:0, v:[], still:0, yaw:[], turns:0, tilt:[], flap:[], open:[], brake:[], n:0, shake:[0,0], time:[0,0], jerk:[[],[]] })), was=S.map(s=>({ yaw:s.sim.yaw.slice(), v:new Float32Array(s.spec.count), rate:new Float32Array(s.spec.count), far:new Float32Array(s.spec.count), sign:new Int8Array(s.spec.count), at:new Float32Array(s.spec.count).fill(-9), ang:new Float32Array(s.spec.count) })), sum=S.map(s=>new Float32Array(s.spec.count));
  for(let f=0;f<sec*60;f++){ step(); S.forEach((s,k)=>{ const r=R[k], w=was[k], sim=s.sim, B=s.view.inst, L0=s.spec.L;
    for(let i=0;i<s.spec.count;i++){ const g=sim.growth[i], L=L0*g, p=sim.pos[i], dy=((sim.yaw[i]-w.yaw[i]+9.42478)%6.28319-3.14159); w.yaw[i]=sim.yaw[i];
      // 转过 90°：把同向的转角累加，反向或停下就清零
      const a=sum[k]; a[i]=a[i]*dy<0 || Math.abs(dy)<0.0015 ? 0 : a[i]+dy; if(Math.abs(a[i])>1.571){ r.turns++; a[i]=0; }
      // 摇头：记走向的极值，回摆超过 8° 算一次反向；两次反向隔不到一秒才计数。jerk 用 0.1 秒窗口的角速度差
      const lim=s.view.lim ?? sim.lim, side=Math.min(lim.x-Math.abs(p.x),(lim.z-Math.abs(p.z))*2)<0.45 ? 1 : 0; r.time[side]++; w.ang[i]+=dy; const back=w.ang[i]-w.far[i];
      if(w.sign[i]*back>0 || !w.sign[i]){ w.far[i]=w.ang[i]; w.sign[i]||=Math.sign(back); } else if(Math.abs(back)>0.14){ if(f-w.at[i]<60) r.shake[side]++; w.at[i]=f; w.sign[i]=Math.sign(back); w.far[i]=w.ang[i]; }
      if(f%6===0){ const q=sim.yawRate[i]; r.jerk[side].push(Math.abs(q-w.rate[i])*573); w.rate[i]=q; }
      if(f%6) continue; const o=i*32, v=sim.vel[i].length()/L, h=(p.y-s.view.space.ground(p.x,p.z))/(s.spec.H*g); r.n++;
      r.gap.push(h); if(h<1.5) r.low++; r.v.push(v); if(v<0.15) r.still++; r.yaw.push(Math.abs(dy/dt)*57.3); r.tilt.push(tilt(B,o)); r.flap.push(B[o+13]); (v<w.v[i]-0.05 ? r.brake : r.open).push(B[o+11]); w.v[i]=v;
      let m=9, hid=false; const fx=1-2*(B[o+5]**2+B[o+6]**2); for(let j=0;j<s.spec.count;j++) if(j!==i){ const q=sim.pos[j], e=p.distanceTo(q); if(e<m) m=e; hid ||= Math.abs(p.x-q.x)<L*0.5*Math.max(0.3,Math.abs(fx)) && Math.abs(p.y-q.y)<s.spec.H*0.5; } r.near.push(m/L); if(hid) r.hide++; } }); }
  return S.map((s,k)=>{ const r=R[k], n=r.n||1, x=(v,q,c=2)=>+at(v,q).toFixed(c); return { id:s.spec.id, gap:[x(r.gap,.5),x(r.gap,.9)], low:r.low/n, near:[x(r.near,.5),x(r.near,.1)], hide:r.hide/n, v:[x(r.v,.5),x(r.v,.95)], still:r.still/n, yaw:x(r.yaw,.95,0), shake:r.shake.map((c,j)=>+(c/Math.max(1,r.time[j])*3600).toFixed(1)), side:r.time[1]/(r.time[0]+r.time[1]), jerk:r.jerk.map(v=>x(v,.95,0)), turns:r.turns/s.spec.count/sec*60, tilt:x(r.tilt,.95,0), flap:x(r.flap,.5), open:[x(r.open,.5),x(r.brake,.5)] }; }); }"""
FEED = "async ([n,seed,x,z,sec,contact])=>{" + HEAD + """ const out={ bites:{}, tilt:{}, left:[], through:{} };
  // 单独量没有入口的颗粒。旧版只有两种鱼参与碰撞，测量时也要给其余鱼建同一份侧影。
  const check=contact && await import('/src/fish/pellet-contact.js');
  const hulls=contact && S.map(s=>{
    const m=d.fishes.find(f=>f.name==='fish_'+s.spec.model);
    return check.fitHull(m.geometry,m.meta.swim);
  });
  for(let f=0;f<240;f++) step();
  const hug=S.filter(s=>s.spec.hug!=null && s.spec.id!=='mandarin').length; d.feed.drop(x,z,{ n, seed, wafers:hug ? 6 : 0 });
  const all=d.feed.pellets.slice(), last=S.map(s=>Array.from(s.sim.biteT)), pit=S.map(()=>[]);
  for(let f=0;f<sec*60;f++){ step(); S.forEach((s,k)=>{ for(let i=0;i<s.spec.count;i++){ const b=s.sim.biteT[i]; if(b>last[k][i]+1e-6) out.bites[s.spec.id]=(out.bites[s.spec.id]??0)+1; last[k][i]=b; if(f<600) pit[k].push(tilt(s.view.inst,i*32)); } });
    if(contact) S.forEach(({spec,view},k)=>{
      for(const p of all) if(!p.eaten) for(let i=0;i<spec.count;i++){
        const depth=check.pelletDepth(hulls[k],view.inst,i*32,p);
        if(depth<=1e-4) continue;
        const record=out.through[spec.id]??={hits:0,max:0};
        record.hits++;
        if(record.max<depth) Object.assign(record,{max:depth,frame:f,fish:i,pellet:all.indexOf(p)});
      }
    });
    if(f%60===59) out.left.push(all.filter(q=>!q.bottom && !q.eaten).length); }
  S.forEach((s,k)=>{ out.tilt[s.spec.id]=+at(pit[k],.95).toFixed(0); }); out.total=all.filter(q=>!q.bottom).length; out.eaten=all.filter(q=>!q.bottom && q.eaten).length; out.wafer=all.filter(q=>q.bottom && q.eaten).length; return out; }"""


# 用真实的帧循环和模型，只停掉画图。鱼心到砂面与硬景分开记，距离场为保守下界。
FORAGE = """sec=>{
  const d=__dt, schools=d.fish.schools.filter(s=>s.spec.bottomRest);
  const fish=schools.flatMap(s=>Array.from({length:s.spec.count},(_,i)=>({s,i,windows:[],pecks:[]})));
  const render=d.pipe.render;
  try {
    d.pipe.render=()=>{};
    for(let f=0;f<sec*60;f++){
      d.frame(1/60);
      for(const row of fish){
        const {s,i,windows,pecks}=row,{view:v,sim,spec}=s,{field,ground}=v.space;
        const p=sim.pos[i], L=spec.L*sim.growth[i], H=spec.H*sim.growth[i];
        const bed=(p.y-ground(p.x,p.z))/H, rock=field.dist(p.x,p.y,p.z)/H;
        const face=v.facing(sim,i,p.clone()), mouth=v.mouth(sim,i,face,p.clone());
        const gap=Math.min(mouth.y-ground(mouth.x,mouth.z),field.dist(mouth.x,mouth.y,mouth.z))/H;
        if(f%600===0) windows.push({frame:f,n:0,bed:0,rock:0,near:0,rest:0,held:0,low:p.clone(),high:p.clone(),
          pitch:[],mouth:[],path:0,span:0,pecks:0});
        const w=windows.at(-1); w.n++;
        w.bed+=bed<=1.5; w.rock+=rock<=1.5; w.near+=Math.min(bed,rock)<=1.5;
        w.rest+=sim.still[i]; w.held+=v.press[i]>.1;
        w.low.min(p); w.high.max(p); w.span=w.high.distanceTo(w.low)/L;
        w.path+=row.p ? row.p.distanceTo(p)/L : 0; row.p=p.clone();
        w.pitch.push(Math.asin(Math.max(-1,Math.min(face.y,1)))*180/Math.PI); w.mouth.push(gap);
        // 真正休息时胸鳍仍有相位变化。连续完全相同的姿态单独报告。
        const B=v.inst, base=i*32;
        row.same=row.last?.every((u,k)=>u===B[base+k]) ? row.same+1 : 0;
        row.rigid=row.last?.every((u,k)=>k>10 || u===B[base+k]) ? row.rigid+1 : 0;
        w.rigid=Math.max(w.rigid??0,row.rigid);
        if(!row.last) row.last=new Float32Array(16);
        row.last.set(B.subarray(base,base+16));
        w.frozen=Math.max(w.frozen??0,row.same);
        w.back=Math.max(w.back??0,v.stuck[i]);
        const jaw=v.jaw?.[4*i]??0;
        if(jaw>.06 && !row.open){ row.open={frame:f,peak:0,gap}; pecks.push(row.open); w.pecks++; }
        if(row.open && jaw>row.open.peak) Object.assign(row.open,{frame:f,peak:jaw,gap,rest:sim.still[i],pos:p.toArray()});
        if(jaw<=.02) row.open=null;
      }
    }
  } finally {d.pipe.render=render}
  const stats=a=>{a.sort((u,v)=>u-v);return [.05,.5,.95].map(q=>a[Math.floor(a.length*q)])};
  return fish.map(({s,i,windows,pecks})=>({id:s.spec.id,i,pecks,
    windows:windows.map(w=>({...w,pitch:stats(w.pitch),mouth:stats(w.mouth)}))}));
}"""


def forage(r,scene,sec):
    rows = r.ev(FORAGE,sec)
    write(r.out/'forage.json',rows)
    for fish in rows:
        windows = fish['windows']
        ratio = lambda k:sum(w[k] for w in windows)/sum(w['n'] for w in windows)
        print(f"{scene} {fish['id']} #{fish['i']} 近面 {ratio('near'):.1%} 近砂 {ratio('bed'):.1%} 近景物 {ratio('rock'):.1%} 休息 {ratio('rest'):.1%} 自然开口 {len(fish['pecks'])} 最长定格 {max(w['frozen'] for w in windows)} 身轴 {max(w['rigid'] for w in windows)} 回退 {max(w['back'] for w in windows)} 分窗跨度 {[round(w['span'],2) for w in windows]}",flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('mode', nargs='?', default='cruise', choices=['cruise','feed','forage']); ap.add_argument('--scenes', default=SCENES); ap.add_argument('--port', type=int, default=5195)
    ap.add_argument('--sec', type=int, help='量多少秒，巡游缺省 60，吃食 20'); ap.add_argument('--seeds', type=int, default=3); ap.add_argument('--n', type=int, default=24)
    ap.add_argument('--contact', action='store_true', help='逐帧检查浮料和沉底片是否陷进鱼体，深度沿用碰撞测试的模型单位')
    a = ap.parse_args(); hold()
    for scene in a.scenes.split(','):
        r = Run(SimpleNamespace(out='.tmp/check/habit', scene=scene, port=a.port, size='640x360', query={}), ['habit'])
        with sync_playwright() as p:
            b = browser(p, r, hold.index, False); r.open(b)
            if a.mode=='forage':
                forage(r, scene, a.sec or 60)
            elif a.mode=='cruise':
                for q in r.ev(CRUISE, [a.sec or 60, 8]):
                    print(f"{scene:8}{q['id']:11}离底 {q['gap'][0]:5} {q['gap'][1]:5} 贴底 {q['low']:4.0%}｜间距 {q['near'][0]:4} {q['near'][1]:4} 叠影 {q['hide']:4.0%}｜速度 {q['v'][0]:4} {q['v'][1]:4} 停 {q['still']:4.0%}｜转向 {q['yaw']:4.0f} 掉头 {q['turns']:4.1f}/分 仰俯 {q['tilt']:3.0f}｜摇头 {q['shake'][0]:5} /{q['shake'][1]:5} 贴边 {q['side']:4.0%} 急 {q['jerk'][0]:4.0f} /{q['jerk'][1]:4.0f}｜划幅 {q['flap']} 张鳍 {q['open'][0]}→{q['open'][1]}", flush=True)
            else:
                R = []
                for k in range(a.seeds):
                    # 对照旧版本时，reset() 可能只退回鱼群，留着上轮的饵。此时从新页面起跑。
                    if r.ev('()=>{ __dt.reset(); return __dt.feed.pellets.length }'):
                        r.open(b)
                    x = r.ev(FEED, [a.n, 40+k, [0,-.7,.7][k%3], [0,.2,-.2][k%3], a.sec or 20, a.contact])
                    if a.contact:
                        print(f"{scene} 种子 {40+k} 颗粒穿身 {x['through'] or '无'}", flush=True)
                    if x['total'] != a.n:
                        raise RuntimeError(f"本轮撒 {a.n} 粒，实际有 {x['total']} 粒，不能混入上轮的余粮")
                    R.append(x)
                mean = lambda f: round(sum(map(f,R))/len(R), 1)
                print(f"{scene:8}吃掉 {[x['eaten'] for x in R]}/{a.n} 沉底片 {[x['wafer'] for x in R]} 5秒剩 {[x['left'][min(4,len(x['left'])-1)] for x in R]} 10秒剩 {[x['left'][min(9,len(x['left'])-1)] for x in R]}  "+'  '.join(f"{i} {mean(lambda x:x['bites'].get(i,0))} 口 仰俯 {mean(lambda x:x['tilt'][i])}" for i in R[0]['tilt']), flush=True)
            b.close(not r.errors)
        if r.errors: print('\n'.join(dict.fromkeys(r.errors))[:2000])


if __name__=='__main__':
    sys.exit(main())
