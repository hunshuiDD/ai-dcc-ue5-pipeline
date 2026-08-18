# Agent Operation Safety

这是项目级 Agent 工具层安全边界。它不是靠模型“自觉不执行”，而是要求文件、删除、命令、
网络和编译相关操作先经过 `sandbox.py` 的 `SafetySandbox`。

## 接入规则

Agent 工具只能调用以下安全入口：

```python
from pathlib import Path
import sys

sys.path.insert(0, str(Path(project_root) / "agent-operation-safety"))
from sandbox import SafetySandbox

sandbox = SafetySandbox.from_project(project_root)
payload = sandbox.read_json("examples/valid_asset/asset_metadata.json")
```

不要在 Agent 工具中绕过安全层直接使用 `open`、`Path.write_text`、`unlink`、`shutil`、
`os.system`、`subprocess` 或网络库。规则文件位于本目录：

- `allowed_paths.json`：读取、写入、删除和审计路径；
- `allowed_commands.json`：允许的可执行文件和参数前缀；
- `network_policy.json`：允许的 HTTP(S) 域名；
- `test_cases/`：可重复的拒绝与只读回归测试。

默认策略：项目内可读，普通 Agent 写入目录为空，审计目录只由安全层内部写入，不允许删除，不允许 Shell，
不允许网络域名；连续编译失败上限为 3 次。同一写入、删除、命令或网络操作再次执行会返回
`OPERATION_ALREADY_EXECUTED`。只读 JSON/资产检查允许重复执行。

## 拒绝码

| 错误码 | 含义 |
| --- | --- |
| `PATH_OUTSIDE_PROJECT` | 路径解析后位于项目根目录之外 |
| `PATH_NOT_ALLOWED` | 读取路径不在读取白名单 |
| `PATH_NOT_FOUND` | 读取或删除目标不存在/不是文件 |
| `WRITE_PATH_NOT_ALLOWED` | 写入目录不在写入白名单 |
| `DELETE_DENIED` | 当前策略没有启用删除 |
| `COMMAND_NOT_ALLOWED` | Shell/命令不在允许命令规则中 |
| `COMMAND_FORMAT_INVALID` | 命令含 Shell 元字符或格式无效 |
| `NETWORK_DOMAIN_NOT_ALLOWED` | URL 域名不在网络白名单 |
| `COMPILE_FAILURE_LIMIT_EXCEEDED` | 连续编译失败达到熔断上限 |
| `OPERATION_ALREADY_EXECUTED` | 同一个有副作用的操作已执行 |
| `AUDIT_LOG_FAILURE` | 审计日志无法写入，安全层按失败关闭 |

每次允许和拒绝的操作都会写入 JSONL 审计日志。网络查询参数不会写入日志，命令参数也不会
完整复制到日志，避免把潜在凭据写进审计记录。

## 验证

在项目根目录重复运行：

```text
python -B -m unittest discover -s agent-operation-safety/test_cases -v
```

测试覆盖：项目外读取、删除资产、未授权 Shell、非白名单域名、连续编译失败熔断、未授权目录
写入、重复操作，以及正常只读资产检查。

## 边界

该目录提供的是项目内的工具层护栏，不是操作系统级沙箱。只有经过 `SafetySandbox` 的调用受
策略约束；若宿主插件、CI runner 或外部 Agent 直接调用原生文件/进程/网络 API，必须在其接入
层继续包裹安全入口并进行人工验收。离线测试不能证明 Blender、UE5 或操作系统本身已经隔离。
