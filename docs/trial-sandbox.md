# 在离线机器上复算一份 Python 答卷

[试验方案](protocol-v2.md)允许交付前自测，收件后要求复算未改动的第一份答卷。[执行器](../tools/trial_sandbox.py)一次只接收一个 UTF-8 源码字符串。它启动一个新进程，返回受限的标准输出、错误输出和计量结果。**只有 `status == "ok"` 表示程序正常结束。数值、答卷结构、工具合规性和独立性仍须分别核验。**

## 适用环境

只在审查过的、断网的专用 macOS 工作机或一次性虚拟机上使用。使用非管理员、非 root 的独立账号，给机器取不含个人信息的名称。删除共享挂载和凭证，禁止其他用户同时改动运行时或包目录。分发人、评审和复算人分别保管自己的资料。工作机无需项目仓库、其他答卷、参考答案或 API 密钥。

当前允许清单限定于 arm64、macOS 构建 `26A434`、python.org Framework 版 CPython 3.14.5。启动前核对 `sandbox-exec`、系统加载器规则、Python 可执行文件和动态库的 SHA-256。运行时依赖的其余系统库、标准库和操作系统仍属于受信任基础。系统升级后须重新审阅策略和运行时，核对可信来源，再更新允许清单并复验。不要直接采信待测机上的新摘要。

本机手册 `man sandbox-exec` 已将该命令列为弃用。策略语法、`sandbox_check` 和系统加载器规则均可能变化。这里的命令行配置只适用于受控研究机器。开发分发应用时请参照 Apple 的 [App Sandbox 文档](https://developer.apple.com/documentation/security/app-sandbox)。

## 自检

下列命令在可信源码树根目录执行。第一条用合成输入和模拟管道检查保护条件，跨平台可运行。第二条仅运行固定分数，第三条在原生沙盒内运行[七个自写小样本](../tests/test_trial_sandbox.py)，包括临时安装目录中的纯 Python 小包及 JSON 数据。

```sh
python3 -m unittest -v tests.test_trial_sandbox
python3 -I -S -B tools/trial_sandbox.py
python3 -B -S -m tests.test_trial_sandbox
```

第二条应输出 `"status": "ok"` 和 `3/4`。第三条的四个正常样本为 `ok`，另外三个分别为 `output_limit`、`timeout` 和 `error`。嵌套沙盒、缺失依赖、主机不匹配或自检失败都会阻止运行。不能在同机改用普通 Python 直接执行答卷。小包自检只确认隔离机制和资源加载。正式发题前还须用已核准的冻结安装及公开例题验收 B/C 两组。

## 分组和复算

由协调程序传入分组、安装目录、已登记的摘要和剩余时限。答卷只提供源码。下例假定协调程序已安装可信的 `tools.trial_sandbox`。

```python
from tools.trial_sandbox import run_python

row = run_python("from fractions import Fraction\nprint(Fraction(6, 8))", arm="A")
assert row["status"] == "ok" and row["stdout"] == "3/4\n"
```

A 组拒绝任何引擎参数。B/C 组各自使用从冻结 wheel 独立安装的只读副本。核对已登记的 wheel 摘要，在空目录离线安装。把下例中的文件名替换为登记过的原件。

```sh
python3 -m pip install --no-index --no-deps --no-compile \
  --target /opt/econspec-trial/frozen01 /path/to/registered-wheel.whl
```

安装路径须为 `/opt/econspec-trial/<标识>` 或 `/private/tmp/econspec-trial-<标识>`。标识由 8 至 64 个英文字母、数字、下划线或连字符组成。安装目录及其下的 `econspec/` 由 root 或工作账号持有，禁止组和其他用户写入，不接受链接、字节码缓存和隐藏文件。建议在核对后以只读方式挂载。引擎安装目录中仅开放 `econspec/` 下的 Python 库及其运行所需资源。另拒绝其中的 `examples/`、`static/`、`formal/` 与先导答卷 `trial_data.json`。受试者从手册工具读取另配的合成例题，C 组由独立的受信过程检查证书。

保管人先在独立可信的安装上用 `engine_digest(root)` 登记包目录摘要。该摘要覆盖包内相对路径、目录以及文件内容，与 wheel 摘要分列。执行前后都核对登记值。禁止从答卷读取摘要或用现场计算的值自行批准。若使用如下函数，`source` 必须直接从归档原件严格解码，并核对原件字节摘要。

```python
from pathlib import Path
from tools.trial_sandbox import run_python

def repeat(source, arm, registered_digest):
    return run_python(
        source,
        arm=arm,
        engine_root=Path("/opt/econspec-trial/frozen01"),
        engine_sha256=registered_digest,
        timeout=10,
    )
```

收件后由复算人按方案对同一原件独立启动三次，保留每次状态和耗时，禁止挑选成功版本。C 组适用的 Lean 证明交给外部可信引擎，依据经过验证的声明输入重新生成并核对。不得执行答卷提供的 Lean 源码、命令或路径。分别记录每次完整复算耗时及其中的内核耗时，再分别取中位数。工作进程返回的 `seconds` 只覆盖本次 Python 调用，含主机检查和包摘要核对。

## 执行边界与失败记录

| 项目 | 执行方式 |
| --- | --- |
| 启动 | 使用固定绝对路径、根目录和仅含 `LANG=C` 的环境，关闭额外描述符。用 [Python 隔离模式](https://docs.python.org/3.14/using/cmdline.html#cmdoption-I)、禁用 site 和字节码写入，移除当前目录和第三方模块搜索路径 |
| 读写 | 默认拒绝。允许启动解释器、加载必要的系统库、读取标准库和随机设备。排除 `site-packages`。禁止文件写入、网络和派生进程。启动时查询策略并检查资源上限，确认后父进程才通过管道发送源码 |
| 输入输出 | 源码上限 128 KiB，标准输出与错误输出合计 1 MiB。输出全部按不受信任文本处理，展示时转义。无输入文件、交互终端或跨调用工作目录 |
| 时间与资源 | 传入墙钟上限大于 0 且至多 60 秒，默认 10 秒。用 [resource](https://docs.python.org/3.14/library/resource.html) 设置相应向上取整的 CPU 秒数，最多 48 个文件描述符，进程数、普通文件大小和核心转储限额均设为 0 |
| 内存 | 父进程约每 20 毫秒检查一次驻留内存和物理占用，较大值超过 512 MiB 时终止。macOS 上未采用地址空间硬上限，采样可能漏过瞬时峰值。应另外限制虚拟机内存 |

协调程序要把每次调用计入协议的 32 次调用和 20 分钟总额，在启动前检查剩余时间。单次执行器不管理跨调用预算、题目登记或匿名评审。程序正常结束返回 `ok`。非零退出或非法 UTF-8 返回 `error`。超时、输出超量或内存超限分别返回 `timeout`、`output_limit`、`memory_limit`，截断内容不可用于判分。记录 `source_sha256`、`engine_sha256`、`profile_sha256`、`bootstrap_sha256`、环境版本、`returncode`、`seconds` 和 `sampled_peak_bytes`。

参数错误抛出 `ValueError`。隔离、计量、传输或摘要核验失败抛出 `SandboxUnavailable`，不交回作答结果。后置核验也可能失败，不能据此推断程序从未运行。按[预分析方案](protocol-v2.md)保留故障、原始分母及偏离日志。

沙盒不能证明程序遵守了经济建模规则。Python 仍能在进程内修改模块、调用原生标准库和自行生成输出，解释器本身的执行权限也允许在原有隔离条件下替换当前进程映像。允许读取的系统信息包含主机名。文件摘要不能排除两次检查之间的临时改动。正式运行依赖受信任且不可变的安装、外层机器隔离和独立复核。
