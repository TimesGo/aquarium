# 鱼模

每种鱼由脚本离线建成独立模型，页面直接加载。没有手工雕的源文件，改参数重跑就能重建。

```bash
npm run assets:fish                                   # 在 desktop 目录运行，缺哪种、哪种过期就建哪种
npm run assets:fish -- angelfish                      # 只建一种
npm run assets:fish -- --force koi gold ranchu guppy  # 强制重建
npm run assets:fish -- --keep-mesh koi                # 只改花色：重画贴图和鳍的 UV，不动网格，不用 Blender
npm run smoke -- angelfish --turn                     # 正面、斜面、侧面、尾后、背、腹六格
```

需要 Blender 5.3（环境变量 `BLENDER` 指定路径，默认用 PATH 里的）、Python 3.11+、numpy、Pillow，以及 desktop 的 npm 依赖（减面用 meshoptimizer）。中间产物在仓库根目录的 `.tmp/fish/`，成品在 `desktop/public/assets/models/studio/`，都不入库。

## 三类鱼

| 鱼 | 依据 | 要下载什么 |
| --- | --- | --- |
| 锦鲤、琉金、兰寿、孔雀鱼，共 15 种花色 | [refs/portraits](refs/portraits) 的多角度图 | 不用，可以离线重建 |
| 公子小丑 | [refs/specimens](refs/specimens) 的多角度图和照片控制笼 | 不用 |
| 其余十二种原生鱼 | 先由照片或扫描做出底稿，再转印到独立模型，用 [refs/specimens](refs/specimens) 校准背腹、眼距和鳍形 | 照片从 Wikimedia Commons、iNaturalist 下载；扫描在 Sketchfab，要环境变量 `SKETCHFAB_TOKEN` |

作者、许可、md5 和改动都登记在 [sources.json](sources.json)，署名见 [CREDITS.md](../../../CREDITS.md)。下载时按 md5 校验。

## 从哪改起

| 文件 | 内容 |
| --- | --- |
| [portrait_points.py](portrait_points.py)、[specimen_points.py](specimen_points.py) | 眼心、唇线、鳃盖、轮廓和鳍条的标点 |
| [loft.py](loft.py)、[specimen_form.py](specimen_form.py) | 按侧、正、俯视放样鱼体 |
| [fins.py](fins.py)、[fin_detail.py](fin_detail.py) | 双尾、各片鳍和鳍条 |
| [portrait.py](portrait.py)、[specimen_maps.py](specimen_maps.py) | 把各面配到鱼皮，去掉胸鳍残影 |
| [ornamental_maps.py](ornamental_maps.py)、[wild_maps.py](wild_maps.py)、[clown_maps.py](clown_maps.py) | 合成颜色、透光和反射层 |
| [species/](species) | 每种鱼的参数、文献数据和验收例外 |
| [motion.py](motion.py) | 可选动作文件的格式和核对，仓库不带动作文件 |

改了头部造型，跑一次 `facemap.py` 更新头部投影表。改完用 `python -m unittest discover -s tools -p "test_*.py"` 核对标点、鳍分区和成品；没有成品时相关项自动跳过。
