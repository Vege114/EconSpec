# 测试与发行复验

在仓库根目录或解压后的源码包根目录运行以下命令。日常测试只需要 Python 3.11 及以上版本。构建、Lean 核验和网页测试分别需要额外工具。

## 只用标准库

```sh
python3 -m venv --without-pip tmp/stdlib
tmp/stdlib/bin/python tools/check_distribution.py --stdlib
```

这一步运行 `tests/test_*.py` 中的核心测试。缺少可选工具时，只允许跳过明确要求 MCP 或 Lean 的测试。要单独排查某个模块，可以运行 `python3 -m unittest -v tests.test_release`。

[三路径试验](trials.md)的评分、题面指纹和归档程序检查均在标准库测试内。安装 Lean 后，联测还会重跑六份已审阅的程序。独立计时和冻结引擎的使用方式见[试验资料](evidence/v1.4/)。

[第二轮配对试验](evidence/protocol-v2/README.md)另用 `python3 -B -m unittest tests.test_trial_publication` 核对匿名包、盲锁、摘录改动、2,160 行评分、18 份公开输出、图形、查看页、技术诊断和两族补充复核。测试不需要密钥，也不会执行第二轮的答卷或压缩包内程序。独立实现的核对命令见[复算报告](evidence/protocol-v2/replication/review.md)。研究原件、复算脚本和 PDF 随源码包发布，常规 wheel 只安装运行程序与其资源。

[25 道新题盲测](evidence/fresh25/README.md)可单独运行 `python3 -B -m unittest tests.test_fresh_results`。先核对登记校验值，再运行两套已封存的参考解，检查 100 个首次答题会话、匿名评审、配对统计与离线报告。复核不需要网络或密钥，不执行答题者提交的程序。独立复算可运行 `python3 -ISB docs/evidence/fresh25/replication/check.py`。

## 构建并检查安装包

```sh
python3 -m venv tmp/release-env
tmp/release-env/bin/python -m pip install '.[test]'
tmp/release-env/bin/python tools/check_distribution.py
```

脚本把当前源码复制到仓库外的临时目录，构建源码包，再从解压后的源码包构建 wheel。它会检查中英文入门页、[使用手册](guide.md)、截图、网页资源、模型示例和 Lean 源码，随后在新的虚拟环境中用 `--no-index --no-deps` 安装 wheel，运行已安装的 `econspec` 命令。复验会执行入门示例，检查转移后的相对价格、限期补贴下的长期增长率，并新建和复核一份四文件的跨期报告。安装包验证不依赖仓库中的可编辑安装。

默认检查重放 v0.3 的两个留出实验、v0.7 基准及 v1.0 研究记录，并导出和复验一个新的离线 ZIP。还会逐文件复核 v1.1 的两个政策报告，在安装后的环境中用独立程序比对 361 个网格点和 63 项预算结果。v1.2 增加组合政策与家庭记录、财政组合与筹资报告的安装后重放。v1.3 再重放自定义系统、双寡头、生产网络、两种贸易和品种进入六份记录。v1.4 检查安装包中的模型库输入，并核对三路径试验的归档评分。v1.5 核对[区间报告](evidence/v1.5/)的三个文件，并独立复核 66 个子区间。启用 Lean 时重放满额补贴和区域覆盖两份证明。v2.0 在干净环境逐文件核对[三套动态报告](evidence/v2.0/)，以独立家庭预算复核 128 种研发日历，启用 Lean 时也重放长期增长证明。默认导出的新研究包证明状态应为 `unchecked`。已安装 [Lean 4.24.0](../formal/README.md) 时，可运行以下命令复验原始研究包和新包。

```sh
tmp/release-env/bin/python tools/check_distribution.py --check-lean
```

两个包都应返回 `reproduced` 和 `proof = checked`，包含 15 个文件、60 个通过核验的样本和 14 个同时改善的样本。复验失败时命令返回非零状态。

## 完整联测与发行物

沿用上一步创建的虚拟环境。准备好 `formal/lean-toolchain` 指定的 Lean，并确保 `lean` 在 PATH 或当前 Python 解释器旁。首次安装依赖和 Chromium 需要联网或使用本地镜像。Linux 上可按 [Playwright 的 CI 指南](https://playwright.dev/python/docs/ci) 给安装命令加 `--with-deps`。

```sh
tmp/release-env/bin/python -m pip install '.[test,mcp,browser]'
tmp/release-env/bin/python -m playwright install chromium
tmp/release-env/bin/python tools/check_distribution.py --full --output dist/verified
```

`--full` 先运行全部源码测试，包含 MCP stdio、Lean 内核和自动发现的 `tests/*browser.py`。浏览器仅访问临时本机服务和离线报告。任何测试跳过均视为失败。随后执行与 `--check-lean` 相同的安装包检查。

`--output` 可省略。指定时请使用新目录。全部检查通过后，脚本保留带当前版本号的源码包和 wheel。启用 `--check-lean` 或 `--full` 时，还会保留经过 Lean 核验的研究 ZIP。脚本不上传文件。

仓库的 GitHub Actions 工作流在分支推送、拉取请求及手动触发时运行。推送标签不会重复触发。标准库任务覆盖 Python 3.11 至 3.15，完整联测使用 Python 3.11 和固定版本的 Lean。更新 Lean 时请同步调整 `formal/lean-toolchain` 和工作流中的 [Linux 发行包及其校验值](https://github.com/leanprover/lean4/releases/expanded_assets/v4.24.0)。
