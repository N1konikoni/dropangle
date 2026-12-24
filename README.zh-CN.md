# dropangle

[![tests](https://github.com/N1konikoni/dropangle/actions/workflows/tests.yml/badge.svg)](https://github.com/N1konikoni/dropangle/actions/workflows/tests.yml)

[English](README.md) | 简体中文

dropangle 用座滴法（sessile drop）测量接触角：读取基底上液滴的侧面照片，算出角度。可以测一张照片，也可以一次测整个文件夹。每张照片都给出左右两侧的角度和各自的不确定度，在结果可能有错时发出警告，并画出一张结果图，标明测的是哪里。它还能测一张照片里的多个液滴，并计算固体的表面自由能。支持 Windows、macOS 和 Linux。

**[在浏览器里直接试用](https://n1konikoni.github.io/dropangle/?lang=zh)**，也可以用自己的照片。不用安装，照片不会离开你的电脑。

[![在线演示：测量三张示例照片，然后是自己的照片](docs/demo.gif)](https://n1konikoni.github.io/dropangle/?lang=zh)

## 有多准

合成图像的角度是精确已知的。在两个公开数据集上，每一侧的误差如下：

| 合成图像 | 平均误差 | 对比 |
|---|---|---|
| SOREC 的 290 张，20 到 170° | **0.62°** | SOREC 自带的程序 1.93°，圆拟合 7.32° |
| Alkhalid 的 100 张，20 到 160°（一张失败） | **0.24°** | 圆拟合 3.03° |

其中 99 % 的角度，误差不超过所给不确定度的两倍。

真实照片没有精确的角度，只能和别的方法比较，而那些方法本身的误差也算在差异里：

| 照片 | 测出 | 平均差异 |
|---|---|---|
| 水，59 到 79°，就在本仓库里 | 42/42 | 与 ImageJ 里手工画的角度相差 2.3°（用 `--method circle` 是 0.8°，但它的设置就是在这些照片上选定的） |
| 水和二碘甲烷，多种固体（Haze） | 196/267，其余大多是一张照片里有多个液滴 | 与 ImageJ 的椭圆拟合相差 5.3° |
| 四种液体，POM 和 PTFE | 92/96 | 与接触角测量仪相差 5.2° |
| 水，多为 90 到 180°，液滴根部有反光（Paired） | 69/80 | 与 SmartDrop 程序相差 12.5° |

在真实照片上，差异往往比所给的不确定度大。手工画的角度和圆拟合没有考虑重力，这是一部分原因。[精度报告](docs/accuracy.md)（英文）按角度列出了结果、差异的原因和所有已知的弱点。

## 什么时候不能相信它

下面几种情况，角度可能出错，**却没有警告**：

- **相机俯拍基底。** 多数角度会偏低：相机向下倾斜 2° 时最多低 7°，倾斜 6° 时低 22 到 29°。
- **选错了液体**，或者没有指定：默认是水。在已知体积时，同一个液滴按水算是 77.5°，按二碘甲烷算是 87.2°。
- **手动画了基线**（基底表面那条线），而照片里看不到基底边缘，无从核对。
- **反光遮住了液滴根部（与基底相接的地方），或者液滴半透明。** 这类结果大多有警告，但不是全部。有一张公开照片偏低 18°，却没有警告。

还有两种情况通常会有警告。角度大于约 120° 时，反光的影响更大：Paired 照片里这样的液滴有 59 个，平均低 12°，其中 57 个偏低。从上方看不是圆形的液滴，误差可达 30°。

使用每个角度之前，都要先检查它的结果图。

## 安装

需要 Python 3.11 或更新版本：`python --version` 显示你的版本，最新版在 [python.org](https://www.python.org/downloads/)。如果找不到 `python`，在 Windows 上试 `py`，在 macOS 或 Linux 上试 `python3`。输入命令时不要带 `$`：

```console
$ python -m pip install https://github.com/N1konikoni/dropangle/archive/refs/heads/main.zip
```

装好后如果找不到 `dropangle`，改用 `python -m dropangle`。

## 第一个结果

把照片（PNG、JPEG、BMP 或 TIFF）放进名为 `photos` 的文件夹。手头没有照片的话，可以把[这张](https://raw.githubusercontent.com/N1konikoni/dropangle/main/benchmark/images/al-8ul-2.png)和[这张](https://raw.githubusercontent.com/N1konikoni/dropangle/main/benchmark/images/cfrp-4ul-3.png)存进去。在 `photos` 所在的文件夹打开终端（Windows 上是 PowerShell），输入：

```console
$ dropangle measure photos --out results.csv --overlays overlays
```

```text
image              left   unc    right   unc     mean  warnings
al-8ul-2.png      78.53   1.1    79.28   0.8    78.91
cfrp-4ul-3.png    73.45   1.3    74.35   1.3    73.90
no pixel scale: gravity was fitted to each drop's shape and no sizes are given; --scale, --volume-ul or --needle-mm add them
2 of 2 images measured; angles in degrees, method auto, for water (name another with --liquid); results in results.csv; overlays in overlays
```

`unc` 是它前面那个角度的不确定度，单位是度。`results.csv` 可以用 Excel 打开，每张照片一行。`overlays` 里有每张照片的[结果图](docs/overlay.png)。请在图上确认绿线落在基底上，橙色点落在液滴与基底相接处。红框列出警告；灰框列出说明，不必担心。

如果知道液滴的体积，请一并给出。这样 dropangle 就知道重力把液滴压扁了多少，还会给出液滴的尺寸。把尺寸和实际液滴比一比，可以发现输错的体积或比例尺。

```console
$ dropangle measure photos/al-8ul-2.png --volume-ul 8
```

```text
image            left   unc    right   unc     mean  base_mm  height_mm   vol_ul  warnings
al-8ul-2.png    77.15   0.8    77.94   0.6    77.54    3.757      1.319    8.000
1 of 1 images measured; angles in degrees, method auto, for water (name another with --liquid)
```

如果液体不是水，要写明，例如 `--liquid diiodomethane`。如果某张照片测不出来，表格里会写明原因，[使用指南](docs/guide.md#when-a-photo-fails)（英文）说明该怎么办。

## 在 Python 里使用

```python
import dropangle

m = dropangle.measure("photos/al-8ul-2.png", volume_ul=8)
print(f"left {m.left.angle_deg:.1f} ± {m.left.uncertainty_deg:.1f}, right {m.right.angle_deg:.1f} ± {m.right.uncertainty_deg:.1f} degrees")
print(f"base {m.base_width_mm:.2f} mm, height {m.height_mm:.2f} mm")
print("reasons to doubt it:", m.warnings or "none found")
```

```text
left 77.1 ± 0.8, right 77.9 ± 0.6 degrees
base 3.76 mm, height 1.32 mm
reasons to doubt it: none found
```

## 更多内容

以下文档都是英文：

- [使用指南](docs/guide.md)：怎么拍照片、全部选项、一张照片里的多个液滴、用鼠标标出基线、Python。
- [结果说明](docs/results.md)：不确定度、每种警告和 CSV 每一列的含义，以及怎样在报告里写接触角。
- [表面自由能](docs/surface-energy.md)：OWRK、Wu、van Oss-Chaudhury-Good 和 Neumann 方法。
- [精度报告](docs/accuracy.md)：全部测试结果，以及怎样重复这些测试。
- [更新记录](CHANGELOG.md)

如果某个角度看起来不对，请[附上照片反馈](CONTRIBUTING.md#report-a-wrong-angle)，用中文写也可以。

## 引用与许可证

引用 dropangle 时，可以用 GitHub 页面上的 “Cite this repository” 按钮，或者 [CITATION.cff](CITATION.cff)。代码采用 MIT 许可证。`benchmark/` 里的照片和手工测量的角度采用 [CC BY 4.0](benchmark/LICENSE.md)。公开数据集各有自己的许可证，不包含在本仓库里。
