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

## 查找论文个案和逐题对照

另可按[收件后、揭盲前固定的顺序](evidence/protocol-v2/examples-method.md)，从同一目录生成论文补充材料。需额外读取 `coverage.csv`。在已核对的输入上运行以下命令。

```sh
python3 -I -S -B tools/trial_supplement.py rebuilt --output supplement
python3 -I -S -B tools/trial_supplement.py rebuilt --output supplement --check
python3 -B -m unittest tests.test_trial_supplement
```

| 输出 | 怎样核对 |
| --- | --- |
| `matched.svg` | 每行是一个完整题族。按题号排列，左右两个区块中的同一列对应同一题。仅 B 通过的对数减去仅 A 通过的对数，再除以 20，得到该题族对比。故障也保留在图中。 |
| `examples.csv` | 十个标签各有一行。数量为零时保留空栏。把入选的 `run` 贴入查看页即可核对同题同系统的三份交付。 |
| `conditions.csv` | 按系统及定理适用性核对 C 组。满足前序检查的数量 `prior_met` 等于首次通过数，加上首个未过项为独立核验或定理检查的数量。该加总只能说明现有答卷还缺哪些证据。 |

这三份材料只用于解读结果。生成器复核配对表和分母，不能替代从原始交付执行的[完整复核](trial-release.md)。使用合成资料时同样要加 `--synthetic` 并存放在单独目录。合成图有文字标识，CSV 沿用相同格式。
