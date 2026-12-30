"""跟随一条鱼：python tools/follow.py [证据目录] [--scene planted] [--fish angelfish] [--seconds 12] [--w 3840 --h 2160]。在正式页面里点鱼、按卡片上的“跟随”，逐帧记鱼在画面里的位置和镜头，再走一遍转视角、缩放、喂食、灯光面板、Esc"""
import sys
sys.dont_write_bytecode = True
from urllib.parse import urlencode
from playwright.sync_api import sync_playwright
from driver import Browser, parser, write
from slot import hold
from pathlib import Path

# 找一条点得到的：点它看上去的位置，认出来的就是它
SPOT = """id=>{const {play}=__dt.ui;for(const s of __dt.fish.schools)if(s.spec.id===id)for(let i=0;i<s.spec.count;i++){const q=play.project(s.sim.pos[i]);
  if(!q||document.elementFromPoint(...q)!==__dt.renderer.domElement)continue;play.click(...q);const f=play.card.fish,ok=f&&f.school===s&&f.i===i;play.hide();if(ok)return i}return null}"""
AT = "([id,i])=>__dt.ui.play.project(__dt.fish.schools.find(s=>s.spec.id===id).sim.pos[i])"
# 每帧记一行：时刻、鱼偏离画面中心多少（宽、高的比例）、镜头位置、镜头到注视点多远、对焦视距
TAPE = """()=>{const {play}=__dt.ui,{camera:c,controls:o,pipe}=__dt;window.__tape=[];const draw=pipe.render;window.__cut=()=>{pipe.render=draw};
  pipe.render=(...a)=>{const f=play.follow.fish,q=f&&play.project(f.school.sim.pos[f.i]);__tape.push([performance.now(),q?q[0]/innerWidth-.5:null,q?q[1]/innerHeight-.5:null,...c.position.toArray(),c.position.distanceTo(o.target),pipe.aim.value]);draw(...a)}}"""
WET = "([x,y,z])=>{const {HX,HZ,WY}=__dt.dims,open=!!__dt.controls.maxPolarAngle&&__dt.controls.maxPolarAngle<1;return open?y<WY+.1:Math.abs(x)<HX+.05&&z<HZ+.05&&y<WY+.05}"


def main():
    ap = parser(); ap.add_argument('--fish',default='angelfish'); ap.add_argument('--seconds',type=int,default=12); ap.add_argument('--w',type=int,default=1920); ap.add_argument('--h',type=int,default=1080); a = ap.parse_args(); hold(); out = Path(a.out); out.mkdir(parents=True,exist_ok=True); R = {}; errors = []
    with sync_playwright() as p:
        b = Browser(p,a.w,a.h,None); pg = b.new_page(); pg.set_default_timeout(8000); pg.on('pageerror',lambda e: errors.append(str(e))); pg.on('console',lambda m: errors.append(m.text) if m.type=='error' else None)
        pg.goto(f'http://127.0.0.1:{a.port}/?{urlencode(dict(scene=a.scene))}'); pg.wait_for_function('window.__dtReady===true||window.__dtError',timeout=90000); pg.wait_for_timeout(1500)
        tag = f'{a.scene}-{a.fish}'; shot = lambda n: pg.screenshot(path=str(out/f'{tag}-{n}.png')); view = lambda: pg.evaluate('[...__dt.camera.position.toArray(),...__dt.controls.target.toArray()]'); home = view(); near = lambda u, v, e=1e-3: max(abs(x-y) for x, y in zip(u,v))<e
        name = lambda t: pg.get_by_role('button',name=t,exact=True); on = lambda: pg.evaluate('!!__dt.ui.play.follow.fish')
        def card():
            for _ in range(20):
                i = pg.evaluate(SPOT,a.fish)
                if i is not None:
                    pg.wait_for_timeout(300); pg.mouse.click(*pg.evaluate(AT,[a.fish,i]))          # 离探测那次点击太近会算成双击，变成敲玻璃
                    if pg.locator('.card').is_visible(): return
                pg.wait_for_timeout(300)
            raise RuntimeError('没有点得到的'+a.fish)
        card(); pg.wait_for_timeout(700); shot('card'); pg.evaluate(TAPE); name('跟随').click(); R['按下后卡片收起'] = not pg.locator('.card').is_visible(); pg.mouse.move(a.w/2,a.h*.28)
        pg.wait_for_timeout(1200); shot('in'); R['底部写着在跟谁'] = '正在跟随' in (pg.locator('.chase').text_content() or '')
        for i in range(a.seconds//3): pg.wait_for_timeout(3000); shot(f'{i+1}')
        R['几秒后界面都隐去'] = not pg.locator('.chase').is_visible(); tape = pg.evaluate('__tape'); steady = [r for r in tape if r[0]>tape[0][0]+3000]
        gaps = sorted(u[0]-v[0] for v, u in zip(steady,steady[1:])); off = max(max(abs(r[1]),abs(r[2])) for r in steady); step = max(max(abs(u[k]-v[k]) for k in (3,4,5))/max(u[0]-v[0],8)*16.7 for v, u in zip(steady,steady[1:])); R['鱼一直在画面里'] = off<.45; R['镜头不进水'] = not any(pg.evaluate('t=>t.map(r=>('+WET+')(r.slice(3,6)))',tape))
        was = view(); pg.mouse.move(a.w/2,a.h*.28); pg.mouse.down(); pg.mouse.move(a.w*.604,a.h*.28,steps=12); pg.mouse.up(); pg.wait_for_timeout(1200); now = view(); R['还能转视角'] = abs((now[0]-now[3])-(was[0]-was[3]))>.1 and on(); shot('turned')
        far = pg.evaluate('__dt.camera.position.distanceTo(__dt.controls.target)'); [(pg.mouse.wheel(0,200),pg.wait_for_timeout(60)) for _ in range(6)]; pg.wait_for_timeout(900); R['滚轮能拉远并停在那里'] = pg.evaluate('__dt.camera.position.distanceTo(__dt.controls.target)')>far*1.15
        wake = lambda: (pg.mouse.move(a.w*.5,a.h*.3),pg.mouse.move(a.w*.5,a.h*.28),pg.wait_for_timeout(700)); wake(); name('喂食').click(); pg.wait_for_timeout(1500); R['喂食不打断'] = on(); shot('feed')
        wake(); pg.locator('.rail .set button').last.click(); pg.wait_for_timeout(900); shot('panel'); pg.keyboard.press('Escape'); R['Esc 先收面板，镜头还跟着'] = on() and not pg.locator('.light:not(.speed)').is_visible()
        pg.evaluate('__tape.length=0'); pg.keyboard.press('Escape'); pg.wait_for_timeout(600); R['再按 Esc 放手'] = not on(); pg.wait_for_timeout(1500); R['回到原来的机位'] = near(view(),home); R['对焦还给自动'] = pg.evaluate('__dt.pipe.aim.value')==0; shot('home'); R['回程不进水'] = not any(pg.evaluate('t=>t.map(r=>('+WET+')(r.slice(3,6)))',pg.evaluate('__tape')))
        pg.mouse.move(a.w*.47,a.h*.83); pg.wait_for_timeout(300); card(); pg.locator('.card button').focus(); pg.keyboard.press('Enter'); pg.wait_for_timeout(200); R['键盘能按，焦点落到停止'] = on() and pg.evaluate("document.activeElement===document.querySelector('.chase button')")
        pg.keyboard.press('Enter'); pg.wait_for_timeout(2000); R['按停止也回原机位'] = not on() and near(view(),home); R['限位都还原'] = pg.evaluate('(()=>{const o=__dt.controls;return o.enablePan&&o.enableRotate&&o.enableZoom&&(o.maxPolarAngle===.98||o.maxPolarAngle===Math.PI*.56)})()')
        b.close()
    R['没有报错'] = not errors; bad = [k for k,v in R.items() if not v]; write(out/f'{tag}.json',dict(result=R,offset=off,step=step,frames=len(steady),errors=errors,tape=steady)); print(tag,'未过：'+'、'.join(bad) if bad else f'{len(R)} 项全过',f'鱼最多偏离中心 {off:.0%}，镜头每帧最多挪 {step*26:.2f} 厘米，稳定段 {len(steady)} 帧，帧间隔中位 {gaps[len(gaps)//2]:.1f}、P95 {gaps[int(len(gaps)*.95)]:.1f} 毫秒',errors[:3]); return 1 if bad else 0


if __name__=='__main__': sys.exit(main())
