# 第二轮试验的离线语法手册

[试验协议](protocol-v2.md)要求在正式发题前登记可用材料。[手册构建器](../tools/trial_manual.py)只使用源码内明确列出的短页和自编输入。构建时不读取目录、文档、题库、答卷或网络，也不调用模型引擎。**全部示例都是合成的声明输入**，没有参考解、求解输出、真假标签、政策结论或评分规则。

这份说明供协调方登记与核对。受试会话只收到本组的检索接口和已选定的文档映射。不要把本页、开发仓库、完整模型库、试验说明目录或文件系统读取能力交给受试会话。

## 登记清单

在源码目录运行以下命令即可查看各组清单及规范摘要，无需安装额外依赖。

```sh
python3 tools/trial_manual.py A
python3 tools/trial_manual.py B
python3 tools/trial_manual.py C
python3 -m unittest -v tests.test_trial_manual
```

| 分组 | 配发内容 | 项数 | UTF-8 字节 | 清单 SHA-256 |
| --- | --- | ---: | ---: | --- |
| A | 空映射，禁用手册工具 | 0 | 0 | `fab45eb5e1a5153889688acbe8a3051bb17627cb725cf97175e694ef76be5355` |
| B | 索引、命令、九页主题语法及 24 个声明 | 35 | 23545 | `b27d318bde88ee67a0bbe78a9aa43e5b78613a4a13b047d95175f9cf99a73f78` |
| C | B 的逐字节相同内容，另加独立核验与 Lean 请求说明 | 37 | 26000 | `4f7943bc94749dcb8ca7e40c273e172c2ae7733c78a431c706d977c7fd6057f9` |

`manual_manifest(documents)` 返回 `{"schema":"econspec.trial.manual.v1","files":[...]}`。各条记录按相对路径升序排列，`path` 是纯字符串路径，`bytes` 是正文包含末尾换行在内的 UTF-8 字节数，`sha256` 是这些字节的 SHA-256 十六进制摘要。由 `json.dumps(manifest, sort_keys=True, ensure_ascii=False, separators=(",",":"), allow_nan=False)` 生成清单文本，再对 UTF-8 编码求 SHA-256。命令行最外层的组名与排版不参与清单摘要。

在外部登记表中分别保留分组、清单与其摘要，同时登记引擎版本和可用工具。发题时核对原先登记的摘要。仅凭现场重新计算出的值无法证明清单在发题前已经锁定。

```python
from tools.trial_manual import build_manual, manual_digest, manual_manifest

documents, fingerprint = build_manual(arm)
if fingerprint != registered_digest or manual_digest(documents) != registered_digest:
    raise ValueError("The assigned manual differs from the registered version")
manifest = manual_manifest(documents)
```

每次调用生成一份新字典。将这一份 `documents` 直接传给会话的同名参数。对话端仅按字典中的精确键取值，不把用户字符串解析成操作系统路径。保存清单时保留原顺序与换行，分发后不可根据题面、作答进度或分数增减材料。手册摘要的覆盖范围仅限已配发文本，隔离执行、软件包与硬件环境仍须另行核对。

## 会话检索

| 入口 | 内容 |
| --- | --- |
| `index.md` | 1,654 个字符。列出示例短名、完整模型 kind、中文检索词和内置核验命令 |
| `commands.md` | 校验、编译、求解、导出、记录重放、错误定位和复算输出限制 |
| `syntax/*.md` | 逐页说明自定义静态与跨期系统、单主体优化、交换、比较、生产、增长、贸易及政策语法 |
| `examples/*.json` | 每个路径一份独立模型声明，可直接解析为 JSON。字段与参数仅供语法参考 |
| `checks/independent.md`、`checks/lean.md` | 仅 C 组有这两页，说明独立核验的交付边界、条件定理范围和证书请求格式 |

使用 `manual(path, query, offset)`。第一次可取 `manual("index.md", "", 0)`。空路径与非空关键词可检索标题和正文，例如 `manual("", "dynamic.system", 0)`。根据命中项再取 `manual("examples/dynamic.json", "", 0)`。空路径的偏移量以条目计，指定路径后以字符计。目前每页均不超过 2,200 字符，低于会话工具的单页容量，无需逐页通读或一次性注入整套手册。

[收件格式](trial-submission.md)规定 B 和 C 保留完整可重放记录。`export_experiment` 返回的记录内层工具为 `run_model`。转移和参数比较也可用 `make_record` 封装对应命令的完整原始结果。C 组独立核验另行保存。只有明确配发 `lean` 工具时才可请求预检，交付时仍保留与记录绑定的 `lean_request` 或适用性说明。正式内核检查与归档由协调方复验。

## 测试边界

[合成测试](../tests/test_trial_manual.py)独立复算每份文本和清单的摘要，核对分组隔离、单页长度和路径格式。在禁止打开文件及创建网络连接时，构建器仍可生成文本。测试还逐个调用公开模型语法校验、导出、重放和对应的候选检查，并核对交换及比较命令的可重放记录。这些检查使用自编样例，不能证明样例与未公开题目的结构一定互异。材料保管方应按协议独立处理可能重合与偏离记录。
