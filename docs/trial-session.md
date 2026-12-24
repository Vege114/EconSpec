# 单题会话与本地工具

本文记录第二轮封存流程。新题请先用 [`delivery prompt`](delivery/README.md) 生成包含示例的首轮说明，交付时用 `delivery verify` 逐条复算。旧会话仍按原协议核对。

[预注册方案](protocol-v2.md)的一个系统、一个题号、一个组别对应一次 [`run_session`](../tools/trial_session.py)。每次从空历史开始，函数只处理内存里的消息。传输、费用预留、外部计时、归档、进程隔离和试验排程由协调员控制。模块没有网络入口，不查找凭据、题库或参考解。离线模拟不计入正式样本。

## 调用约定

```python
result = run_session(
    model=snapshot, arm=arm, question=question,
    request=send_once, python=isolated_python,
    documents=manual, lean=check_lean if arm == "C" else None,
    clock=time.monotonic, deadline=deadline, on_turn=settle_turn,
)
```

- `model` 传登记的精确标识。调用层需提前验证系统支持本页的参数，接口资料见 [GPT-5.6 Luna](https://developers.openai.com/api/docs/models/gpt-5.6-luna) 和 [GPT-6 Luna](https://developers.openai.com/api/docs/models/gpt-6-luna)。函数不选择替代模型。
- `question` 只允许 `id`、`prompt`、非空的字段名数组 `fields` 和两条待判定文字 `claims`。题面作为一条用户消息。每轮都使用 `protocol_v2.brief(arm)`、[统一交付说明](trial-submission.md)和相应的工具说明。分组、计费、排程、题族和评审资料均留在调用端。
- `request(payload)` 接收完整的 Responses JSON 字典，一次返回一个已经解码的响应字典。关闭流式传输与隐式重试，保留原始请求和响应字节。只接收本轮响应，不能补入其他对话、搜索服务或托管工具。
- `clock` 返回单调秒数。`deadline` 是同一时钟上的绝对截止时刻。会话从进入函数起最多 1,200 秒，传入更早时刻则提前截止。调用方在发题时就设好该时刻，传输、Python、Lean 闭包在每次开始时重算剩余时间，并在执行端强制超时和清理。Python 函数无法中止任意阻塞的回调。会话在回调前后和判定终稿时检查截止时刻，超时结果不进入收件。
- `on_turn(turn)` 可省略。若提供，每次请求完成或失败后调用一次，先完成本轮结算再进入下一轮。它得到本轮 `index`（从 1 起）、`outcome`、`error`、`input_tokens`、`output_tokens`、`local_calls` 和从会话开始累计的 `elapsed_seconds`。钩子不接收原文，调用层在请求回调中保存原件与对应预留凭单。

## 传输与限额

每轮固定 `store=false`、`reasoning.effort=low`、`service_tier=default` 和 `text.format` 的严格 JSON 结构。不给 `previous_response_id` 或持久化对话编号。按 [OpenAI 缓存约定](https://developers.openai.com/api/docs/guides/prompt-caching)，使用 `prompt_cache_options={"mode":"explicit"}` 且不放断点，避免自动读写缓存。发现响应报告读取或写入缓存，停止该题，协调员须核查计费与试验偏离。

一次响应可能有多个[函数调用](https://developers.openai.com/api/docs/guides/function-calling)。会话先检查整批调用的名称、唯一编号、参数结构和额度，再按序执行。续轮保留原有历史，按顺序追加响应的完整 `output`，再为每个调用追加同一 `call_id` 的 `function_call_output`。按[无状态推理说明](https://developers.openai.com/api/docs/guides/reasoning)保留助手的 `phase` 和 `reasoning` 项，显式请求 `include=["reasoning.encrypted_content"]`。工具轮若有推理项却缺少密文即停止。密文只随本题历史回传，评审表没有此字段。

[Responses 的输出限额](https://developers.openai.com/api/reference/resources/responses/methods/create)覆盖可见输出和推理。首轮 `max_output_tokens=16384`，之后每轮扣除上轮 `usage.output_tokens`，不重复扣推理明细。工具轮之后若剩余不足 16，停止续发。三种本地工具合计最多 32 次，每个调用单独计数，包括参数通过结构检查后遭工具拒绝的调用。超出余量的整批不执行。用尽工具额度后可在剩余时间和生成额度内用 `tool_choice="none"` 交付终稿。

## 工具边界

| 工具 | 开放条件 | 传入内容与返回范围 |
| --- | --- | --- |
| `python(source)` | 三组均注册 | 回调接收一个不超过 128 KiB 的 UTF-8 字符串，返回[隔离执行器](trial-sandbox.md)的字典。模型仅获状态、标准输出前 2,400 字符、标准错误末 600 字符和截短标记。每次使用新进程 |
| `manual(path, query, offset)` | B、C 传入非空 `documents` 时 | 只查询传入的相对路径到全文的映射。空路径时对路径和正文作字面搜索，每页至多 10 条。指定路径时从字符偏移读取至多 2,400 字符，非空查询从命中处附近开始。首次偏移用 0，下一页用 `next_offset`。空查询可列目录或连续读页 |
| `lean(request_json)` | 仅 C 且传入 `lean` 时 | 用 [`parse_request`](../tools/trial_proof.py)校验一个纯数据 JSON 字符串，再把字典交给受信回调。只允许支持的经济模型和适用的转移参数。只回传状态、检查标记与简短定理、声明或原因。完整证书留在归档 |

正式运行前固定 [手册](../tools/trial_manual.py)内容和摘要。A 只给标准库，B、C 固定引擎目录和摘要。C 的证书回调仅允许协调员指定的模板，模型无权选择命令、源码或文件。会话中的自测不替代[终稿复算](trial-reproduction.md)，也不构成实际通过内核检查的判分依据。

## 首件、失败与结算

返回字典给出最终 `outcome`、`error`、逐轮 `turns`、累计 `input_tokens`、`output_tokens`、`local_calls`、`elapsed_seconds`、`raw_submission` 和 `parsed`。任一轮用量未知时，总输入量和输出量均为 `None`。终稿原文和解析结果只能由受理和复算角色处理。

| 状态 | 记录含义 |
| --- | --- |
| `tool` | 只在逐轮记录中出现。已完成本地调用，等待续轮 |
| `submitted` | 首份终稿通过格式检查。仍须复算、遮蔽身份线索并盲审 |
| `invalid` | 含[拒绝或未完成的结构化响应](https://developers.openai.com/api/docs/guides/structured-outputs)、输出与工具限额、工具协议错误或终稿格式错误。若收到唯一终稿，保留其原文和解析失败信息 |
| `timeout` | 已到截止时刻或回调抛出 `TimeoutError`。工具正常返回的单次 `timeout` 状态可作为自测结果，仍受总时限约束 |
| `error` | 包括模型、服务层或缓存不符，用量缺失或超限，响应失败，回调故障及无效时钟。异常文本不送入会话 |

协调员按以下顺序与[统一账本](../tools/trial_budget.py)衔接。

1. `request` 在每次实际发送前，以最终字节的摘要和本轮生成上限调用 `reserve`。预留拒绝抛出的 `LimitExceeded` 原样上抛，无预留即不发送。不可把预算暂停写成模型答错。
2. 保存原件、响应模型、原始 `usage`、每次工具输入输出和计时。传输失败也要保存故障证据。用量不明不得填零。单独保存推理与缓存明细，工具返回内容占用后续输入。
3. `on_turn` 按凭单调用 `settle`，传本轮状态、工具次数和原件或故障证据摘要。用量未知保留全额。必要时核对意外缓存写费。核对账本实际结算状态，若与会话状态冲突，立即停止调度并记录原因。钩子异常直接上抛，未结算的预留继续占用额度。轮间超时且没有新凭单时用 `stop` 结案。
4. 协调员只受理结算与会话状态一致的首次结果。遇到拒绝、坏格式、超时或未知状态均不重问。会话没有重试逻辑。预注册允许的唯一技术恢复由外部协调员凭服务端零生成证据单独登记，维持原顺序、截止时刻和请求字节。异常和漏答均须保留在分母内。

离线回归使用人工构造的输入、回调及单调时钟，不发 API 请求，不执行答卷或证明。

```sh
python3 -m unittest -v tests.test_trial_session
```
