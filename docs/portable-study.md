# 把研究包和复算工具一起交付

[离线打包器](../econspec/portable_study.py)将[研究包](research-package.md)、构建它的 `research_package.py` 和对应版本的纯 Python wheel 放入一个 ZIP。接收方有带 `venv` 和 `pip` 的 Python 3.11 或更高版本即可复算，无须仓库或网络。ZIP 内的中文说明给出实际 wheel 文件名、清单摘要和可直接运行的命令。

## 用已安装的命令行打包

从 v3.0 起，生成、复验和打包可在同一个已安装的环境完成。先确认要用的 wheel、版本和来自发行方的 SHA-256。把它们分别放入 `WHEEL` 和 `WHEEL_SHA256`。在新目录中准备可编辑的 `study.json`。例如，可复制[接驳车声明](evidence/v3.0/study.json)试用。

```sh
econspec study build study.json --output bundle
```

记录输出的 `manifest_sha256`，赋值给 `MANIFEST_SHA256`，由可信方独立留存。复验成功后打包。

```sh
econspec study verify bundle --manifest-sha256 "$MANIFEST_SHA256"
econspec study pack bundle --manifest-sha256 "$MANIFEST_SHA256" \
  --wheel "$WHEEL" --wheel-sha256 "$WHEEL_SHA256" --output study.zip
```

`pack` 在封装前用当前安装再次重放，并自动选用安装包自带的独立复算脚本。核对返回的 `runner_sha256`、`archive_sha256` 和版本。手中若是已经封存的历史实验，保留它的原版工具和 wheel。例如[接驳车原始包](shuttle.md)固定在 v2.6.0。

## 使用独立脚本打包

先用冻结环境中的可信工具执行 `research_package.py build` 和 `verify`，保留原始目录。将以下三个 SHA-256 分别登记在包外，均用 64 位小写十六进制值。

| 参数 | 绑定对象 |
| --- | --- |
| `--manifest-sha256` | 研究包生成时返回的 `manifest_sha256`，对应 `bundle/manifest.json` 的原始字节 |
| `--runner-sha256` | 执行构建的可信 `research_package.py` 文件，必须与研究包清单内的 `tool_sha256` 相同 |
| `--wheel-sha256` | 已审核并冻结的 `econspec-X.Y.Z-py3-none-any.whl` 原件 |

将环境变量 `WHEEL` 设为该 wheel 的路径，`WHEEL_SHA256`、`MANIFEST_SHA256`、`RUNNER_SHA256` 设为先前登记的摘要。打包时只需 Python 标准库。下面假设研究目录为 `bundle`，复算工具保存在 `econspec`。

```sh
python3 -I -S econspec/portable_study.py \
  --study ./bundle \
  --wheel "$WHEEL" \
  --runner ./econspec/research_package.py \
  --wheel-sha256 "$WHEEL_SHA256" \
  --manifest-sha256 "$MANIFEST_SHA256" \
  --runner-sha256 "$RUNNER_SHA256" \
  --output ./study.zip
```

输出位置须在研究目录之外，父目录须已存在。工具先校验全部输入，再独占创建新文件，不覆盖旧包。成功时报告 `status=packed`、`archive_sha256`、`archive_bytes`、`checksums_sha256`、普通文件数、引擎版本和三项输入摘要。校验失败时退出码为 2。通过独立可信渠道传递 ZIP 的 `archive_sha256` 和三项登记值。若只从待验文件自身取得摘要，就无法识别整套材料被一起替换的情况。

Python 接口为 `econspec.portable_study.build(study, wheel, runner, output, *, wheel_sha256, manifest_sha256, runner_sha256)`，路径接受字符串或 `Path`，返回与命令行一致的字典。

## 接收方

先把独立收到的外层 ZIP 摘要置入 `ARCHIVE_SHA256`，在空目录中核对原件。以下示例在 macOS 或 Linux 的 shell 中运行，使用标准库解压。

```sh
python3 -I - "$ARCHIVE_SHA256" <<'PY'
import hashlib, sys
from pathlib import Path
if hashlib.sha256(Path("study.zip").read_bytes()).hexdigest() != sys.argv[1]:
    raise SystemExit("ZIP 摘要不符，请停止解压")
PY
```

仅在核对无误且目标目录不存在时继续。

```sh
python3 -I -m zipfile -e study.zip unpacked
cd unpacked
shasum -a 256 -c SHA256SUMS
```

没有 `shasum` 的系统可使用 `sha256sum -c SHA256SUMS`。检查每个文件均通过，并比对 `README.md` 的三项登记摘要。然后在解压目录创建新环境。下例使用包内唯一匹配的 wheel，`MANIFEST_SHA256` 来自先前独立登记的清单。

```sh
python3 -I -m venv .venv
.venv/bin/python -I -m pip --isolated install --no-index --no-deps --no-cache-dir ./econspec-*-py3-none-any.whl
.venv/bin/python -I research_package.py verify study --manifest-sha256 "$MANIFEST_SHA256"
```

Windows 可用 `py -3` 创建环境，并将解释器路径改为 `.venv/Scripts/python.exe`，按包内说明给出完整的 wheel 文件名。建议沿用生成方登记的 Python 版本和计算平台。复算工具会重新构建、比对原始字节并逐条重放。终端 JSON 的 `status=reproduced` 表示复算一致。失败或未判定的场景也可能被原样重建。确认复算后再打开 `study/index.html`，审查假设、命题和证据范围。

## 包内容与边界

- 根目录含 `README.md`、`SHA256SUMS`、`research_package.py` 和已冻结的 wheel。`SHA256SUMS` 按路径升序覆盖除自身外的所有普通文件。报告的 `checksums_sha256` 对应清单本身。
- `study/` 原样保留固定研究文件及 `models/`、`records/`。所有场景都无法生成实验记录时，仍保留空的 `records/`。只按固定目录和合法场景文件名枚举，清单中的路径不会被用来打开文件。逐项核对大小、内容摘要和研究包格式要求的清单字节。
- 拒绝上级目录跳转、用户提供的链接路径、硬链接文件和意外成员。macOS 的系统别名 `/tmp` 和 `/var` 直接按 `/private` 下的对应目录处理。打包时应使用可信、稳定、无并发改写的工作目录。
- wheel 仅接受本项目的 `py3-none-any` 发行布局。检查包名和版本、纯 Python 标签、内部路径、重复名、链接、`RECORD` 所列成员的字节数及 SHA-256。打包器不运行外部工具、wheel 或归档中的代码，文件核验本身不能鉴定程序行为。
- ZIP 使用固定顺序、1980 年 1 月 1 日零时的时间戳、目录 0755 和文件 0644 权限。成员直接存储，避免压缩库差异。相同工具和输入字节可得到相同 ZIP，原目录名、文件修改时间和输出路径不写入归档。打包时文件与归档保存在内存中，适合常规规模的研究包。

[自动化测试](../tests/test_portable_study.py)自造交换研究包和仅用于格式检查的模拟 wheel。运行 `python3 -m unittest -v tests.test_portable_study` 可复核重复打包、篡改、链接、路径冲突以及空记录目录。实际交付时仍应按上述步骤使用登记过的真实 wheel 做一次全新环境复算。
