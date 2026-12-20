# 从主比较查到同题配对

正式资料揭盲并完成[复算包核验](trial-release.md)后，使用 Python 3.11 以上版本，从仓库根目录运行以下命令。这里的 `rebuilt` 指向核验程序新建的输出目录。

```sh
python3 -I -S -B tools/trial_reader.py rebuilt --output reader.html
python3 -I -S -B tools/trial_reader.py rebuilt --output reader.html --check
python3 -B -m unittest tests.test_trial_reader
```

第一条命令新建单文件网页，第二条仅核对字节。生成器与同名 HTML 模板需要放在同一目录。合成演练须单独存放，生成和核对时都加 `--synthetic`。测试全部使用合成资料。

直接在浏览器打开网页即可。关闭脚本仍可阅读完整题主比较和分系统通过率。启用脚本后，可以切换题层、系统和对比，选中题族，再筛选仅一侧通过的配对。展开任一行可查看 A、B、C 的作答状态、首项未过的检查和完整 `run`。输入完整题号可定位同题的两套系统，输入 `run` 可定位一套系统内的三份交付。按 `run` 在复算包的 `deliveries.json` 与重建的 `reviewed.json` 核对原件与评审。原件应作为不可信数据查阅。

生成器仅从 `sessions.csv` 提取匿名编号、题层、题族序号、系统、组别和固定结果标签。它核对 2,160 个会话与全部配对，用[原分析函数](../tools/protocol_v2.py)重算差异、近似区间及逐一删族范围，并核对 `main.csv`、`paired.csv`、`families.csv`、`discordance.csv` 的相关列。它不能鉴别档案来源，也不重新评分。网页独立于[预定图表](trial-tables.md)，无需放入原复算包。筛选只用于查阅，完整题合并 B−A 始终为唯一主比较。
