# 选片台 · CullBench

**简体中文** | [English](README.en.md)


  这是一位对coding一窍不通的摄影爱好者，借助 Claude Code + DeepSeek许愿式开发出来的选片工具。

  起因是本人用A7R5拍摄时，不乏虚焦、动态模糊，或者其他有质量问题的照片。偏偏本人喜欢连拍（aka批量制造垃圾），RAW
  文件又大，一张张点开分辨再筛选太耗精力，而这种重复劳动恰好是 AI 适合解决的。

  痛点既除，又加之以用 CLIP 按照片主题分类的功能，方便筛选。此后仍贪得无厌，继续许愿，给它加了 LAION
  审美模型，冀其筛出拍得「不好」的照片——此模型审美虽不太靠谱，但这个思路我认为值得保留。

  而「留下思路」也正是我开源这个有（非）些（常）简陋的成品之原因——为有需要的vibe coders提供参考，省下开发类似软件要烧的 token。


  > 本 README 除上面几段外，几乎都由蓝色大肥鱼生成（因为我确实不知道正经的 README 该怎么写 qaq）

  > 好吧其实这段也被肥鱼润色过了

![界面截图](docs/screenshot.png)

*截图中的样片来自 [Wikimedia Commons](https://commons.wikimedia.org/)，均为 CC0（公有领域）图片，且不含人脸。*

不依赖浏览器、不启动本地服务器。原生窗口扫描相机照片，按场次比较锐度、
检查曝光，手动保留/淘汰，并把废片批量移到回收站。

实测环境：Windows 11、Python 3.12；样片来自 Sony A7R V（61 MP ARW/DNG）、
Canon EOS R5（CR3）、Nikon D2H（NEF）、Fujifilm S5000（RAF）、Olympus
C5050（ORF）、Panasonic LX7（RW2）以及 HEIC。

## 为什么不是又一个选片工具

### 1. 只读文件头 6 MB，用内嵌预览代替解码主图

**怎么做**：`cull.py` 的 `PREVIEW_READ = 6 * 1024 * 1024`，只读每个文件的前
6 MiB，用 `_largest_jpeg()` 在字节流里找面积最大的内嵌 JPEG
（`extract_preview_image()`）。Sony ARW 通常内嵌一张全尺寸 JPEG 预览
（A7R V 上是 9504×6336），足够算锐度和曝光，完全不用解 61 MP 主图。
DNG 走 `dng_preview()`，从 SubIFD 的 Strip/Tile 偏移直接读需要的块；
只有内嵌缩略图小于 1000px 或根本没有预览时，才用 rawpy 做半尺寸解拜耳兜底。

**解决了什么**：选片速度取决于 I/O 和预览解码，而不是 61 MP 的拜耳运算。
几百张 RAW 的初筛从“泡杯茶”变成几秒到几十秒；缩略图和指标也来自同一张
预览，不会出现“缩略图清楚、打分却按另一张图算”的错位。

### 2. 场次内相对锐度，而不是绝对拉普拉斯值

**怎么做**：`cull.py` 的 `evaluate()` 先按拍摄时间切场次：间隔超过 30 分钟、
换了目录或换了文件格式就开新场次（`--session-gap` 可调）。每个场次内取
拉普拉斯方差的中位数，计算每张的 `ratio = sharp / median`：
低于中位数 40% 标“场次最软”，低于 65% 标“偏软”，同时记录组内百分位。

**解决了什么**：锐度的绝对值受场景纹理影响极大——纯天空、夜景、烟花天生
低分，栏杆、树叶天生高分。跨场景比绝对值只会把正常照片排到末尾；相对同场次
比较，才是在回答“这一组里哪张手抖了”。

### 3. 用结构张量各向异性区分动态模糊与虚焦

**怎么做**：`analyze()` 对灰度图做 Sobel，构造结构张量，取特征值
`aniso = (λ1 − λ2) / (λ1 + λ2)`。只有在该张已经偏软（`ratio < 0.65`）时
才进一步判断：

- `aniso ≥ 0.50` → “疑似动态模糊”（有明确方向）
- `aniso ≤ 0.20`、平均亮度 ≥ 60、对比度 ≥ 18、中心锐度占比 < 1.8 →
  “疑似虚焦”（各向同性，且不是夜景/极暗场景）

`refine_blur.py` 再用“纹理块锐度”复核：把图切成 4×4 块，只统计梯度能量
足够的块，取块内拉普拉斯方差的中位数；动态模糊要求复核值 ≥ 80，虚焦要求
≥ 30。这样百叶窗、栏杆、条纹衣服这类强方向纹理不会被一律当成手抖。

**解决了什么**：动态模糊该提高快门，虚焦该检查对焦，两者处理方式完全不同。
只给一个“糊”字没有行动价值；分开之后，下一场拍摄的参数调整才有依据。

### 4. 全本地 CLIP 主题分类 + LAION 审美头，零 API 成本

**怎么做**：`classify_themes.py` 用 CLIP 做零样本分类，14 个中文标签
（人像、建筑、汽车、飞机、火车、艺术/展览、雕塑、自然风景、夜景星空、
动物、美食、活动街拍、静物、其他），英文提示词喂模型，结果写
`themes.json`。`aesthetic.py` 用 CLIP-L/14 图像特征接 LAION 的 MLP 审美头，
写 `aesthetics.json`。两个脚本都只读本地权重，支持断点续跑（已有结果默认跳过，
`--force` 重算）。桌面版检测到 JSON 就加载：主题可在下拉框里筛选，审美分可
按低→高或高→低排序。

**解决了什么**：不用把照片传到任何服务器，也没有按张计费的 API。审美分是
**大众审美偏好的代理值，不是艺术判断**——它的用途只是把“可能最不讨喜的一批”
排到前面让人复看，不能替代你自己对照片的理解。

### 5. 同场次感知哈希查重，只标记不删图

**怎么做**：`selection_desk.py` 的 `_dhash()` 在 480px 缩略图上算 64 位
dHash；`find_duplicates()` 只在 30 秒时间窗内两两比较，汉明距离 ≤ 6 / 8 / 11
分别对应严格 / 标准 / 宽松，用并查集把相似照片合并成组，每组保留
`(锐度, 组内百分位)` 最高的一张，其余写入 `duplicates.json` 并标记为“淘汰”。

**解决了什么**：连拍、包围曝光、全景接片的重叠帧不再靠肉眼一张张翻。
标记只写进 `decisions.json`，原图不动；真要清理时再统一“移到回收站”，
而且回收站还能反悔。

竞品里，Photo Mechanic / FastRawViewer 收费且不做这些指标；QuickRawPicker
专注快选，digiKam 专注图库，Czkawka 专注重复文件。“场次相对锐度 + 模糊类型
+ 本地主题分类”的组合目前是空白的。

## 功能

- 界面中英文实时切换：状态栏右下角 `Language / 语言`，默认跟随系统语言，无需重启
- 「选择文件夹…」调用系统对话框，也可以把文件夹直接拖进窗口
- 扫描进度、当前文件、已用/剩余时间；随时可取消
- 原生缩略图网格：评级颜色、锐度条、场次百分位、高光/暗部标记、主题标签
- 筛选：全部 / 质量问题 / 曝光问题 / 留意 / 正常 / 已保留 / 已淘汰 /
  重复组 / 手动淘汰；支持搜索、排序、按日期/场次/主题分组
- 点缩略图或按 Enter 放大预览；预览里 K=保留、R=淘汰、←/→ 切换
- 「查找重复」：30 秒内相似照片自动分组，每组最清晰的保留，其余标记淘汰
  （只标记，不删原图；严格/标准/宽松三档）
- 勾选多张后「移到回收站」（不永久删除），报告和缩略图同步更新
- **没有重命名功能**——程序不会改动硬盘上的文件名

## 支持格式

通过 LibRaw（rawpy）解码各厂 RAW，不依赖 exiftool / Lightroom：

| 类型 | 扩展名 |
|---|---|
| Sony | `.arw` `.sr2` `.srf` |
| Canon | `.cr2` `.cr3` `.crw` |
| Nikon | `.nef` `.nrw` |
| Fujifilm | `.raf` |
| Olympus / OM | `.orf` |
| Panasonic / Leica | `.rw2` `.raw` `.rwl` |
| Pentax / Ricoh | `.pef` |
| Samsung | `.srw` |
| Hasselblad | `.3fr` `.fff` |
| Phase One | `.iiq` `.cap` |
| Sigma | `.x3f` |
| 通用 | `.dng`（含手机/软件导出的 DNG） |
| 其他 | `.jpg` `.jpeg` `.tif` `.tiff` `.heic` `.heif` `.hif` |

- 优先读文件里的全尺寸/中等 JPEG 预览（速度快，锐度参考价值高）
- 早期机型缩略图太小（如 160×120）或 DNG 没有预览时，自动半尺寸解拜耳
- EXIF 时间/ISO/快门/光圈/焦距优先用 exifread；CR3 等 TIFF 外格式回退到
  LibRaw 元数据
- 场次按「拍摄时间间隔 > 30 分钟 / 目录 / 格式」自动切分，只在同场次内比较

扩展名列表覆盖 LibRaw 的常见范围，但**不宣称支持所有 RAW**：不同厂商、
不同机型的预览布局差异很大，上面“实测环境”列出的才是逐一验证过的样本。

## 安装

### 直接下载（推荐，无需装 Python）

到 [Releases](https://github.com/yimengqianxiao/cullbench/releases/latest) 下载对应系统的压缩包，解压即用：

| 系统 | 文件 | 使用方式 |
|---|---|---|
| Windows 10/11 x64 | `CullBench-*-windows-x64.zip` | 解压后双击 `SelectionDesk\SelectionDesk.exe` |
| macOS (Intel / Apple Silicon) | `CullBench-*-macos-x64.zip` | 解压后打开 `SelectionDesk.app`（Apple Silicon 需 Rosetta 2：`softwareupdate --install-rosetta`） |
| Linux x64 | `CullBench-*-linux-x64.tar.gz` | 解压后运行 `SelectionDesk/SelectionDesk`（需 `libgl1`、`libegl1`、`libxkbcommon0`） |

macOS 包未签名：首次打开若提示“无法验证开发者”，请右键 → 打开；或执行 `xattr -dr com.apple.quarantine SelectionDesk.app`。
主题分类与审美模型不包含在压缩包里，需要时按下面第 4 步单独下载。

以下是从源码运行的步骤：

一编：好问题，我也不知道咋安装，克劳德扣德帮我装的（）
反正源代码什么的都在了，各位不论是技术大佬还是有AI Agent的普通人应该都不愁没法安装吧（）

二编：

**环境要求**：Python ≥ 3.10（推荐 3.12）；Windows 10/11 可直接使用，macOS / Linux 可用但 GUI 未实测；除用 `git clone` 外无需预先安装其他软件。

先确认版本：

```bash
python --version
```

macOS / Linux 若提示找不到 `python`，改用 `python3 --version`。低于 3.10 请先升级。

### 1. 获取代码

```bash
git clone https://github.com/yimengqianxiao/cullbench.git
cd cullbench
```

没有 git 就下 ZIP：仓库页 → **Code** → **Download ZIP**，解压到不含中文和空格的路径（如 `D:\CullBench`），然后：

```bat
cd /d D:\CullBench
```

### 2. 安装依赖（推荐虚拟环境）

Windows（cmd）：

```bat
python -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

> PowerShell 激活时报「禁止运行脚本」，先执行 `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`，再重新激活。

国内网络慢，换清华镜像：

```bat
python -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
```

macOS / Linux：

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Debian / Ubuntu 若缺系统库：

```bash
sudo apt install python3-venv libgl1 libegl1
```

不想用虚拟环境（可选，装到当前用户）：

```bat
python -m pip install --user -r requirements.txt
```

### 3. 启动

Windows：

```bat
python selection_desk.py
```

或直接双击 `run.bat`。

macOS / Linux：

```bash
chmod +x run.sh
./run.sh
```

启动后点「选择文件夹…」或把照片目录拖进窗口。结果默认输出到 `~/Pictures/SelectionDesk/`，可用环境变量 `PHOTO_OUT_DIR` 改。

### 4. 可选：主题分类与审美分

不装也能正常选片，模型约 2.2 GB。

```bash
python -m pip install -r requirements-models.txt
```

设置下载镜像，按你的终端三选一：

cmd：

```bat
set HF_ENDPOINT=https://hf-mirror.com
```

PowerShell：

```powershell
$env:HF_ENDPOINT = "https://hf-mirror.com"
```

macOS / Linux：

```bash
export HF_ENDPOINT=https://hf-mirror.com
```

然后：

```bash
python setup_models.py
```

它只检查模型并打印下载命令，不会自动下载；把打印出来的命令在同一个窗口执行。模型默认放 `~/.cache/cullbench`，可用环境变量 `PHOTO_MODELS_DIR` 改。

### 5. 安装自检（可选）

```bash
python -m pip install -r requirements-dev.txt
python -m pytest tests/ -q
```

预期输出 `3 passed`。

### 6. 常见问题

- pip 很慢或超时：用上面的清华镜像。
- 双击 `run.bat` 闪退：在该文件夹打开终端运行 `python selection_desk.py`，把完整报错贴到 Issues。
- 启动报缺 Qt 插件 / DLL：确认 `requirements.txt` 里的 PySide6 已装好，不要另外混装其他 Qt 版本。
- 模型下载失败：确认 `HF_ENDPOINT` 已设置，且是在同一个终端窗口里执行的。


## 两种用法

### 图形界面

1. 启动后点「选择文件夹…」，或把目录拖进窗口。
2. 等扫描完成；缩略图上的颜色和标记就是初筛结果。
3. 用顶部筛选看「质量问题」「曝光问题」，按 Enter 进大图，K 保留、R 淘汰。
4. 需要时点「查找重复」；确认后勾选废片点「移到回收站」。
5. 装了可选模型的话，点「计算审美分」可直接在界面里为当前结果打分；首次使用会请你选择模型根目录，之后自动记住。

上一次的结果会自动记住，重开程序可直接继续。

**界面语言**：首次启动跟随系统语言（中文系统=中文，其他=English）。状态栏右下角
可以随时在 English / 中文 之间切换，选择会被记住。也可以用命令行强制指定：
`python selection_desk.py --lang en`，或设置环境变量 `CULLBENCH_LANG=en`。

### 命令行

```bash
# 1) 扫描并生成 report.csv + thumbs/
python cull.py "~/Pictures/2026-12-12" -r

# 常用参数
python cull.py <目录> -r --ext arw,dng --session-gap 20 --limit 50 -o <输出目录>

# 2) 可选：主题分类（需要模型）
python classify_themes.py "<输出目录>"

# 3) 可选：审美分（需要模型）
python aesthetic.py "<输出目录>"

# 4) 可选：用纹理块复核模糊标记
python refine_blur.py "<输出目录>"

# 5) 用桌面版打开已有结果
python selection_desk.py --open "<输出目录>"
```

`cull.py` 默认输出到 `~/Pictures/SelectionDesk/<目录名>_<时间>/`；设置环境变量
`PHOTO_OUT_DIR` 可改根目录。

### 可选模型

主题和审美是**可选增强**。不装模型也能正常选片，只是没有主题筛选和审美排序。

```bash
pip install -r requirements-models.txt
python setup_models.py   # 只检查并打印下载命令，不会自动下载
```

模型约 2.2 GB，放在 `PHOTO_MODELS_DIR`（默认 `~/.cache/cullbench`）：

```
<模型目录>/
├── clip-vit-base-patch32/    # 主题分类
├── clip-vit-large-patch14/   # 审美分
└── aesthetic_head.pth        # LAION 审美头
```

国内下载 HuggingFace 需要镜像：`export HF_ENDPOINT=https://hf-mirror.com`
（Windows：`set HF_ENDPOINT=https://hf-mirror.com`）。`setup_models.py` 会按
缺失项打印完整命令。权重不入库、不随程序分发。

## 输出

默认 `~/Pictures/SelectionDesk/<目录名>_<时间>/`（可用 `PHOTO_OUT_DIR` 覆盖）：

| 文件 | 内容 |
|---|---|
| `report.csv` | 每张的 EXIF、锐度、高光/暗部、评级、标记（UTF-8 BOM，Excel 可直接开） |
| `thumbs/` | 480px 缩略图 |
| `previews/` | 预览时生成的大图缓存（可随时删） |
| `decisions.json` | 保留/淘汰标记 |
| `duplicates.json` | 重复组检测结果 |
| `themes.json` | 可选，CLIP 主题分类结果 |
| `aesthetics.json` | 可选，LAION 审美分 |

## 指标怎么理解

- **锐度 = 拉普拉斯方差**，缩放到 1600px 长边后计算。数值受场景纹理影响极大：
  纯天空、烟花、夜景天生很低，不代表糊。**只在同一场次内比较**。
- **场次最软**：低于本场次中位数的 40%；**偏软**：低于 65%。这是提示，不是判决。
- **方向性（aniso）**：结构张量两个特征值的差与和之比。接近 1 表示边缘几乎
  只朝一个方向（动态模糊），接近 0 表示各向同性（虚焦或普通低对比）。
- **动态模糊 vs 虚焦**：见上文第 3 节；夜景/极暗场景会跳过虚焦判断以降低误报。
- **高光溢出 / 暗部死黑**：预览中接近纯白（≥253）或纯黑（≤5）的像素占比，
  超过 3% 标红；1%–3% 只提示“高光偏多”。
- **审美分**：CLIP-L/14 特征接 LAION 回归头输出，是大众评分数据集的拟合值，
  **不是艺术判断**，也不能跨数据集比较绝对值。只建议按低→高排序，把低分的一批
  当成人工复看的起点。
- **主题标签**：14 类零样本分类，置信度不高时会落到“其他/日常”；它只用于
  筛选和分组，不参与废片判定。

## 边界与免责声明

- **不保证所有 RAW 都能解**。预览提取依赖相机写入的内嵌 JPEG；文件损坏、
  加密或极端机型可能失败，失败的文件会出现在 `skipped` 里，不中断整批。
- 锐度、模糊类型都是**启发式指标**，不是物理测量；逆光、薄雾、长曝光、强纹理
  都可能误判。最终决定权在人。
- 审美分是**主观代理值**，基于特定人群和数据集，存在文化、题材、风格偏差。
- 程序**不重命名、不永久删除**。淘汰只是 JSON 标记；“移到回收站”调用系统
  回收站，仍可恢复。
- 所有计算在本机完成，不上传照片、不调用云 API。
- 本项目与 Sony / Canon / Nikon 等厂商无关联。

## 开发

```bash
pip install -r requirements-dev.txt
python -m pytest tests/ -q
```

三个测试只依赖 Pillow / numpy / scipy，用合成图验证：清晰图锐度高于高斯模糊图、
水平运动模糊的方向性 ≥ 0.5、过曝图高光占比 > 3% 且被标记。测试不下载模型，
也不需要相机文件。CI 在 Ubuntu 和 Windows 上跑同一组测试（不安装 torch / PySide6）。

目录：

| 文件 | 作用 |
|---|---|
| `selection_desk.py` | PySide6 桌面界面、重复检测、回收站 |
| `cull.py` | 预览提取、EXIF、锐度/曝光指标、场次评级、CSV |
| `refine_blur.py` | 纹理块复核模糊标记 |
| `classify_themes.py` | CLIP 零样本主题分类（可选） |
| `aesthetic.py` | LAION 审美分（可选） |
| `setup_models.py` | 检查模型并打印下载命令 |
| `tests/` | 合成图测试 |

## 许可证

MIT，版权人 [yimengqianxiao](https://github.com/yimengqianxiao)（见 `LICENSE`）。第三方组件与模型权重
的许可证见 `THIRD_PARTY_NOTICES`：PySide6 为 LGPLv3，rawpy/LibRaw 为
MIT + LGPL-2.1/CDDL，pillow-heif 为 BSD-3，LAION 审美头为 Apache-2.0。
分发内置 Qt 的二进制版本时请按 LGPLv3 附上许可证文本。
