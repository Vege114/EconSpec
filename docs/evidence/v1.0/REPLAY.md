# EconSpec 1.0 研究复算

使用 Python 3.11 或以上版本和 EconSpec 1.0.0。打开 index.html 阅读报告。
在安装了 EconSpec 的环境中，从研究包的上级目录运行以下命令，将 STUDY 替换为本目录名。

```sh
python3 -m econspec replay STUDY/study.json
python3 -m econspec verify-study STUDY
python3 -m econspec research STUDY/plan.json --output NEW_STUDY
```

已核验的证明记录需要 Lean 4.24.0。未核验的包可给 verify-study 增加 --check。
如果收到的是网页下载的 ZIP，直接运行 `python3 -m econspec verify-study econspec-study.zip`。
重放使用随包模板重建证明，不执行记录中保存的代码。请核对来源、税制和福利口径。

## 结果约定

- `delta_d` 与 `delta_W` 分别是共享量和福利相对于同参数无补贴市场的变化。
- `gap_gain` 为基准绝对差距减去补贴后绝对差距。正值表示更接近社会最优。
- `sharing_slope` 是局部导数的符号判据，数值本身不能解释为导数大小。
- `joint` 同时检查研究计划指定的共享标准与福利提高。空白表示基准点、变化接近容差或未求解。
- `study.json` 的 answer 检查是否存在同时改善的样本，claim 检查所有正补贴样本是否都改善。
  两者只覆盖给定网格。零补贴作为参照，不参加量词判断。
