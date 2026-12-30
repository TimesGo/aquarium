# 水族箱

放在桌面上看的 3D 水族箱。九个水族箱，四处户外水面，鱼自己游，来抢食，受惊会散开；灯能调，水草见光会冒泡。

![经典混养](docs/images/classic.jpg)

| 珊瑚礁 | 荷兰草缸 |
| --- | --- |
| ![珊瑚礁](docs/images/reef.jpg) | ![荷兰草缸](docs/images/planted.jpg) |
| **林间小河** | **大户外池塘** |
| ![林间小河](docs/images/river.jpg) | ![大户外池塘](docs/images/outdoor.jpg) |

- **点一条鱼**，看它是什么鱼、多长、吃什么，也可以让镜头跟着它游。
- **撒一把鱼食**，看见的会过来抢。
- **敲两下玻璃**，鱼会惊散，几秒后慢慢聚回来。
- **调灯**：日光、水草、珊瑚、黄昏、深海蓝、夜灯，或者跟着时间走。水草缸有溶氧读数，光够强时叶子上会挂小气泡。
- **自己摆**：石头、沉木、水草都能挪。
- **拍照**：一键存 4K 图。

没有任务，没有金币，没有内购，忘了喂也不会死。

## 下载（Windows）

到 [Releases](https://github.com/TimesGo/aquarium/releases/latest) 下载单个 exe，双击就开，不用安装。第一次打开会解压到本机，约占 1.2 GB。需要 64 位 Windows 10 或 11 和支持 WebGPU 的显卡，主要在 RTX 5070 Ti 上测过。

程序没有购买签名证书，Windows 可能提示“已保护你的电脑”，点“更多信息”再点“仍要运行”。

## 从源码跑


需要支持 WebGPU 的显卡和 Chrome 或 Edge，Node 24（或 22.12 以上）。主要在 Windows + RTX 5070 Ti 上开发，Apple Silicon 上适配过流畅模式，其他显卡没有系统测过。

**模型和贴图不在仓库里**，要先用脚本下载原件再加工，成品约 1.9 GB，另需 Python 3.11+（numpy、Pillow）和 Blender 5.3。个别鱼的扫描件在 Sketchfab，要自己的令牌。

```bash
npm install
cd desktop
npm install
npm run assets     # 下载、加工全部素材
npm run dev        # http://127.0.0.1:5195
```

想装成桌面程序（Windows），在 `desktop` 目录跑 `npm run install:local`。每一步的细节和常见问题见 [desktop/README.md](desktop/README.md)。

没有素材也能打开光学校准缸 `?scene=gym_optics`，跑测试和构建。

## 改代码

```bash
npm run check      # 代码检查、类型检查、测试、构建
```

Three.js（WebGPU + TSL）、原生 ES 模块、Vite、Electron，不用界面框架。从[架构](docs/architecture.md)看起，加缸和加素材看[约定](desktop/CONTRACTS.md)，画面不对先查[视觉故障速查](docs/reference/visual-faults.md)。

不接受这几类改动：任务列表、硬经济、内购。

## 许可

代码和文档是 [MIT](LICENSE)。鱼的图片、贴图和模型另有许可，部分是 CC BY 或 CC BY-SA，用之前看[署名与许可](CREDITS.md)。
