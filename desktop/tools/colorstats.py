"""参考图与渲染图的数值色彩/亮度对照工具（复刻“先把参考图数字化再调参”的闭环方法）。
用法：
  python -X utf8 desktop/tools/colorstats.py <渲染图> <参考图> [--size 160] [--crop x,y,w,h] [--ref-crop x,y,w,h] [--json]
  python -X utf8 desktop/tools/colorstats.py <改后目录> <改前目录> --skin gold --json
输出：
  - 亮度分位（Rec.709 L 在 5/25/50/75/95% 处，0–255）
  - RGB 均值
  - 饱和度加权主色相角（0–360°，环形均值）与平均饱和度、高彩度像素占比
  - 两图逐项差值（ΔL、ΔRGB、最短色相角差 ΔH ∈ (-180°, 180°]、ΔS）与单行中文摘要
"""
import argparse
import json
import math
from pathlib import Path
import numpy as np
from PIL import Image

PCTS = (5, 25, 50, 75, 95)


def _crop(arr, box):
    if not box:
        return arr
    x, y, w, h = box
    H, W = arr.shape[:2]
    x0, y0 = max(0, min(W - 1, int(x))), max(0, min(H - 1, int(y)))
    x1, y1 = max(x0 + 1, min(W, x0 + int(w))), max(y0 + 1, min(H, y0 + int(h)))
    return arr[y0:y1, x0:x1]


def _shrink(arr, max_side=160):
    h, w = arr.shape[:2]
    if max_side and max(h, w) > max_side:
        scale = max_side / max(h, w)
        nh, nw = max(1, round(h * scale)), max(1, round(w * scale))
        arr = np.asarray(Image.fromarray(arr).resize((nw, nh), Image.Resampling.BILINEAR))
    return arr


def _rgb_to_hsv(rgb01):
    r, g, b = rgb01[..., 0], rgb01[..., 1], rgb01[..., 2]
    cmax = np.maximum(np.maximum(r, g), b)
    cmin = np.minimum(np.minimum(r, g), b)
    delta = cmax - cmin
    s = np.where(cmax > 1e-6, delta / np.maximum(cmax, 1e-6), 0.0)
    h = np.zeros_like(cmax)
    nz = delta > 1e-6
    rm = nz & (cmax == r)
    gm = nz & (cmax == g) & ~rm
    bm = nz & ~rm & ~gm
    h[rm] = ((g[rm] - b[rm]) / delta[rm]) % 6.0
    h[gm] = ((b[gm] - r[gm]) / delta[gm]) + 2.0
    h[bm] = ((r[bm] - g[bm]) / delta[bm]) + 4.0
    return (h * 60.0) % 360.0, s, cmax


def image_stats(arr, max_side=160, crop=None, sat_floor=0.15, val_floor=0.10):
    """计算单张 RGB uint8 图像的亮度分位、RGB 均值、主色相角与饱和度统计。"""
    arr = np.asarray(arr)
    if arr.ndim == 2:
        arr = np.repeat(arr[..., None], 3, axis=2)
    arr = _shrink(_crop(arr[..., :3], crop), max_side=max_side)
    f = arr.astype(np.float32)
    luma = f[..., 0] * 0.2126 + f[..., 1] * 0.7152 + f[..., 2] * 0.0722
    pct = {f"p{p:02d}": round(float(np.percentile(luma, p)), 2) for p in PCTS}
    rgb_mean = [round(float(f[..., c].mean()), 2) for c in range(3)]

    h_deg, s, v = _rgb_to_hsv(f / 255.0)
    chroma = (s >= sat_floor) & (v >= val_floor)
    chroma_share = float(chroma.mean())
    mean_sat = float(s.mean())
    if np.any(chroma):
        w = s[chroma] * v[chroma]
        rad = np.deg2rad(h_deg[chroma])
        sin_m = float((w * np.sin(rad)).sum())
        cos_m = float((w * np.cos(rad)).sum())
        if math.hypot(sin_m, cos_m) > 1e-6:
            dom_hue = round(math.degrees(math.atan2(sin_m, cos_m)) % 360.0, 1)
            hue_concentration = round(float(math.hypot(sin_m, cos_m) / max(float(w.sum()), 1e-6)), 3)
        else:
            dom_hue, hue_concentration = None, 0.0
        chroma_sat = round(float(s[chroma].mean()), 3)
    else:
        dom_hue, hue_concentration, chroma_sat = None, 0.0, 0.0

    return dict(
        luma=pct,
        rgbMean=rgb_mean,
        meanSat=round(mean_sat, 3),
        chromaSat=chroma_sat,
        chromaShare=round(chroma_share, 3),
        dominantHueDeg=dom_hue,
        hueConcentration=hue_concentration,
    )


def hue_delta(deg_a, deg_b):
    """两色相角的最短有符号差值（deg_a - deg_b），落在 (-180, 180]。"""
    if deg_a is None or deg_b is None:
        return None
    d = (deg_a - deg_b + 180.0) % 360.0 - 180.0
    return round(180.0 if d == -180.0 else d, 1)


def compare_arrays(render_arr, ref_arr, max_side=160, crop=None, ref_crop=None):
    """比较渲染图与参考图的数值色彩分布，返回两图指标、差值与中文诊断摘要。"""
    a = image_stats(render_arr, max_side=max_side, crop=crop)
    b = image_stats(ref_arr, max_side=max_side, crop=ref_crop)
    dluma = {k: round(a["luma"][k] - b["luma"][k], 2) for k in a["luma"]}
    drgb = [round(a["rgbMean"][i] - b["rgbMean"][i], 2) for i in range(3)]
    dhue = hue_delta(a["dominantHueDeg"], b["dominantHueDeg"])
    dsat = round(a["meanSat"] - b["meanSat"], 3)
    dchroma = round(a["chromaShare"] - b["chromaShare"], 3)

    hue_part = (
        f"主色相 {a['dominantHueDeg']:.1f}° vs {b['dominantHueDeg']:.1f}° (Δ{dhue:+.1f}°)"
        if dhue is not None else "主色相 灰阶/低彩度"
    )
    summary = (
        f"亮度 P05/P50/P95 Δ({dluma['p05']:+.1f}, {dluma['p50']:+.1f}, {dluma['p95']:+.1f})｜"
        f"RGB Δ({drgb[0]:+.1f}, {drgb[1]:+.1f}, {drgb[2]:+.1f})｜"
        f"{hue_part}｜饱和度 {a['meanSat']:.2f} vs {b['meanSat']:.2f} (Δ{dsat:+.2f})"
    )
    return dict(
        render=a,
        ref=b,
        delta=dict(luma=dluma, rgbMean=drgb, hueDeg=dhue, meanSat=dsat, chromaShare=dchroma),
        summary=summary,
    )


def compare_images(render_path, ref_path, max_side=160, crop=None, ref_crop=None):
    with Image.open(render_path) as im_a:
        render_arr = np.asarray(im_a.convert("RGB"))
    with Image.open(ref_path) as im_b:
        ref_arr = np.asarray(im_b.convert("RGB"))
    res = compare_arrays(render_arr, ref_arr, max_side=max_side, crop=crop, ref_crop=ref_crop)
    res["renderFile"] = str(render_path)
    res["refFile"] = str(ref_path)
    return res


def skin_grid(before, after, photo, marks):
    """按相同体长、相对体高取色。只比较两版共同可见的鱼皮，剔除眼、鳍和原图里的空白。"""
    # 9 列 × 4 行，每格按体长和当地深度取一个小矩形，避免长尾和大腹鱼支配结果。
    u,v = np.meshgrid(np.linspace(.09,.89,9),[.16,.38,.61,.83])
    s = u.ravel()[:,None,None]+np.linspace(-.032,.032,21)[None,None,:]
    h = v.ravel()[:,None,None]+np.linspace(-.072,.072,13)[None,:,None]

    def sample(im, x, y):
        i = np.clip(np.rint(x).astype(int),0,im.shape[1]-1)
        j = np.clip(np.rint(y).astype(int),0,im.shape[0]-1)
        return im[j,i]

    def take(image, tags):
        if image.shape[:2]!=tags.shape:
            raise ValueError('成片和部位标签尺寸不符')
        body = tags==0
        cols = np.flatnonzero(body.any(0))
        eyes = np.nonzero(tags==6)[1]
        if not len(cols) or not len(eyes) or eyes.mean()>cols.mean() or cols[0]==0 or cols[-1]==body.shape[1]-1:
            raise ValueError('需要左向、眼睛可见且未裁切的侧面')
        x = np.rint(cols[0]+s*(cols[-1]-cols[0])).astype(int)
        top = body.argmax(0)[x]
        bottom = len(body)-1-body[::-1].argmax(0)[x]
        y = top+(bottom-top)*h
        return sample(image,x,y),sample(body,x,y)

    a,valid = take(*before)
    b,other = take(*after)
    ax,back,belly = np.asarray(marks['outline']).T
    px = ax[0]+(ax[-1]-ax[0])*s
    py = (1-h)*np.interp(px,ax,back)+h*np.interp(px,ax,belly)
    k = photo.shape[1]/marks.get('width',1344)
    ref = sample(photo,k*px,k*py)
    ex,ey,r = marks['eye'][:3]
    valid &= other & (ref[...,3]>=235) & (np.hypot(px-ex,py-ey)>r*1.16)
    if 'clean' in marks:
        _,x0,y0,x1,y1 = marks['clean']
        valid &= ~((px>x0)&(px<x1)&(py>y0)&(py<y1))
    samples = []
    for j,(station,height) in enumerate(zip(u.ravel(),v.ravel())):
        mask = valid[j]
        if mask.mean()<.50: continue
        target,old,new = [arr[j][mask,:3].mean(0) for arr in (ref,a,b)]
        dist = lambda color: round(float(np.linalg.norm(color-target)),2)
        samples.append(dict(s=round(float(station),2),h=float(height),pixels=int(mask.sum()),
                            rgb=[color.round(2).tolist() for color in (target,old,new)],
                            before=dist(old),after=dist(new)))
    if not samples: raise ValueError('两版没有共同可见的鱼皮色块')
    return samples


def side_plate(before, after, photo, marks):
    """两版成片保持原像素和相对位置。只对原片等比配准，不能把改后的体形缩放到看似重合。"""
    image,tags = before
    other,next_tags = after
    if image.shape!=other.shape or tags.shape!=next_tags.shape or tags.shape!=image.shape[:2]:
        raise ValueError('同机位对照要求两张成片及标签的尺寸相同')
    mask = tags==0
    cols = np.flatnonzero(mask.any(0))
    ey,ex = np.nonzero(tags==6)
    if not len(ey) or not len(cols) or ex.mean()>=cols.mean():
        raise ValueError('配准需要左向侧面和可见的眼')
    x0 = marks['outline'][0][0]
    source = photo.shape[1]/marks.get('width',1344)
    scale = (marks['outline'][-1][0]-x0)*source/(cols[-1]-cols[0])
    if scale<=0 or not np.isfinite(scale): raise ValueError('原图或成片的体长无效')
    # 眼心只约束垂向。横向锁住吻端和尾柄，眼睛前后偏移会原样保留。
    left = x0*source-scale*cols[0]
    top = marks['eye'][1]*source-scale*ey.mean()
    h,w = tags.shape
    aligned = Image.fromarray(photo).transform((w,h),Image.Transform.AFFINE,
        (scale,0,left,0,scale,top),resample=Image.Resampling.BICUBIC)
    plate = Image.new('RGB',(3*w,h),(38,58,67))
    plate.paste(aligned,(0,0),aligned)
    plate.paste(Image.fromarray(image),(w,0))
    plate.paste(Image.fromarray(other),(2*w,0))
    return plate


def skin_stats(current, previous, species, plate_dir=None):
    """输入两次 fishshot --coats … --profile --parts 的目录。不同花色按各自原图比较。"""
    import sys
    root = Path(__file__).resolve().parents[1]/'scripts/fish'
    sys.path.insert(0,str(root))
    try:
        from portrait_points import PORTRAITS
        from ornamental import COATS
        from specimen_points import PLATES, keys
    finally:
        sys.path.pop(0)
    if species in COATS:
        views = [(root/'refs/portraits',PORTRAITS[species][coat]) for coat in COATS[species]]
    elif species in PLATES:
        # 共用造型的花色只比有对应侧面原片的那尾，雌雄鳑鲏各有自己的原片。
        views = [(root/'refs/specimens',dict(PLATES[k],width=720,image=k+'-side',clean=(k+'-skin',*PLATES[k]['cover']))) for k in keys(species)]
    else:
        raise ValueError(f'{species} 没有本组侧面标点')

    def read(f):
        return np.asarray(Image.open(f).convert('RGB')),np.asarray(Image.open(f.with_suffix('.parts.png')))

    report = {}
    for i,(home,view) in enumerate(views):
        file = f'{species}-side-c{i}.png'
        if not (current/file).exists() and not (previous/file).exists(): continue
        photo = np.asarray(Image.open(home/(view['image']+'.webp')).convert('RGBA'))
        before,after = read(previous/file),read(current/file)
        cells = skin_grid(before,after,photo,view)
        if plate_dir:
            plate_dir.mkdir(parents=True,exist_ok=True)
            side_plate(before,after,photo,view).save(plate_dir/file,compress_level=2)
        mean = lambda key: round(float(np.mean([m[key] for m in cells])),2)
        report[view['image']] = dict(file=file,before=mean('before'),after=mean('after'),samples=cells)
    if not report: raise ValueError(f'没有匹配 {species}-side-c*.png 的两版侧面')
    return report


def _parse_box(text):
    if not text:
        return None
    parts = [int(v.strip()) for v in text.split(",")]
    if len(parts) != 4:
        raise argparse.ArgumentTypeError("裁切框须为 x,y,w,h 四个整数")
    return tuple(parts)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("render", help="渲染图路径")
    ap.add_argument("ref", help="实拍或目标参考图路径")
    ap.add_argument("--size", type=int, default=160, help="统一缩放最大边像素（默认 160）")
    ap.add_argument("--crop", type=_parse_box, help="渲染图裁切框 x,y,w,h")
    ap.add_argument("--ref-crop", type=_parse_box, help="参考图裁切框 x,y,w,h")
    ap.add_argument("--json", action="store_true", help="输出完整 JSON")
    ap.add_argument("--skin", help="物种 ID，比较两目录相同部位与存档生成侧图的均值距离，按花色输出")
    ap.add_argument("--plate", type=Path, help="配合 --skin，按吻端、眼线和尾柄等比配准，保存原图、改前、改后三联图")
    args = ap.parse_args(argv)
    if args.plate and not args.skin: ap.error('--plate 需指定 --skin')
    if args.plate and args.plate.resolve() in (Path(args.render).resolve(),Path(args.ref).resolve()):
        ap.error('三联图必须放到单独目录，不能覆盖成片')
    if args.skin:
        if args.crop or args.ref_crop: ap.error('--skin 按鱼皮标点配准，不能混用单图裁切框')
        try:
            report = skin_stats(Path(args.render),Path(args.ref),args.skin,args.plate)
        except (KeyError,ValueError,OSError) as e:
            ap.error(f'无法比较 {args.skin} 的侧面：{e}')
        if args.json: print(json.dumps(report,ensure_ascii=False,indent=2))
        else:
            for key,t in report.items():
                print(f"{key}　{len(t['samples'])} 块　{t['before']:.2f} → {t['after']:.2f}")
        return 0
    for p in (args.render, args.ref):
        if not Path(p).is_file():
            ap.error(f"找不到图片：{p}")
    result = compare_images(args.render, args.ref, max_side=args.size, crop=args.crop, ref_crop=args.ref_crop)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(result["summary"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
