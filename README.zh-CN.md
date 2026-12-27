# dropangle

[![tests](https://github.com/N1konikoni/dropangle/actions/workflows/tests.yml/badge.svg)](https://github.com/N1konikoni/dropangle/actions/workflows/tests.yml)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25616898.svg)](https://doi.org/10.5281/zenodo.25616898)

[English](README.md) | 简体中文

基于座滴法（sessile drop）的接触角测量工具。从液滴侧视图像中提取轮廓和基线，计算左右两侧接触角，并给出不确定度、异常警告和标注图。支持批量处理和单幅图像中的多液滴测量，可由多种液体的接触角计算固体表面自由能。适用于 Windows、macOS 和 Linux。

**[在线演示](https://n1konikoni.github.io/dropangle/?lang=zh)**：无需安装，可直接测量自己的图像。图像在浏览器本地处理，不上传。

[![在线演示](docs/demo.zh-CN.gif)](https://n1konikoni.github.io/dropangle/?lang=zh)

## 精度

合成图像的接触角已知，可直接计算误差。两个公开数据集上单侧角度的误差如下：

| 合成图像 | 平均误差 | 对比方法 |
|---|---|---|
| SOREC，290 张，20～170° | **0.62°** | SOREC 自带程序 1.93°，圆拟合 7.32° |
| Alkhalid，100 张，20～160°（一张未测出） | **0.24°** | 圆拟合 3.03° |

99 % 的角度误差在不确定度的两倍以内。

实拍图像没有已知的真实角度，下表为与其他方法的平均差异，其中包含对比方法自身的误差：

| 实拍图像 | 测得数量 | 平均差异 |
|---|---|---|
| 水，59～79°，本仓库数据 | 42/42 | 与 ImageJ 手动测量相差 2.3°（`--method circle` 为 0.8°，其参数由这批图像选定） |
| 水和二碘甲烷，多种固体表面（Haze） | 196/267，未测出的多为多液滴图像 | 与 ImageJ 椭圆拟合相差 5.3° |
| 四种液体，POM 和 PTFE | 92/96 | 与接触角测量仪相差 5.2° |
| 水，多数为 90～180°，液滴底部有强光（Paired） | 69/80 | 与 SmartDrop 软件相差 12.4° |

实拍图像上的差异常大于所给不确定度。第一行的差异随液滴体积增大。手动测量值与圆拟合一致，而圆拟合未考虑重力，因此重力可以解释这一增长的大部分。其余差异的来源尚未确定，不能排除 dropangle 自身的误差。各角度区间的结果、差异分析和已知弱点见[精度报告](docs/accuracy.md)（英文）。

## 局限性

以下情况可能得到错误角度，且**不产生警告**：

- **相机俯视基底。** 多数角度偏低：俯角 2° 时最多偏低 7°，俯角 6° 时偏低 22～29°。仅当图像中能分辨液滴底部的前缘时，才会产生警告。
- **液体选择错误**，或未指定液体（默认为水）。24 张已知体积的二碘甲烷小液滴图像按水计算，角度平均变化 3.5°，且没有新的警告。仅当液滴较大且两种液体性质相差较大时，才会产生警告。
- **手动指定基线**，而图像中没有可供核对的基底边缘。
- **液滴底部被强光遮挡，或液滴半透明。** 多数情况有警告，但并非全部。公开数据中有一张图像偏低 18° 而无警告。

另有两种情况通常会产生警告。角度超过约 120° 时，强光的影响更大：Paired 数据集中此类液滴有 59 个，平均偏低 12°，其中 57 个偏低。俯视轮廓非圆形的液滴，误差可达 30°。

使用结果前，应逐一检查标注图。

## 安装

需要 Python 3.11 及以上版本。可用 `python --version` 查看当前版本，从 [python.org](https://www.python.org/downloads/) 下载。如提示找不到 `python`，Windows 下改用 `py`，macOS 和 Linux 下改用 `python3`。命令前的 `$` 无需输入：

```console
$ python -m pip install dropangle
```

如提示找不到 `dropangle` 命令，改用 `python -m dropangle`。

## 快速开始

将图像（PNG、JPEG、BMP 或 TIFF）放入 `photos` 文件夹。也可下载两张示例图像：[铝合金表面](https://raw.githubusercontent.com/N1konikoni/dropangle/main/benchmark/images/al-8ul-2.png)、[碳纤维复合材料表面](https://raw.githubusercontent.com/N1konikoni/dropangle/main/benchmark/images/cfrp-4ul-3.png)。在 `photos` 所在目录打开终端（Windows 下为 PowerShell），运行：

```console
$ dropangle measure photos --out results.csv --overlays overlays
```

```text
image              left   unc    right   unc     mean  warnings
al-8ul-2.png      78.53   1.2    79.28   0.9    78.91
cfrp-4ul-3.png    73.45   1.4    74.35   1.5    73.90
no pixel scale: gravity was fitted to each drop's shape and no sizes are given; --scale, --volume-ul or --needle-mm add them
2 of 2 images measured; angles in degrees, method auto, for water (name another with --liquid); results in results.csv; overlays in overlays
```

`unc` 为前一列角度的不确定度，单位为度。`results.csv` 可用 Excel 打开，每张图像一行。`overlays` 中为每张图像的[标注图](docs/overlay.png)，应确认绿色基线与基底重合，橙色接触点位于液滴与基底的交点。红框为警告，灰框为说明，无需处理。

已知液滴体积时，应一并给出，用于计算重力对液滴形状的影响，并得到液滴尺寸。将所得尺寸与实际液滴对比，可发现体积或比例尺的输入错误。

```console
$ dropangle measure photos/al-8ul-2.png --volume-ul 8
```

```text
image            left   unc    right   unc     mean  base_mm  height_mm   vol_ul  warnings
al-8ul-2.png    77.15   0.8    77.94   0.6    77.54    3.757      1.319    8.000
1 of 1 images measured; angles in degrees, method auto, for water (name another with --liquid)
```

液体不是水时需指定，例如 `--liquid diiodomethane`。测量失败的原因列在表格中，处理方法见[使用指南](docs/guide.md#when-a-photo-fails)（英文）。

## Python 调用

```python
import dropangle

m = dropangle.measure("photos/al-8ul-2.png", volume_ul=8)
print(f"left {m.left.angle_deg:.1f} ± {m.left.uncertainty_deg:.1f}, right {m.right.angle_deg:.1f} ± {m.right.uncertainty_deg:.1f} degrees")
print(f"base {m.base_width_mm:.2f} mm, height {m.height_mm:.2f} mm")
print("reasons to doubt it:", m.warnings or "none found")
```

输出：

```text
left 77.1 ± 0.8, right 77.9 ± 0.6 degrees
base 3.76 mm, height 1.32 mm
reasons to doubt it: none found
```

## 文档

以下文档均为英文：

- [使用指南](docs/guide.md)：图像拍摄、命令选项、多液滴测量、鼠标指定基线、Python 接口
- [结果说明](docs/results.md)：不确定度、各项警告、CSV 各列的含义，以及接触角的报告方法
- [表面自由能](docs/surface-energy.md)：OWRK、Wu、van Oss-Chaudhury-Good 和 Neumann 方法
- [测量原理](docs/method.md)：算法原理和设计依据
- [精度报告](docs/accuracy.md)：全部测试结果、与同类软件的对比和复现方法
- [更新日志](CHANGELOG.md)

如发现测量结果有误，请[提交图像反馈](CONTRIBUTING.md#report-a-wrong-angle)，中英文均可。

## 引用与许可证

引用格式见 GitHub 仓库页面的 “Cite this repository” 或 [CITATION.cff](CITATION.cff)。DOI 为 [10.5281/zenodo.25616898](https://doi.org/10.5281/zenodo.25616898)，始终指向最新版本。代码采用 MIT 许可证。`benchmark/` 中的图像和手动测量数据采用 [CC BY 4.0](benchmark/LICENSE.md)。公开数据集遵循各自的许可证，不包含在本仓库中。
