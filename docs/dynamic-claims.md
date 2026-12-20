# 养老金缴费率提高后，谁受益？

“提高缴费率总会损害第 0 期出生者”有反例。把现收现付缴费率从 10% 永久提高到 15%，固定每名劳动者的初始资本为 8，只改变资本产出弹性。下表各项是相对原制度的消费等价变化。

| 弹性 | 初代退休者 | 第 0 期出生 | 稳态代表代 |
| ---: | ---: | ---: | ---: |
| 1/6 | +5.776% | +1.565% | +0.464% |
| 1/5 | +5.557% | +0.967% | −0.433% |
| 0.25 | +5.198% | +0.194% | −1.699% |
| 0.27 | +5.047% | −0.083% | −2.188% |
| 1/3 | +4.545% | −0.864% | −3.705% |

**把命题限于本例的五个点**，第 0 代在 0.27 和 1/3 受损，在另外三个取值受益。第 0 代既承担缴费，又在退休时享受给付。改革还改变次期资本、工资与储蓄回报。稳态代表代面对的资本存量已经调整，符号可以与改革当期出生者相反。这些是教学参数下的结果。

## 复查一项结论

在仓库根目录运行以下命令。前两步重做搜索，最后一步核对随版本保存的结果。

```sh
python3 -m econspec claim examples/pension_claim.json --record > scan.json
python3 -m econspec replay scan.json
python3 -m econspec replay docs/evidence/v2.2/pension.json
```

[输入](../examples/pension_claim.json)保存自然语言猜想和机器可检验的比较。MCP 的 `test_proposition` 与 `export_proposition` 直接接收同一对象。按下列顺序阅读[完整记录](evidence/v2.2/pension.json)中的 `result`。

1. `conjecture` 保留原句。实际检验由 `comparison` 中的量词、对象、比较方向、关系和指标决定。改动原句时需要同步修改这些字段。
2. `points` 逐点列出福利、最大一生预算核验误差与判定。`witness` 保存按弹性递增遇到的首个反例 1/6，另可从 `points[1]` 读出 1/5 的稳态反转。`revision` 只列已核实的取值。
3. 在相邻且成功求解的异号点间二分。`boundaries[0].endpoints` 保存两端参数、完整的基准与改革路径、[一生预算](../econspec/controls/lifetime.py)和原均衡条件的残差。重放会对保存的候选再做回代。数值夹逼区间约为 [0.26390327454, 0.26390327513]，中点约 0.263903275。福利差落入 `tolerance` 时不给网格点断言。区间宽度由 `precision` 控制。
4. `unsolved` 与 `unresolved_intervals` 保留失败点和相邻缺口。程序不会跨越失败点推断变号。未找到反例也不能据此把命题推广到整个参数域。

### 区间证据与证明各覆盖什么

- [连续区间](pension-interval.md)由 `domain.enclose=true` 启用。程序直接从均衡条件对闭区间做向外舍入。33 段中 21 段严格为正、11 段严格为负。其余 1 段在 `enclosure.unresolved_intervals` 中，宽度小于 $10^{-8}$。相邻的严格符号与连续性表明中间至少有一处零点，未证明唯一性。
- [Lean 证书](pension-proof.md)另在给定均衡条件下核验具体实例的福利方向。运行 `python3 -m econspec replay docs/evidence/v2.2/proof/certificate.json`，或用 `python3 -m econspec certificate examples/pension_certificate.json --check` 重新生成。这里固定弹性 1/5。证书没有覆盖数值搜索、均衡存在性、稳态方向或零点个数。单独运行 `claim` 时 `evidence_levels.lean` 始终为 `not_checked`。

## 更换观察对象

`comparison.observation` 选择观察对象，期数从 0 开始。两侧固定为 `policy` 和 `baseline`，可互换。福利变化和效用差与 0 比，反向消费等价重新选取分母。实物量直接比较两侧水平。表中给出常用搭配。

| 模型 | 观察对象 | 可用指标示例 |
| --- | --- | --- |
| [代际交叠](olg.md) | `{"birth":0}`、`"steady"` | `consumption_equivalent`、`delta_W`、`W`、`retirement_consumption` |
| 代际交叠 | `"initial_old"`、`{"period":1}` | 前者可比较剩余消费的消费等价，后者可比较当期 `capital`、`wage`、`benefit` |
| [Ramsey](ramsey.md) | `{"period":4}`、`"lifetime"`、`"steady"` | 当期 `investment`、终身 `W`、末期生产率对应的稳态 `capital` |
| [知识积累](knowledge-growth.md) | `{"period":4}`、`"lifetime"`、`"steady"` | 当期 `innovation_compute`、终身 `W`、尾部 `long_run_growth` |

例如要比较稳态福利，把 `observation` 改为 `"steady"`，令 `domain.enclose=false` 并同步修改猜想。连续区间目前只适用于按弹性比较第 0 代改革相对基准的消费等价。动态网格限 201 点、4,800 个点期组合，含二分和端点复核最多求值 512 次。参见[通用命题接口](propositions.md)。
