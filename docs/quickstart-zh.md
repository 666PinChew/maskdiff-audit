# MaskDiff 中文快速上手

[返回英文 README / Back to English](../README.md)

COCO 标注导出成 YOLO 多边形后，实例数量相同，孔洞可能已经消失。两张掩膜的 IoU 等于 1，两个物体之间的分界线也可能移动。MaskDiff 只读取标注，在本机生成可交互的离线报告，无需原图、模型或 GPU。

## 直接体验，无需安装

在 GitHub 点 **Code → Download ZIP**，解压后双击 [examples/demo/report.html](../examples/demo/report.html)。也可以单独下载该文件的原始内容，用启用了 JavaScript 的浏览器打开。GitHub 的源码页只会显示代码。[30 秒视频](assets/walkthrough.mp4)展示了完整流程。

| 在顶部点选 | 观察什么 |
| --- | --- |
| **Filled holes** | 在 **COCO**、**YOLO** 和 **Overlay** 间切换。九个孔内新增 29,200 个前景像素。轮廓附近另有变化，整张图的新增总数是 29,224。 |
| **IoU 1.00** | 两边都是两个实例，总覆盖完全相同。分界移动使 256 条旧边消失，又出现了 256 条新边。 |
| **200 pixels** | 原来的 20 × 10 孔被填平，用 800 / 1,000 可直接核对 IoU。 |
| **One pixel** | 放大查看蓝色角点。本例自动关闭轮廓，避免遮住丢失的一个像素。 |

橙色表示新增，蓝色表示丢失。青色实线是 COCO 轮廓，浅色虚线是 YOLO 轮廓。展开 **Measurements & source records** 查看源标注 ID 和 YOLO 行号。

## 从 PyPI 安装（推荐）

需要 Python 3.11 或更高版本。PyPI 包名为 `maskdiff-audit`，安装后的命令是 `maskdiff`：

```powershell
py -3.12 -m pip install maskdiff-audit
py -3.12 -m maskdiff demo --open
```

如果 Python 的 Scripts 目录已加入 PATH，也可以直接运行 `maskdiff demo --open`。启动网页版时把上面的 `demo --open` 换成 `web` 即可。

## 在本机运行

请使用 Python 3.11 或更高版本。在解压后的项目根目录打开终端。首次安装需要联网获取 Python 依赖。

**Windows PowerShell**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\maskdiff.exe demo --open
```

**Linux 或 macOS**

```sh
python3 -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/maskdiff demo --open
```

看到 `10 compared | 6 changed | 0 invalid | 0 unmatched` 说明演示成功。终端会打印报告路径。重复运行默认演示会新建带序号的目录，不会覆盖旧结果。没有图形界面时去掉 `--open`。

## 比较自己的导出文件

1. 启动本地网页。如果你是从 PyPI 安装的，运行 `maskdiff web`（Windows 找不到命令时用 `py -3.12 -m maskdiff web`）；如果你是按上面「在本机运行」用源码虚拟环境安装的，Windows 运行 `.\.venv\Scripts\maskdiff.exe web`，Linux 或 macOS 运行 `.venv/bin/maskdiff web`。打开 [本机页面](http://127.0.0.1:8765/)。端口占用时加 `--port 8766`，退出时在终端按 Ctrl+C。
2. 选择 COCO 实例分割 JSON 和 YOLO 标签根目录。源文件名为 `train/part.png` 时，根目录下要有 `train/part.txt`。想先练习，可以使用本仓库 [样例输入](../examples/demo/input) 下的 `coco.json`、`labels` 和 `mapping.json`（点 **Code → Download ZIP** 下载源码解压后，或解压 Release 的源码压缩包后即可找到该目录）。
3. 可选 `data.yaml`，只读取 `names`。点击 **Review class mapping**，先看匹配数量，再核对类别编号。样例应为 10 / 10。如果多数路径不匹配，按页面给出的示例检查目录层级、大小写和重名文件。没有 YAML 时默认按 COCO 类别 ID 排序预填。
4. 勾选确认框。**Save mapping.json** 可保存映射供命令行复用。点击 **Generate report** 完成分析。关闭前点击 **Save HTML**，报告内还可下载 CSV 和 JSON。

默认最多预览 20 张，上限为 50 张。每张图只预览排名最靠前的类别，所有可评分的类别都保留完整指标。转发前请阅读[隐私说明](../SECURITY.md)。可勾选替换名称并移除源记录，把预览数改为 0。统计和尺寸仍可能敏感。

## 用自带数据复现

以下命令需在包含 `examples` 文件夹的源码根目录运行（样例输入随源码提供）。把开头的命令前缀按你的安装方式选择即可：PyPI 且已加入 PATH 用 `maskdiff`；Windows 找不到 PATH 用 `py -3.12 -m maskdiff`；源码 `.venv` 环境用 `.\.venv\Scripts\maskdiff.exe`：

```powershell
maskdiff compare --coco examples/demo/input/coco.json --labels examples/demo/input/labels --mapping examples/demo/input/mapping.json --out my-audit
```

输出为 `my-audit/report.html`、`metrics.json`、`metrics.csv`。每次使用新的输出目录。用 `--share --no-shapes` 生成去掉源记录及预览的副本。

## 如何判断报告是否可信

- 退出码 0 表示比较完整，允许有差异。1 表示参数或映射问题。2 表示输入不完整或整批无法计分。3 表示运行或写入失败。对能恢复的输入错误会尽量保留报告。
- 缺标签、空文件、只有检测框、群体标注、无效多边形各自单列。先处理 **Invalid inputs**，再看比较结果。只要有一行无法比较，整张图都不进入正式计分。
- **Notes only** 表示只有输入提示，掩膜没有变化。**IoU below 0.95** 可先看重叠率较低的类别，**1 px in class** 定位某个类别仅有一个像素覆盖变化的图，**IoU 1 + change** 定位总覆盖相同但实例结构变化的图。筛选不会改变统计。
- 像素以 `center-evenodd-v1` 规则计算。模型训练器可能使用其他规则。类别提示与前景尺度变化需要人复核。对原图统一缩放并保持归一化坐标不变时，单靠标签无法推断图像分辨率。

更多细节见 [计算规则](audit-rules.md)、[真实数据集验证](field-study.md)、[命令行说明](cli.md) 和 [发布前审查](release.md)。
