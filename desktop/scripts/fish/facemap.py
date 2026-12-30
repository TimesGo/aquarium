"""量头部体表的真实位置：python -X utf8 scripts/fish/facemap.py ranchu gold
吻端的网格绕着嘴收拢，按纵站推算的半宽和背腹高在唇前是错的，贴图噪声会被拉成朝嘴汇聚的褶子。
从成品网格读出每个贴图坐标对应的体表点。用 --write 更新 portrait_face.py。
加 --views 对照正面眼距、俯视体宽与尾幅，--silhouette 对齐吻端、全长和眼线后量侧影。
--base 指向改前的 studio 目录。生成图的量只供造型，不能作实测。"""
import argparse
import json
from pathlib import Path
import numpy as np
from motion import mesh
from loft import latitude, shoulder_lift
from ornamental import COATS, FORM
from portrait_points import PORTRAITS, VIEWS, TAIL_SPAN
from specimen_points import PLATES, LIMITS, keys

ROWS = (0,.004,.0075,.0115,.018,.024,.038,.052,.070,.090,.120,.152,.190,.224,.280,.340)


def profile(name,studio=None):
    """按实际发布的静息顶点量。眼球取虹膜中心，不把角膜隆起算进眼距。"""
    doc,_,view = mesh(name,studio)
    sl = doc['nodes'][0]['extras']['sl']
    p = view('POSITION')[1]
    kind = view('_FIN')[1][:,0]
    body = (kind==0)&(view('TEXCOORD_0')[1][:,1]<752/1024)
    width = np.ptp(p[body,2])
    iris = (kind==6)&(view('_DETAIL')[1][:,3]>=0)&(np.linalg.norm(view('_EYE')[1][:,:2],axis=1)<.1)
    centers = [p[iris&(p[:,2]*sign>0)].mean(0) for sign in (-1,1)]
    result = {'正面眼距/体宽':(centers[1][2]-centers[0][2])/width,'俯视体宽/体长':width/sl}
    if name in ('gold','ranchu'): result['双尾展开宽/体长'] = np.ptp(p[kind==3,2])/sl
    return {key:round(float(value),4) for key,value in result.items()}


def views(name,base=None):
    samples = []
    for k in keys(name) if name in PLATES else ():
        v = PLATES[k]
        length = v['top'][-1][0]-v['top'][0][0]
        samples.append([2*v['front'][2]/LIMITS[k][0],2*max(t[2] for t in v['top'])/length])
    for coat in COATS.get(name,[]):
        key = PORTRAITS[name][coat]['image']
        (left,right,_,_,_,_,width),top = VIEWS[key]
        length = top[-1][0]-top[0][0]
        samples.append([(right-left)/width,(top[3][2]-top[3][1])/length,TAIL_SPAN.get(key,0)/length])
    new = profile(name)
    ref = dict(zip(new,np.median(samples,axis=0).round(4)))
    return {'多视图中位数（造型参考）':ref,**({'改前':profile(name,base)} if base else {}),'改后':new}


def triangles(doc,data):
    """取运行模型的索引，保留眼睑等局部密集三角形。"""
    primitive = doc['meshes'][0]['primitives'][0]
    acc = doc['accessors'][primitive['indices']]
    offset = doc['bufferViews'][acc['bufferView']].get('byteOffset',0)+acc.get('byteOffset',0)
    return np.frombuffer(data,{5123:'<u2',5125:'<u4'}[acc['componentType']],acc['count'],offset).reshape(-1,3)


def silhouette(name,studio=None):
    """从真正导出的三角形截面量侧影。含尾全长归一，不单独拉伸躯干，也不把鳍根当作腹线。"""
    doc,data,view = mesh(name,studio)
    tri = triangles(doc,data)
    kind = view('_FIN')[1][:,0]
    p = view('POSITION')[1]
    body = (kind==0)&(view('_DETAIL')[1][:,2]>.5)
    iris = (kind==6)&(view('_DETAIL')[1][:,3]>=0)&(np.linalg.norm(view('_EYE')[1][:,:2],axis=1)<.1)
    meta = doc['nodes'][0]['extras']
    sl = meta['sl']
    faces = tri[body[tri].all(1)]
    a,b = faces.ravel(),np.roll(faces,1,axis=1).ravel()
    def cut(s):
        hit = (x[a]<=s)&(x[b]>s)
        i,j = a[hit],b[hit]
        z = y[i]+(s-x[i])/(x[j]-x[i])*(y[j]-y[i])
        return (z.min(),z.max()) if z.size else (0,0)
    result = {}
    references = PORTRAITS[name] if name in COATS else {k:PLATES[k] for k in keys(name)}
    for index, (coat,viewdata) in enumerate(references.items()):
        # 同步 portraitV 的静息比例，既不套用摆身和随机胖瘦，也不单独拉伸到参照图的宽高。
        delta,high_scale = meta['proportions'][index][:2] if 'proportions' in meta else (0,1)
        u = p[:,0]-delta*np.minimum((.5-p[:,0])/sl,(.5+p[:,0])/(1-sl))
        nose,tip = u[body].max(),u[kind==3].min()
        length = nose-tip
        h = p[:,1]
        if 'shoulders' in meta:
            h = h+sl*body*shoulder_lift((.5-p[:,0])/sl,h/sl,meta['shoulders'],index)
        x,y = (nose-u)/length,(p[iris,1].mean()-h)*high_scale/length
        axis,high,low = np.asarray(viewdata['outline']).T
        ex,ey = viewdata['eye'][:2]
        tip_x = LIMITS[coat][1] if name in PLATES else max(u for _,_,u,_ in viewdata['fins']['Caudal'])
        full = tip_x-axis[0]
        # 两端分别是活动唇和尾鳍遮住的尾骨。只量有清晰参照的头身区间。
        at = np.linspace(.04,.92,61)*(axis[-1]-axis[0])
        wanted = np.stack([np.interp(at+axis[0],axis,line)-ey for line in (high,low)],axis=-1)/full
        actual = np.array([cut(t/full) for t in at])
        delta = abs(actual-wanted)
        result[coat] = {key:round(float(val)*100,3) for key,val in (
            ('背腹线平均偏差',delta.mean()),('背腹线P95',np.percentile(delta,95)),
            ('眼位偏差',abs(x[iris].mean()-(ex-axis[0])/full)),
            ('尾柄位置偏差',abs(x[body].max()-(axis[-1]-axis[0])/full)))}
    return result


def face(name):
    doc,_,view = mesh(name)
    if not doc['nodes'][0]['extras'].get('portrait'):
        raise ValueError(f'{name} 请先导出按侧面放样的新网格')
    P,U = view('POSITION')[1],view('TEXCOORD_0')[1]
    sl = 1/FORM[name][0]
    s,v = (U[:,0]*2048-24.25)/1950,U[:,1]*1024
    ok = (v<752)&(s>-.0035)&(s<.42)&(view('_DETAIL')[1][:,2]>.5)
    s,a = s[ok],latitude(abs(v[ok]-376.25)/360)
    X = np.stack([(.5-P[ok,0])/sl,P[ok,1]/sl,abs(P[ok,2])/sl],1)
    rows = []
    for at in ROWS:
        wide,cells = max(.002,min(.0035,.4*at),.14*at),[]
        for t in np.linspace(0,np.pi,10):
            # 附近顶点按距离加权拟合一个小平面，取其在目标处的值。
            w = np.exp(-((s-at)/wide)**2-((a-t)/.17)**2)**.5
            fit = np.stack([w,w*(s-at)/wide,w*(a-t)/.17],1)
            cells.append(np.linalg.lstsq(fit,X*w[:,None],rcond=None)[0][0])
        rows.append((at,*np.rint(1000*np.array(cells).T).astype(int).tolist()))
    return rows


def write_table(names):
    """保存投影数据后，新工作区第一次画图集就不必先有成品网格。"""
    path = Path(__file__).with_name('portrait_face.py')
    tables,halves = {},{}
    if set(names)!=set(COATS):
        from portrait_face import FACE, HALF_EYES
        tables.update(FACE)
        halves.update(HALF_EYES)
    for name in names:
        tables[name] = face(name)
        data = profile(name)
        halves[name] = round(data['正面眼距/体宽']*data['俯视体宽/体长']/2,5)
    lines = ['"""由 facemap.py --write 从静息网格生成。眼距为瞳心到中线的距离，单位为标准体长。',
             '下表每行是图集纵站以及从背到腹十个位置的前后、高度、半宽，单位为千分之一标准体长。"""',
             f'HALF_EYES = {dict((name,halves[name]) for name in COATS)}','','FACE = {']
    for name in COATS:
        lines.append(format_rows(name,tables[name]))
    path.write_text('\n'.join(lines+['}','']),encoding='utf8')


def format_rows(name,rows):
    return f"    '{name}':["+',\n        '.join('('+','.join(str(v).replace(' ','') for v in row)+')' for row in rows)+'],'


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('names',nargs='+',choices=[*COATS,*(k for k in PLATES if k!='bitterling-hen')])
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--views',action='store_true')
    action.add_argument('--silhouette',action='store_true')
    action.add_argument('--write',action='store_true')
    parser.add_argument('--base',type=Path)
    args = parser.parse_args()
    if not (args.silhouette or args.views) and any(name not in COATS for name in args.names):
        parser.error('只有独立观赏鱼需要写回脸部坐标，其余鱼请用 --views 或 --silhouette')
    if args.silhouette:
        report = {name:{**({'改前':silhouette(name,args.base)} if args.base else {}),'当前':silhouette(name)} for name in args.names}
        print(json.dumps({'单位':'占含尾全长的百分比，仅对照生成图',**report},ensure_ascii=False,indent=2,allow_nan=False))
    elif args.views:
        print(json.dumps({name:views(name,args.base) for name in args.names},ensure_ascii=False,indent=2,allow_nan=False))
    elif args.write:
        write_table(args.names)
    else:
        for name in args.names:
            print(format_rows(name,face(name)))
