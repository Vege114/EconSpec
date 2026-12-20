# 从一句养老金问题到逐代报告

[网页](http://127.0.0.1:8765/ask) · [已核对的七个文件](evidence/v2.1/pension/) · [模型与假设](olg.md) · [复核推导](macro-checks.md)

```sh
python3 -m econspec ask "养老金缴费率从 10% 提高到 15%，哪一代受益？" > draft.json
python3 -m econspec serve --open --page ask
```

第一条命令仅起草。第二条是可选的本机交互入口，打开后核对模型、修改输入，逐项勾选确认。CLI、网页和 MCP 共用本地规则，不需要 API 密钥。也可以用英文提问，例如 `Who gains if the pension contribution rate rises from 10% to 15%?`。

## 确认前请检查四件事

草案从提问中读出基准税率 `1/10` 和改革税率 `3/20`，在 `provenance` 中记录原词。推荐了模型库的 `generations`，因为退休消费既取决于给付，也取决于年轻一代改变储蓄之后的回报率。两期模型可以分开计算初代退休者、改革后每个出生队列和两个稳态的代表代。

1. 当期缴费是否全部用于给当期退休者发养老金？
2. 两套制度是否从第 0 期开始，具有相同的初始人均资本与初代老人资产？
3. 是否采用永久不变的缴费率和完全预见？
4. 是否用消费等价变化衡量受益，初代老人仅比较余生？

这些是待确认条件。其余技术和偏好参数采用示例值。检查 `model.parameters` 与 `model.periods`，必要时直接修改。没有说明两个缴费率时，待填写的值为 `null`。分阶段、发债、个人账户、延迟退休和临时改革需要不同的模型。原问题要求这些机制时，即使手动改动草案状态，程序也会拒绝执行。一个百分比变化量不自动解释成新的缴费率。

本地识别只覆盖有限的中英文句式。问题中的未识别细节可能没有进入草案。请对照原话检查来源和模型。要比较新设定，可以在问题中写明 `alpha=1/5`，或者手动修改 `model.parameters.alpha`。仅在接受上述条件后执行以下任一条。

```sh
python3 -m econspec ask --draft draft.json --confirm --record > pension.json
python3 -m econspec ask --draft draft.json --confirm --output output/pension
python3 -m econspec replay pension.json
python3 -m econspec verify-report output/pension
```

第一条输出可复算记录。省略 `--record` 时返回求解结果。第二条新建离线目录，包含 `index.html`、`paths.csv`、`welfare.csv`、`model.json`、`review.json`、`equations.json` 和 `record.json`。其中 `review.json` 保存原问题、示例默认值、识别结果、初稿、确认值与逐字段修改。变更按经济数值比较，等值分数不计为改参。复算重新起草、核对假设并求解两条路径，逐字节检查各份文件。

默认资本产出弹性为 1/3，初代退休者的消费等价变化约为 +4.545%，第 0 期出生者为 −0.864%，稳态代表代为 −3.705%。各行的福利定义和时段不同，不能相加。结果限于教学参数，未按任何地区的养老金数据校准。

## 换一个问题

- 对明确的私人目标，如 `最大化 -(x-2)**2，约束 x <= 1`，程序尝试生成并校验 `economy.system` 声明。把符号视作决策是一项假设。可将 `model` 另存后交给 [compile 和 solve](system.md)。还需核对产权、参数、市场与计价。
- 对已有补贴题，`handoff` 返回相应的 `plan_growth`、`plan_policies` 或 `plan_research` 草案。还可用模型库的名称和关键词寻找示例。“投入产出”对应生产网络，“碳税”对应气候模型。多个模型共用同一机制且名称仍有歧义时，`needs_input` 提示先选模型。
- 调用 `ask` 时只传 `question` 得到草案。经用户审阅后，将原 `question` 和 `review` 交给 `export_ask`，后者包含 `model`、`assumptions`、`confirmed: true`。避免让客户端未经审阅自动确认。确认表示接受本次研究假设，复算不能验证确认者身份。
