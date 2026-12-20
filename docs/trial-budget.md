# 试验的离线预算账本

[预算工具](../tools/trial_budget.py)在本地 SQLite 中记录请求摘要、令牌计数、时间和额度。工具不连接模型，不接收密钥、题面或回答正文。仅使用下面的价格配置和假设用量即可估算成本，不必创建账本。实际支出仍需由请求方单独授权和控制。

## 标准文本计价

2026-12-20 UTC 核对了 [GPT-5.6 Luna](https://developers.openai.com/api/docs/models/gpt-5.6-luna)、[GPT-6 Luna](https://developers.openai.com/api/docs/models/gpt-6-luna)和 [OpenAI 价格表](https://developers.openai.com/api/docs/pricing)。以下为标准服务、普通文本输入、无缓存时每百万令牌的美元价格。

| 模型 | 短输入 | 短输出 | 长输入 | 长输出 | 单次预留，输出上限 16,384 |
|---|---:|---:|---:|---:|---:|
| `gpt-5.6-luna` | 0.20 | 1.20 | 0.40 | 1.80 | 0.4494912 美元 |
| `gpt-6-luna` | 0.10 | 0.50 | 0.20 | 0.75 | 0.222288 美元 |

分档只看**本次物理请求的输入总数**。输入恰好 272,000 时使用短价。输入达到 272,001 后，整次请求的输入单价乘 2，输出单价乘 1.5。工具续轮和有证据支持的重试都单独分档。输出计数已含推理令牌，不能把推理计数再加一次。两个模型的 [上下文窗口](https://developers.openai.com/api/docs/guides/conversation-state#managing-the-context-window)均为 1,050,000，实际输入和输出合计不得超出这一上限。

实际请求必须指定 `prompt_cache_options` 为 `{"mode":"explicit"}`，且不放任何 `prompt_cache_breakpoint`。按 [OpenAI 缓存文档](https://developers.openai.com/api/docs/guides/prompt-caching)，在这种模式下不会使用缓存，也不会产生缓存写入。账本只看到请求摘要，无法代替发送方检查请求选项。应用方还需禁用 SDK 自动重试、付费托管工具和其他额外收费功能，避免使用附加费率。价格可能更新，开展新一轮工作前应复核同一模型、服务档位和费率。

## 配置与纯离线估算

以下是完整的 `rates.json`，输入、输出均填写**短价**。`long_context_threshold` 放在各系统的计价项中。为防止漏掉长价导致预留不足，以上两款 Luna 的名称、限额、阈值和标准价共同校验。其他模型省略此字段时沿用旧的单档方案。旧方案的 `cached_input_per_million` 只能用于经确认的缓存读取折扣，不能与分档字段一起配置。

```json
{
  "cap_usd": "60",
  "systems": {
    "S1": {
      "model": "gpt-5.6-luna",
      "input_limit": 1050000,
      "long_context_threshold": 272000,
      "input_per_million": "0.20",
      "output_per_million": "1.20"
    },
    "S2": {
      "model": "gpt-6-luna",
      "input_limit": 1050000,
      "long_context_threshold": 272000,
      "input_per_million": "0.10",
      "output_per_million": "0.50"
    }
  }
}
```

金额统一使用整数 picoUSD，1 美元等于 $10^{12}$ picoUSD。每百万令牌的美元单价乘 $10^6$ 即每令牌的 picoUSD。配置中的价格用十进制字符串或整数传入，无法精确换算成整数的单价会被拒绝，包括长输出乘 1.5 后出现的半个 picoUSD。

在仓库根目录执行下例。`estimate_pico` 根据假设用量计算无缓存文本费用，`quote_pico` 根据本轮输出上限计算最高预留。两者都不写账本，也不提供发送凭据。

```python
import json
from pathlib import Path
from tools import trial_budget as budget

config = json.loads(Path("rates.json").read_text(encoding="utf-8"))
assert budget.quote_pico(config, "S1", 16384) == 449_491_200_000
assert budget.quote_pico(config, "S2", 16384) == 222_288_000_000
assert budget.estimate_pico(config, "S1", 272000, 100) == 54_520_000_000
assert budget.estimate_pico(config, "S1", 272001, 100) == 108_980_400_000
```

用一组纯假设数据说明估算和预留的差别。若两个系统各有 1,080 次独立请求，每次输入 10,000、输出 16,384，合计估算为 33.321024 美元。该数值未使用实测数据，未计入任何续轮或重试，也不能保证所有任务都能在限额内完成。

## 预留与对账

1. 同一预算只建一本账。`Budget.create(path, allocation, config)` 排他创建文件，已有文件不会覆盖。后续进程用 `Budget(path)` 打开同一个文件。总额度不能高于 60 美元。先核对两个系统和已编排的运行顺序，避免其他客户端从这笔预算直接扣款。
2. 每个物理请求前先调用 `reserve(run, request_sha256, max_output_tokens)`。本轮请求的输出上限不能超过本次会话尚余的 16,384 令牌配额。预留按 `1,050,000 × 长输入单价 + 本轮输出上限 × 长输出单价` 计算。两个上界分别全额预留，即使实际用量不能同时到达这两个上界。SQLite 写事务串行检查全部未释放金额。失败、超时或余额不足时不能发送。
3. 按照实际响应调用 `settle(ticket, usage, outcome=..., evidence_sha256=..., model=...)`。传入响应返回的模型名和完整的 `usage`，仅在外部存档响应与证据，向账本提供其 SHA-256。正常情形按本次实际短价或长价计费，只释放差额。`tool` 续轮还需提供 `local_calls`。单次重试要求服务端确认没有生成，保留 `no_generation_sha256`、零输出证据和原请求摘要，重新预留后才能重试。
4. 进程中断后，未结算票据继续占用全部预留。用已存档的证据恢复同一笔结算，不能重新发送这张票据。没有可靠用量时用 `usage=None` 和失败记录摘要结算，禁止填入虚假的零用量。若在两轮之间放弃会话，可用 `stop` 留下失败或超时记录。
5. 使用 `audit()` 重算顺序、预留、结算和事件摘要链。审计中的 `rates_pico_per_token` 保存每个系统的基础价及启用分档时的 `long_in`、`long_out`、`long_context_threshold`。计费运算与持久化金额均为整数。摘要中的美元金额是十进制字符串。仅 `review_costs` 向旧评审格式输出 JSON 数字，并检查十进制往返精度。

| 账本状态或计价依据 | 可释放金额与后续处理 |
|---|---|
| `held` | 全额占用，等待原请求对账 |
| `metered` | 释放预留与实际计价的差额，所有轮次均有准确计量时才能导出会话美元数 |
| `unknown` | 用量缺失或不完整，保留全额预留，实际费用留空 |
| `ceiling` | 仅旧方案使用。缺少可确认的缓存折扣时按未打折的上界入账，实际费用留空 |
| `breach` | 立即封账，余额显示为零，拒绝所有新请求。已在途的其他票据仍可结算，不能由此解锁 |

启用分档后，返回模型名不符、输出超过本轮声明、输入或总数越过窗口、出现缓存读写等情况都会触发 `breach`。工具检查 `usage.input_tokens_details` 下的 `cached_tokens`、`cache_write_tokens` 和 `cache_write_tokens_details` 中的 `ttl_30m_tokens`、`ttl_12h_tokens`。可选的缓存计数可以省略或为空，给出时必须是整数零。即使其他用量字段缺失，已观察到的违规计数仍触发封账。原预留不会释放。如果已知输入输出按普通分档价计算更高，审计中保留这个较高金额。缓存写入等意外费用需另行核对，封账余额不能作为服务方的最终账单。

仅检查本地元数据的命令如下。

```bash
python tools/trial_budget.py init budget.db allocation.json rates.json
python tools/trial_budget.py status budget.db
python tools/trial_budget.py audit budget.db > ledger.json
python tools/trial_budget.py costs budget.db > cost_rows.json
python -m unittest discover -s tests -p test_trial_budget.py
```

[离线测试](../tests/test_trial_budget.py)使用合成请求摘要和令牌计数，覆盖两档边界、会话额度、异常缓存、并发预留、进程重启、封账及旧方案兼容性。
