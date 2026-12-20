# C 组交付前的 Lean 证书检查

[试验方案](protocol-v2.md) · [允许的定理范围](certificates.md) · [回调代码](../tools/trial_proof.py) · [收件后独立复算](trial-reproduction.md)

C 组在首次提交之前可以对经济模型申请一次证书检查。每次调用都占用会话的工具次数和墙钟预算。答题方只给出模型数据，协调方在离线工作机上用冻结的 EconSpec 生成实例并调用 Lean。答题程序没有访问证明进程、文件系统或命令行的接口。

**交付前通过检查，不自动计为正式证明通过。** 正式首份提交仍须按[统一格式](trial-submission.md)交付原程序、引擎记录、独立核验和适用的证书请求。收件后由复算员重新核对同一组模型与转移数据，独立启动三次，分别登记计时和实际适用范围。

## 申请时填写什么

C 组的 `lean` 工具接收 `request_json` 字符串。内容必须是一个完整 JSON 对象。除两户交换转移外，只能有 `model`。交换模型还必须给出 `transfer`，包括 `from`、`to`、`good`、`amount`。例如下面的合成数据申请零隐私成本的条件排序证明，未列出的数值采用该声明模型的默认值。

```json
{
  "model": {
    "kind": "data_compute.xie_wei_li_2026",
    "parameters": {"phi": 0, "eta1": "3/5", "eta2": "2/5"}
  }
}
```

可以申请的六个模板分别是 `exchange.cobb_douglas`、`static.competitive`、`data_compute.xie_wei_li_2026`、`policy.instrument_mix`、`growth.knowledge_compute` 和 `olg.diamond`。冻结版本须声明该模型，并且给定实例须满足具体定理的条件。两户交换模型省略 `kind` 时沿用引擎的默认值。养老金证明对不同出生队列的覆盖范围各异，不能凭初始退休者的定理判定所有队列。

- 保留经济字段、参数、数值、标识符和固定枚举。来源注释留给经济说明。不要在请求中填写 `source`、`market_sources`、程序、证明文本、命令、路径、引擎记录或工具配置。
- 请求限 32 KiB UTF-8、16 层嵌套和 4,096 个数据节点。标识符限 48 个字母、数字、下划线或连字符。允许引擎规定的参数引用和数值分数字符串。精确小数可用十进制字符串传入相应模型的数值字段。重复键、非有限值、下溢和会丢失十进制精度的裸 JSON 数字会被拒绝。
- `parse_request(raw)` 负责严格解析和初筛。语法合格后，冻结引擎还会按模型语义校验。适用性不由答卷自定，未覆盖的模型与参数只能报告检查边界。

## 协调方怎样接入

先登记并核对[离线工作机](trial-sandbox.md)、受审查的工具文件、只读 wheel 安装、包目录摘要和本机 Lean 4.24.0 可执行文件。使用专用账号和断网机器，禁止共享挂载。协调程序使用受控的 `PATH` 解析实际安装的 Lean。目录必须是绝对路径，不使用会尝试联网下载工具链的启动器。目录和摘要只能从协调方的登记表取得，不能接受答题方提供的值。

以下示例构造一次会话的 C 组回调。`remaining_seconds` 由协调方的预算计时器提供，`archive` 将每次请求和完整结果追加到独立的私有日志。调用层在进入工具前还要预留次数及归档时间。

```python
from tools import trial_proof

def make_callback(root, registered_digest, remaining_seconds, archive):
    def check(request):
        remaining = remaining_seconds()
        if remaining <= 0:
            return {"status": "timeout", "verified": False, "reason": "session_deadline"}
        report = trial_proof.check_certificate(
            request,
            engine_root=root,
            engine_sha256=registered_digest,
            timeout=min(60.0, remaining),
        )
        archive(request, report)
        return report
    return check
```

向 `check_certificate` 传入 `parse_request` 已解析的字典。[会话层](../tools/trial_session.py)只向答题方反馈状态、是否通过、定理和简短的范围或失败说明。完整日志留给复算员。不要把首次提交前的证书日志直接作为盲审材料或交付后成本样本。

### 隔离与计时

1. 复用执行器的主机、解释器和安装目录核验。在新的空工作目录中，用固定的隔离 Python 进程启动可信检查代码，模型数据经标准输入传入。环境仅含 Lean 所在目录组成的 `PATH`、`LANG=C` 和专用 `TMPDIR`。不继承调用者的搜索路径、凭证或外部 Lean 库设置。
2. 子进程核对已登记的包目录及模块来源。只允许读取包内 `econspec/formal` 的固定模板和工具链信息，核对生成证书附带的库内容与包内文件摘要。包中缺库时检查失败，不使用项目工作树中的同名文件。可信引擎会用新的临时目录编译生成的实例。检查结束后再次核对冻结包和 Lean 可执行文件摘要。摘要变化会使结果失效。
3. 单次墙钟时限大于 0 且至多 60 秒。子进程及其继承限制的编译进程各自使用向上取整的 CPU 秒数，禁用核心转储，单个普通输出文件限制为 128 MiB。协调进程限制合并返回流及报告为 64 KiB，超时或超量会终止进程组并丢弃不完整输出。完整性复查和清理可能使实际返回略晚于时限。
4. 证明进程须能启动 Lean 并写入临时文件，与禁止派生进程的答题沙盒分开。这里信任已登记的操作系统、受控工具目录、冻结安装、Lean 二进制及其标准库。工具自身不能代替外层断网和只读部署，也不能排除两次摘要核对之间发生的临时篡改。

### 如何读日志

| `status` | 含义 |
| --- | --- |
| `checked` | 内核、工具链、实例绑定、必需定理的公理清单和检查范围通过校验。查看 `certificate.evidence.theorem` 区分 `proved` 与 `proved_conditional` |
| `rejected` | 请求格式、模型参数或模板适用条件不满足 |
| `timeout`、`output_limit` | 超过时间或返回量限制，未取得可采信的完整结果 |
| `error` | 运行环境、安装核验、工具链或返回报告无法验证。保留故障记录 |

日志保存可编码请求的规范化 SHA-256、冻结包与 Lean 可执行文件摘要、时限和完整调用墙钟秒数 `seconds`。成功时另列 `kernel_seconds`，覆盖可信 `check_certificate` 调用中的模板重建、编译与公理核对。该时间已计入总耗时。`certificate` 保留定理、适用条件、变量与参数绑定、公理、证明范围、工具链版本及生成实例和库源码的摘要。唯一允许的公理为 `propext`、`Classical.choice`、`Quot.sound`。实际成立的经济前提、与题意的对应及独立算法仍须人工核查。

## 合成测试

```sh
python3 -m unittest -v tests.test_trial_proof tests.test_trial_reproduction
```

[测试](../tests/test_trial_proof.py)模拟系统调用、冻结引擎和 Lean 返回，检查输入边界、进程组清理、输出截断、摘要变化、定理范围与公理核验。正式部署前还应在已登记工作机上用公开例题完成端到端验收。
