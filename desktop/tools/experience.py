"""检查桌面版的生产构建。每次使用全新 Chrome 配置。截图、交互、诊断与性能分开运行。
python -X utf8 desktop/tools/experience.py <含 desktop 构建的目录> shots|perf|exercise|faults|profile
"""
import argparse
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import statistics
import sys

import psutil
from playwright.sync_api import sync_playwright
from check import serve
from driver import Browser, FLAGS, fingerprint, write
from perf import metrics
import quiet
from slot import hold

UNLOCK = ['--disable-gpu-vsync', '--disable-frame-rate-limit']
# 等到 GPU 完成第一帧。只在首帧插入一次栅栏，帧率测量期不读回。
INIT = """()=>{
  performance.setResourceTimingBufferSize(2000);
  let ready;
  Object.defineProperty(window,'__dtReady',{configurable:true,get:()=>ready,set:v=>{
    ready=v; window.readyMs=performance.now();
    const done=()=>{window.firstMs=performance.now()};
    const d=__dt, draw=d.pipe.render;
    d.pipe.render=function(...a){d.pipe.render=draw; draw.apply(this,a);d.renderer.backend.device.queue.onSubmittedWorkDone().then(done)};
  }});
}"""

SAMPLE = """n=>new Promise(resolve=>{
  const pipe=__dt.pipe, draw=pipe.render, t=[];
  pipe.render=function(...a){
    draw.apply(this,a); t.push(performance.now());
    if(t.length===n+1){pipe.render=draw; resolve(t.slice(1).map((v,i)=>v-t[i]));}
  };
})"""

def private_bytes():
    """仅本次 Playwright 子进程里的 Chrome，Windows 私有提交量，不含独立显存。"""
    sizes = {}
    for p in psutil.Process().children(recursive=True):
        try:
            if p.name().lower()=='chrome.exe':
                sizes[p.pid] = p.memory_info().private
        except psutil.NoSuchProcess:
            pass
    if not sizes:
        raise RuntimeError('没有找到本次测试的 Chrome')
    return sizes


def sample(pg, row):
    pg.wait_for_timeout(5500)  # 开场运镜、缩略图及自动收起完成
    times = pg.evaluate(SAMPLE, 360)
    row.update(frame=metrics(times), fps=1000/statistics.mean(times))
    row['processes'] = [private_bytes() for _ in range(3)]
    row['privateBytes'] = statistics.median(sum(p.values()) for p in row['processes'])
    cdp = pg.context.new_cdp_session(pg)
    cdp.send('HeapProfiler.collectGarbage')
    row['heap'] = cdp.send('Runtime.getHeapUsage')
    row['resources'] = pg.evaluate("""()=>performance.getEntriesByType('resource').map(r=>({
      url:new URL(r.name).pathname, bytes:r.encodedBodySize, start:r.startTime, end:r.responseEnd
    }))""")


def shots(pg, out):
    pg.wait_for_load_state('networkidle')
    def snap(name):
        pg.evaluate('__dt.step(48)')
        pg.wait_for_timeout(650)
        pg.screenshot(path=out/f'{name}.png')
    pg.mouse.move(32,100)
    snap('home')
    pg.get_by_role('button', name='换缸', exact=True).click()
    snap('scenes')
    pg.keyboard.press('Escape')
    pg.get_by_role('button', name='灯光', exact=True).click()
    snap('light')
    pg.keyboard.press('Escape')
    pg.get_by_role('button', name='编辑', exact=True).click()
    snap('edit')


def exercise(pg, row):
    """用真实页面验交互、短屏和反复开合。与计时、定步长取图相互独立。"""
    checks = row['checks'] = {}
    def check(label, ok):
        checks[label] = bool(ok)
        if not ok:
            row['errors'].append(label)
    def escape():
        pg.keyboard.press('Escape')
    def bounds(sel):
        return pg.eval_on_selector_all(sel, """els=>els.filter(e=>e.getClientRects().length).flatMap(e=>{
          const r=e.getBoundingClientRect();
          return r.left<-.5||r.top<-.5||r.right>innerWidth+.5||r.bottom>innerHeight+.5||
              r.width<1||r.height<1?[e.textContent]:[];
        })""")
    def state():
        cdp.send('HeapProfiler.collectGarbage')
        return dict(heap=cdp.send('Runtime.getHeapUsage'), dom=cdp.send('Memory.getDOMCounters'),
                    gpu=pg.evaluate("""()=>({...__dt.renderer.info.memory})"""))
    cdp = pg.context.new_cdp_session(pg)
    pg.wait_for_load_state('networkidle')
    lamp = '天色' if pg.get_by_role('button', name='天色', exact=True).count() else '灯光'       # 自然水域没有灯，按钮叫法不同
    pg.mouse.move(5,10)
    pg.wait_for_timeout(5500)
    check('静置收起', pg.evaluate("!__dt.ui.stage.shown"))
    pg.mouse.move(23,105)
    pg.wait_for_timeout(600)
    sizes = [(480,320),(640,360),(800,450),(1280,720),(1920,1080)]
    for w,h in sizes:
        pg.set_viewport_size(dict(width=w,height=h))
        pg.mouse.move(w//4,h//4)
        pg.wait_for_timeout(400)
        check(f'{w}×{h} 工具栏完整', not bounds('.rail button'))
        more = pg.get_by_role('button', name=lamp, exact=True)
        more.focus()
        pg.keyboard.press('Enter')
        pg.wait_for_timeout(500)
        check(f'{w}×{h} 灯光焦点', pg.evaluate("document.activeElement.closest('.light')!=null"))
        check(f'{w}×{h} 灯光未裁切', not bounds('.light'))
        escape()
        check(f'{w}×{h} 关闭还焦', more.evaluate('el=>document.activeElement===el'))
    check('空闲距离场线程已释放', len(pg.workers)==0)
    def press(name):
        pg.get_by_role('button', name=name, exact=True).click()
    press('换缸')
    check('13 个水景可选', pg.locator('button[data-scene]').count()==13)
    escape()
    press('逗鱼')
    check('逗鱼', pg.evaluate('__dt.lure.on'))
    escape()
    check('结束逗鱼', pg.evaluate('!__dt.lure.on'))
    press('帧率')
    check('帧率面板未裁切', pg.evaluate('__dt.ui.speed.open') and not bounds('.speed'))
    press('60 帧')
    press('显示帧率')
    pg.wait_for_timeout(1600)
    fps = pg.locator('.fps').inner_text()
    check(f'限 60 帧，读数 {fps}', 0 < int(fps.split()[0]) <= 62)
    press('显示帧率')
    press('跟随显示器')
    check('关掉读数、恢复跟随', pg.locator('.fps').is_hidden() and pg.evaluate('__dt.ui.speed.cap')==0)
    escape()
    check('收起帧率面板', pg.evaluate('!__dt.ui.speed.open'))
    press('喂食')
    check('喂食', pg.evaluate('__dt.feed.pellets.length>0'))
    day = pg.locator('.rail button[aria-pressed=true]').first.inner_text().strip()   # 白天那一挡每口缸叫法不同：日光、水草、珊瑚
    for name in [*(pg.locator(f'.rail button[data-id={k}]').inner_text().strip() for k in ('dusk','night')), day]:
        press(name)
        check(name, pg.get_by_role('button',name=name,exact=True).get_attribute('aria-pressed')=='true')
    if lamp=='灯光':                                                                            # 自然水域不能编辑
        press('编辑')
        check('进入编辑', pg.evaluate('__dt.ui.editor.on'))
        press('放弃')
        check('退出编辑', pg.evaluate('!__dt.ui.editor.on'))
    # 打开过的面板都预热一次，再看连续操作后存活的对象数。
    row['memory'] = [state()]
    for _ in range(2):
        pg.evaluate("""lamp=>{
          const click=el=>el.click(), esc=()=>window.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}));
          const rail=document.querySelector('.rail');
          for(let i=0;i<50;i++){
            click(rail.querySelector('[aria-label="换缸"]'));esc();
            click(Array.from(rail.querySelectorAll('button')).find(b=>b.textContent===lamp));esc();
          }
        }""", lamp)
        pg.wait_for_timeout(1200)
        row['memory'].append(state())
    check('200 次面板开合后全部收起', pg.evaluate("!__dt.ui.panel.open && document.querySelector('.tanks').hidden"))
    # 独立于上面的事件连击，真正等到面板在不同尺寸完成绘制。
    row['resizes'] = []
    for i,(w,h) in enumerate([(800,450),(1920,1080)]*2):
        press(lamp)
        start = pg.evaluate('__dt.clock.t')
        pg.set_viewport_size(dict(width=w,height=h))
        pg.wait_for_timeout(500)
        visible = pg.evaluate('t=>__dt.ui.panel.open && __dt.clock.t>t', start) and not bounds('.light')
        check(f'开关并重绘面板 {i+1} {w}×{h}', visible)
        escape()
        pg.wait_for_timeout(400)
        row['resizes'].append(state())
    check('开合后没有后台线程', not pg.workers)


def faults(pg, url, row, out):
    """仅向本次测试标签页注入异常，不改磁盘资产或用户配置。"""
    checks = row['checks'] = {}
    pg.add_init_script("""const fault=new URLSearchParams(location.search).get('fault');
      if(fault==='gpu') Object.defineProperty(navigator,'gpu',{value:null});
      if(fault==='first') addEventListener('DOMContentLoaded',()=>{
        const ready=Object.getOwnPropertyDescriptor(window,'__dtReady');
        Object.defineProperty(window,'__dtReady',{...ready,set:v=>{
          ready.set(v);
          if(!v) return;
          const p=__dt.pipe, draw=p.render;
          p.render=()=>{p.render=draw;window.thrown=true;throw Error('首帧绘制失败')};
        }});
      });
      if(fault==='texture' && !sessionStorage.injected){
        sessionStorage.injected='1';
        const get=window.fetch;
        window.fetch=(url,...args)=>String(url).endsWith('/nor.jpg') ?
          Promise.resolve(new Response(null,{status:404})) : get(url,...args);
      }""")
    row['expectedErrors'] = []
    for key, message in [('gpu','不支持 WebGPU'), ('texture','资产缺失')]:
        pg.goto(url+'&fault='+key, wait_until='commit')
        pg.wait_for_function('window.__dtError || window.__dtReady')
        pg.wait_for_timeout(300)
        msg = pg.locator('#msg')
        checks[message] = msg.is_visible() and message in msg.inner_text() and not pg.evaluate('!!window.__dtReady')
        checks[key+' 失败后停止加载提示'] = msg.get_attribute('role')=='alert' and msg.evaluate(
            "el=>getComputedStyle(el,'::before').display==='none'")
        pg.screenshot(path=out/f'{key}.png')
    pg.wait_for_load_state('networkidle')
    with pg.expect_navigation(wait_until='commit'):
        pg.get_by_role('button',name='重新加载').click()
    pg.wait_for_function('window.firstMs || window.__dtError', timeout=120000)
    checks['恢复资产后重试成功'] = pg.evaluate('!!window.__dtReady && !window.__dtError')
    checks.update(pg.evaluate("""async()=>{
      const {renderer:r,pipe,clock,scene,tank,step}=__dt, draw=r.render, result={};
      clock.hold=true;
      for(const [stage,match] of [['阴影',()=>scene.overrideMaterial],['几何',()=>r.getRenderTarget()===pipe.targets.g],
                                 ['光照',()=>r.getRenderTarget()===pipe.targets.lit]]){
        const bg=scene.background, err=Error(stage);
        r.render=function(...a){if(match()) throw err; return draw.apply(this,a)};
        try { pipe.render(clock.t); throw Error('未触发 '+stage); }
        catch(e){ if(e!==err) throw e; }
        finally { r.render=draw; }
        const ok=!r.getMRT()&&!r.getRenderTarget()&&!scene.overrideMaterial&&scene.background===bg&&tank.group.visible&&r.autoClear;
        result[stage+'中断后恢复渲染状态']=ok;
        if(!ok){ // 隔离下一项故障，不让前一次失败污染后续诊断
          r.setMRT(null);r.setRenderTarget(null);scene.overrideMaterial=null;scene.background=bg;tank.group.visible=r.autoClear=true;
        }
      }
      await step(2);
      return result;
    }"""))
    pg.goto(url+'&fault=first', wait_until='commit')
    pg.wait_for_function('window.thrown', timeout=60000)
    pg.wait_for_timeout(600)
    checks['首帧失败显示重试'] = msg.get_attribute('role')=='alert' and '首帧绘制失败' in msg.inner_text() and not pg.evaluate('!!window.__dtReady')
    checks['首帧失败释放设备'] = pg.evaluate("""async()=>Promise.race([
      __dt.renderer.backend.device.lost.then(()=>true),new Promise(r=>setTimeout(()=>r(false),1500))])""")
    pg.screenshot(path=out/'first.png')
    row['errors'].extend(label for label,ok in checks.items() if not ok)


def run(p, a, port, out, size):
    w,h = size
    bench = a.mode=='perf'
    b = Browser(p,w,h,None,UNLOCK if bench else [])
    row = dict(browser=b.version, errors=[], warnings=[], size=size)
    try:
        pg = b.new_page()
        pg.on('pageerror', lambda e:row['errors'].append(str(e)[:500]))
        def console(m):
            if m.type not in ('error','warning'):
                return
            expected = 'expectedErrors' in row and m.text.startswith(('Error: 当前设备不支持 WebGPU','Error: 资产缺失','Error: 首帧绘制失败'))
            row['expectedErrors' if expected else m.type+'s'].append(m.text[:500])
        pg.on('console', console)
        pg.add_init_script(f"({INIT})()")
        if a.mode=='profile':
            cdp = pg.context.new_cdp_session(pg)
            cdp.send('Profiler.enable')
            cdp.send('Profiler.start')
        if a.mode=='shots':
            pg.add_init_script("""let seed=48, uiSeed=48;
              Math.random=()=>document.currentScript?
                ((uiSeed=Math.imul(1664525,uiSeed)+1013904223>>>0)/4294967296):
                ((seed=Math.imul(1664525,seed)+1013904223>>>0)/4294967296);
              let obj;
              Object.defineProperty(window,'__dt',{configurable:true,get:()=>obj,set:v=>{
                obj=v;v.clock.hold=true;queueMicrotask(()=>v.step(1));
              }});""")
        url = f'http://127.0.0.1:{port}/?scene={a.scene}'
        if a.mode=='faults':
            faults(pg,url,row,out)
            return row
        pg.goto(url,wait_until='commit')
        pg.wait_for_function('window.firstMs||window.__dtError', timeout=120000)
        if error := pg.evaluate('window.__dtError'):
            raise RuntimeError(error)
        row.update(pg.evaluate("""()=>({readyMs, firstMs, phases:__dt.load, gpu:__dt.renderer.backend.device.adapterInfo.vendor})"""))
        if bench:
            sample(pg,row)
        elif a.mode=='profile':
            write(out/'startup.cpuprofile',cdp.send('Profiler.stop')['profile'])
            pg.wait_for_timeout(5500)
            cdp.send('Profiler.start')
            pg.wait_for_timeout(3000)
            write(out/'running.cpuprofile',cdp.send('Profiler.stop')['profile'])
            row['processes'] = private_bytes()
            row['processTypes'] = {pid:next((s[7:] for s in psutil.Process(pid).cmdline() if s.startswith('--type=')), 'browser')
                                   for pid in row['processes'] if psutil.pid_exists(pid)}
            row['resources'] = pg.evaluate("performance.getEntriesByType('resource').map(r=>r.toJSON())")
        elif a.mode=='exercise':
            exercise(pg,row)
        else:
            shots(pg,out)
        row['state'] = pg.evaluate("""()=>({scene:__dt.def.id, camera:__dt.camera.position.toArray(),
          fish:__dt.fish.schools.map(s=>s.spec.id), size:[__dt.renderer.domElement.width,__dt.renderer.domElement.height]})""")
        return row
    except Exception as exc:
        row['errors'].append(str(exc)[:500])
        if a.mode in ('exercise','faults') and 'pg' in locals() and not pg.is_closed():
            pg.screenshot(path=out/'failure.png')
        raise
    finally:
        write(out/'sample.json',row)
        b.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('build',type=Path)
    ap.add_argument('mode',choices=['perf','shots','exercise','faults','profile'])
    ap.add_argument('--scene',default='classic')
    ap.add_argument('--size')
    ap.add_argument('--runs',type=int,default=1)
    a = ap.parse_args()
    bench = a.mode in ('perf','profile')
    size = list(map(int,(a.size or ('3840x2160' if bench else '1920x1080')).split('x')))
    root = (a.build/'desktop').resolve()
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')
    home = a.build/f'{a.mode}-{stamp}'
    meta = dict(**fingerprint(), indexSha256=hashlib.sha256((root/'index.html').read_bytes()).hexdigest(),
                flags=FLAGS+(UNLOCK if bench else []), scene=a.scene, size=size, started=stamp, eligible=False)
    home.mkdir()
    print(home,flush=True)
    hold(every=bench)
    if bench:
        meta['before'] = quiet.guard()
        if not meta['before']['quiet']:
            write(home/'run.json',meta)
            print(meta['before']['reasons'])
            return quiet.DIRTY
    port,_ = serve(root)
    errors = []
    try:
        with sync_playwright() as p:
            for i in range(a.runs):
                out = home/str(i+1)
                out.mkdir()
                row = run(p,a,port,out,size)
                errors.extend(row['errors'])
                print(i+1, {k:row[k] for k in ('firstMs','privateBytes','fps','errors','state') if k in row},flush=True)
        if bench:
            meta['after'] = quiet.guard()
            meta['eligible'] = meta['after']['quiet'] and not errors
            if not meta['eligible']:
                print(meta['after']['reasons'])
                return quiet.DIRTY
        return int(bool(errors))
    finally:
        write(home/'run.json',meta)


if __name__=='__main__':
    sys.exit(main())
