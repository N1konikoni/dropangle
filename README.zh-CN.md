# dropangle

[![tests](https://github.com/N1konikoni/dropangle/actions/workflows/tests.yml/badge.svg)](https://github.com/N1konikoni/dropangle/actions/workflows/tests.yml)

[English](README.md) | 简体中文

从侧面给液滴拍张照片，dropangle 就能量出它的接触角（座滴法，sessile drop）。测一张行，测整个文件夹也行。左右两侧分开算，各带一个不确定度；结果可能不准时会有警告，量的是哪里也会画在照片上，方便核对。一张照片里有好几滴，可以一起测；测过几种液体，还能算固体的表面自由能。Windows、macOS、Linux 都能用。

**[先在浏览器里试试](https://n1konikoni.github.io/dropangle/?lang=zh)**，不用安装，也可以直接测自己的照片。照片就在你自己的电脑上处理，不会上传。

[![在线演示：先测三张示例照片，再测一张自己的](docs/demo.gif)](https://n1konikoni.github.io/dropangle/?lang=zh)

## 有多准

合成图像的角度事先就知道，误差可以直接算。在两个公开数据集上，单侧角度的误差是：

| 合成图像 | 平均误差 | 对比 |
|---|---|---|
| SOREC 的 290 张，20 到 170° | **0.62°** | SOREC 自带的程序 1.93°，圆拟合 7.32° |
| Alkhalid 的 100 张，20 到 160°（有一张没测出来） | **0.24°** | 圆拟合 3.03° |

这些角度里有 99 %，误差在不确定度的两倍以内。

真实照片没有标准答案，只能跟别的方法比。别的方法自己也有误差，所以下面的差异不全是 dropangle 的：

| 照片 | 测出来的 | 平均差多少 |
|---|---|---|
| 水，59 到 79°，就是这个仓库里的照片 | 42/42 | 跟 ImageJ 里手工画的差 2.3°（`--method circle` 只差 0.8°，不过它的参数就是照着这批照片选的） |
| 水和二碘甲烷，多种固体（Haze） | 196/267，没测出来的大多是一张里有好几滴 | 跟 ImageJ 的椭圆拟合差 5.3° |
| 四种液体，POM 和 PTFE | 92/96 | 跟接触角测量仪差 5.2° |
| 水，大多在 90 到 180°，液滴根部有反光（Paired） | 69/80 | 跟 SmartDrop 软件差 12.5° |

在真实照片上，差异经常比标出来的不确定度还大。一部分原因是手工画的角度和圆拟合都没算重力。各个角度段的结果、差异是怎么来的、目前知道的所有弱点，都写在[精度报告](docs/accuracy.md)里（英文）。

## 什么时候别信它

下面这几种情况，角度可能是错的，**却看不到警告**：

- **相机是俯拍的。** 多数角度会偏低。往下斜 2°，最多低 7°；斜到 6°，会低 22 到 29°。
- **液体选错了**，或者忘了选（默认是水）。体积已知时，同一滴按水算是 77.5°，按二碘甲烷算就成了 87.2°。
- **基线是手动画的**，照片里又看不到基底边缘，程序没法帮你核对。基线就是基底表面那条线。
- **液滴根部（和基底接触的地方）被反光盖住了，或者液滴是半透明的。** 这时多半会有警告，但也有漏掉的。有一张公开照片低了 18°，就没有警告。

还有两种情况，一般会有警告。角度超过 120° 左右以后，反光的影响更大：Paired 里有 59 滴是这样，平均低了 12°，其中 57 滴偏低。另外，从上往下看不圆的液滴，可能差到 30°。

每个角度在用之前，都先对着结果图检查一遍。

## 安装

需要 Python 3.11 或更新的版本。输入 `python --version` 能看到自己是哪个版本，没装或者太旧就去 [python.org](https://www.python.org/downloads/) 下载。提示找不到 `python` 的话，Windows 上换成 `py`，macOS 和 Linux 上换成 `python3`。命令前面的 `$` 不用输：

```console
$ python -m pip install https://github.com/N1konikoni/dropangle/archive/refs/heads/main.zip
```

装完要是提示找不到 `dropangle`，就用 `python -m dropangle` 代替。

## 先跑一遍

建一个文件夹叫 `photos`，把照片放进去，PNG、JPEG、BMP、TIFF 都行。手头没有照片，就先存[这张](https://raw.githubusercontent.com/N1konikoni/dropangle/main/benchmark/images/al-8ul-2.png)和[这张](https://raw.githubusercontent.com/N1konikoni/dropangle/main/benchmark/images/cfrp-4ul-3.png)。然后在 `photos` 所在的文件夹打开终端（Windows 上用 PowerShell），输入：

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

`unc` 是它前面那个角度的不确定度，单位也是度。`results.csv` 可以用 Excel 打开，一张照片一行。`overlays` 里是每张照片的[结果图](docs/overlay.png)，主要看两点：绿线有没有压在基底上，橙色的点是不是正好在液滴和基底相接的地方。红框里是警告；灰框里只是说明，不用担心。

知道液滴体积的话，最好也填上。这样 dropangle 就知道重力把液滴压扁了多少，还会算出液滴的尺寸。拿这个尺寸跟实际的液滴比一比，体积或比例尺输错了就能看出来。

```console
$ dropangle measure photos/al-8ul-2.png --volume-ul 8
```

```text
image            left   unc    right   unc     mean  base_mm  height_mm   vol_ul  warnings
al-8ul-2.png    77.15   0.8    77.94   0.6    77.54    3.757      1.319    8.000
1 of 1 images measured; angles in degrees, method auto, for water (name another with --liquid)
```

测的不是水，就要写明是什么，比如 `--liquid diiodomethane`。哪张没测出来，表格里会写原因，怎么处理见[使用指南](docs/guide.md#when-a-photo-fails)（英文）。

## 在 Python 里用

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

## 其他文档

下面这些都是英文的：

- [使用指南](docs/guide.md)：怎么拍照片、所有选项、一张照片有好几滴怎么测、用鼠标标基线、Python 用法。
- [结果说明](docs/results.md)：不确定度、每种警告、CSV 每一列是什么意思，以及报告里该怎么写接触角。
- [表面自由能](docs/surface-energy.md)：OWRK、Wu、van Oss-Chaudhury-Good 和 Neumann。
- [精度报告](docs/accuracy.md)：所有测试结果，还有怎么自己重跑一遍。
- [更新记录](CHANGELOG.md)

觉得哪个角度不对，请[把照片发过来](CONTRIBUTING.md#report-a-wrong-angle)，用中文说就行。

## 引用和许可证

要引用的话，点 GitHub 页面上的 “Cite this repository”，或者直接用 [CITATION.cff](CITATION.cff)。代码是 MIT 许可证。`benchmark/` 里的照片和手工测的角度是 [CC BY 4.0](benchmark/LICENSE.md)。公开数据集各有各的许可证，没有放进这个仓库。
