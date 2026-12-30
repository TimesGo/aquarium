"""重做的鱼：原始素材 → public/assets/models/fish_<鱼种>/。 python -X utf8 scripts/fish/build.py [鱼种 …] [--force]
保留独立观赏鱼的原网格，仅更新鳍的横向 UV 和图集：python -X utf8 scripts/fish/build.py --keep-mesh koi gold ranchu guppy
扫描路线：fetch.py（Sketchfab，需令牌，已下载的跳过）→ shape.py、bake.py（Blender）→ compose.py。照片路线：photo.py → compose.py
需要 Blender 5.3（环境变量 BLENDER 可改路径）、Python 3.11+、numpy、Pillow。中间产物在 .tmp/fish/<鱼种>，每种约 1 分钟"""
import argparse, hashlib, importlib, io, json, os, shutil, subprocess, sys, time
from pathlib import Path
from common import HERE, OUT, RAW, TMP, cfg
from tempfile import mkdtemp
from ornamental import COATS, fin_band
from wild import SPECIES as WILD
from specimen_points import sources

BLENDER = os.environ.get('BLENDER', 'blender')

# 有的发行版（如 LibreOffice 自带 Python）sys.executable 指到目录，子进程会起不来
PY = sys.executable if os.path.isfile(sys.executable) else shutil.which('python') or shutil.which('python3')


def run(cmd, what):
    r = subprocess.run(list(map(str, cmd)), capture_output=True, text=True, encoding='utf8', errors='replace')
    if r.returncode: sys.exit(f'{what} 失败\n{(r.stdout+r.stderr)[-3000:]}')
    print(what, (r.stdout.strip().splitlines() or [''])[-1][:200], flush=True)


# 各个体的实拍花纹模块同时列出它需要的原片，下载和时效检查用同一份登记。
MARKS = {'pearl':'pearl', 'mandarin':'mandarin', 'angelfish':'angel_marks', 'panda':'panda', 'bannerfish':'banner'}


def stale(name):
    """产物比脚本和参数旧就重做"""
    d = OUT/f'fish_{name}'; need = [d/f for f in (f'fish_{name}.gltf', f'fish_{name}.bin', 'alb.webp', 'nor.jpg', 'orm.jpg')]
    scripts = ['common.py', 'shape.py', 'bake.py', 'side.py', 'photo.py', 'rays.py', 'compose.py']
    if name in ('koi','gold'): scripts += ['coats.py', 'sources.json']
    if name in MARKS: scripts += [MARKS[name]+'.py', 'coats.py', 'sources.json']
    if name=='koi': scripts += ['koi_side.py']
    scripts += [v['file'] for v in cfg(name).get('photo', {}).get('views', {}).values()]
    return not all(f.exists() for f in need) or min(f.stat().st_mtime for f in need)<max(f.stat().st_mtime for f in [*(HERE/f for f in scripts), HERE/'species'/f'{name}.json'])


def older(outputs, inputs):
    """产物缺失，或比任一输入旧"""
    return not all(f.exists() for f in outputs) or min(f.stat().st_mtime for f in outputs)<max(f.stat().st_mtime for f in inputs)


def rebind_fins(name):
    """原网格每片鳍已从第一根到最后一根排满各自的矩形。只换横向区段，保留所有顶点编号和实拍动作。"""
    import numpy as np
    import motion
    from loft import dorsal_sweep, portrait_profile, proportions
    doc,data,view = motion.mesh(name)
    meta = doc['nodes'][0].get('extras',{})
    if not meta.get('portrait'):
        raise ValueError(f'{name} 仍采用旧版等角度体表，不能只换鳍区段，请去掉 --keep-mesh 完整重建')
    if meta.get('coats')!=COATS[name]:
        raise ValueError(f'{name} 的原模型花色不匹配，请完整重建')
    if (meta.get('proportions')!=proportions(name) or meta.get('shoulders')!=portrait_profile(name)
            or meta.get('dorsalSweep')!=dorsal_sweep(name)):
        raise ValueError(f'{name} 的原模型与当前体形标定不匹配，请去掉 --keep-mesh 完整重建')
    u = view('TEXCOORD_0')[1][:,0]
    part,side = view('_FIN')[1][:,0],view('_PIV')[1][:,1]
    names = ['Dorsal','Gonopodium' if name=='guppy' else 'Anal','Caudal','Pectoral','Pelvic']
    for kind,title in enumerate(names,1):
        if name=='ranchu' and kind==1: continue
        # 左右归属只看静息关节。不能按当前鳍尖坐标分组，否则摆过中线会串色。
        for sign in ((-1,1) if kind>=3 else (0,)):
            mask = (part==kind)&(np.sign(side)==sign) if sign else part==kind
            old = u[mask]
            if not old.size or not np.isfinite(old).all() or np.ptp(old)<=0:
                raise ValueError(f'{name} 的 {title} {sign} 缺失或 UV 退化')
            start,span = fin_band(name,title,sign)
            lo,hi = (32.5+3456*np.array([start,start+span]))/4096
            if max(abs(old.min()-lo),abs(old.max()-hi))>1e-6:
                u[mask] = lo+(hi-lo)*(old-old.min())/np.ptp(old)
    return data


def build_studio(name, force, keep_mesh=False):
    """默认的独立鱼不入 Git，新工作区也要随 assets:fish 生成。"""
    d = OUT/'studio'/f'fish_{name}'
    files = [d/f for f in (f'fish_{name}.gltf', f'fish_{name}.bin', 'alb.webp', 'nor.jpg', 'orm.jpg')]
    mesh = 'clown_studio.py' if name=='clown' else 'tropical_studio.py'
    own = HERE/f'{name}_maps.py'                                  # 有自己的贴图脚本就用自己的，锦鲤、琉金、兰寿共用一份
    maps = own.name if own.exists() else 'ornamental_maps.py'
    # 贴图和网格各算各的时效：网格不读图集内容，小丑鱼只改网格时不必重算约 50 秒的贴图。
    paint = [HERE/f for f in (maps, 'eyemap.py', 'objnoise.py')]
    build = [HERE/f for f in (mesh, 'studio_mesh.py', 'clown_mesh.mjs', 'eyemap.py', 'orbit.py')]
    if name=='clown':
        paint.append(HERE/'orbit.py')                          # 白带边界用它的样条
        build.append(HERE/'specimen_points.py')                # 眼睑和眶孔取同一标点
    if name in COATS:
        from portrait import inputs
        common = [HERE/f for f in ('ornamental.py','loft.py','fins.py','portrait_points.py')]
        paint += common+[HERE/f for f in ('ornamental_maps.py','portrait.py','portrait_face.py','common.py','scales.py','orbit.py')]
        paint += list(inputs(name))
        build += common
    if name in WILD:                                              # 纹理和体形从 Phase 4 底稿转印，先保证底稿在
        old = OUT/f'fish_{name}'
        legacy = [old/f.name for f in files]
        if not all(f.exists() for f in legacy): build_legacy(name,force)
        maps = 'wild_maps.py'
        paint = [HERE/f for f in (maps,'wild.py','eyemap.py')]+legacy
        build.append(HERE/'specimen_points.py')                # 鳍条的分段、神仙鱼两根尾丝与高鳍展开位置
        if name in ('angelfish','pearl'): build.append(HERE/'specimen_form.py')  # 腹鳍中间各排不在 form.json 的首末鳍条内
        build += [HERE/'wild.py',TMP/'build'/name/'form.json']
    if name in WILD or name=='clown':
        # 图集和网格共用标点与鳍条。只有原片变化时，单独更新图集。
        paint += [HERE/f for f in ('specimen_points.py','specimen_form.py','specimen_maps.py','portrait.py','common.py')]
        paint += [HERE/f for f in sources(name)]
    paint.append(HERE/'fin_detail.py')
    rebind = False
    if keep_mesh:
        if not all(p.exists() for p in files[:2]): sys.exit(f'{name} 没有原模型，请先完整重建')
        data = rebind_fins(name)
        # 拷入的旧图集可能比脚本新。网格换区段时始终配套重画，烘焙成功才写回新 UV。
        rebind = files[1].read_bytes()!=data
    # 尾柄量具还要用第一格的躯干坐标，拷贝贴图时漏掉索引也要补齐。
    image_files = files[2:]+([d/'atlas.json'] if name in WILD else [])
    if force or rebind or older(image_files, paint) or name in WILD and not build[-1].exists():
        run([PY, '-X', 'utf8', HERE/maps, *([name] if name in COATS or name in WILD else [])], f'{name} 独立图集')
    if keep_mesh:
        if rebind: files[1].write_bytes(data)
        print(f'{name} 已核对各鳍的图集区段，保留原网格与动作绑定')
        return
    if not force and not older(files[:2], build): return
    home = TMP/'build'/name; home.mkdir(parents=True, exist_ok=True)
    source = Path(mkdtemp(prefix=f'{time.time_ns()}-', dir=home))/f'{name}.blend'
    args = [] if name=='clown' else [name]
    run([BLENDER, '-b', '--factory-startup', '--python-exit-code', '1', '-P', HERE/mesh, '--', *args, source], f'{name} 独立模型')
    import motion
    if motion.matches(name) is False: print(f'注意：{name} 的网格变了，实拍动作已失效，页面会退回程序步态。按新网格重做动作文件，或删掉它', flush=True)
    for old in sorted(home.iterdir())[:-3]: shutil.rmtree(old, ignore_errors=True)       # 同样的脚本能重建出逐字节相同的模型，源文件留最近三份


def build_legacy(n, force):
    """Phase 4 的底稿：素材 → 投影或烘焙 → 合成。页面不用，野生鱼的独立版要从它转印纹理和体形"""
    if not force and not stale(n): print(n, '已是最新'); return
    C = cfg(n)
    raw = RAW/C['photo']['file'] if 'photo' in C else RAW/C['scan']/'raw'
    if n=='koi':
        # 鲤扫描做侧图，五张锦鲤照片只定花色。
        from koi_side import koi_side
        expected = json.loads((HERE/'sources.json').read_text('utf8'))['scans']['carp']['koiSideMd5']
        if not raw.exists() or hashlib.md5(raw.read_bytes()).hexdigest()!=expected:
            run([PY, '-X','utf8', HERE/'fetch.py', 'carp'], '鲤标本')
            buf = io.BytesIO(); koi_side(RAW).save(buf, 'PNG')
            if hashlib.md5(buf.getvalue()).hexdigest()!=expected: sys.exit('锦鲤侧图散列不符')
            raw.parent.mkdir(exist_ok=True, parents=True); raw.write_bytes(buf.getvalue())
    if n in MARKS:
        sources = importlib.import_module(MARKS[n]).SOURCES
        run([PY, '-X', 'utf8', HERE/'fetch.py', *sources], f'{n} 花纹')
    if C.get('coats'):
        run([PY, '-X','utf8', HERE/'fetch.py', *(c['source'] for c in C['coats'] if 'source' in c)], f'{n} 花色')
    # 正侧图和去遮挡躯干图分别校验，缺任一张时从本地原片恢复。
    if not raw.exists() or C.get('photo',{}).get('trunk'):
        run([PY, '-X', 'utf8', HERE/'fetch.py', raw.relative_to(RAW).parts[0]], f'{n} 下载')          # 照片直接下；扫描没有令牌时会报错说明
    if 'photo' in C: run([PY, '-X', 'utf8', HERE/'photo.py', n], f'{n} 照片')
    else:
        for s in ('shape.py', 'bake.py'): run([BLENDER, '-b', '--factory-startup', '--python-exit-code', '1', '-P', HERE/s, '--', n], f'{n} {s}')
    run([PY, '-X', 'utf8', HERE/'compose.py', n], f'{n} 合成')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); ap.add_argument('names', nargs='*'); ap.add_argument('--force', action='store_true')
    ap.add_argument('--keep-mesh',action='store_true',help='只更新观赏鱼贴图和鳍 UV，保留已有的独立网格与动作绑定')
    a = ap.parse_args()
    if a.keep_mesh and (not a.names or any(n not in COATS for n in a.names)):
        ap.error('--keep-mesh 需指定已有独立模型的观赏鱼：'+', '.join(COATS))
    known = {*COATS,*WILD,'clown'}
    if unknown := set(a.names)-known: ap.error('没有这种鱼：'+', '.join(sorted(unknown)))
    for n in a.names or sorted(known): build_studio(n,a.force,a.keep_mesh)


if __name__=='__main__': main()
