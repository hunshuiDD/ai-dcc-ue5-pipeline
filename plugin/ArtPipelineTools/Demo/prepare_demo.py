"""Create an offline presentation and a source-only UE plugin handoff package.

Standard library only. Does not launch UE, fabricate import receipts, or create
real manifests/assets. The output directory must not already exist.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import zipfile

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = Path(__file__).resolve().parents[3]
BLOCKED_DIRS = {"binaries", "intermediate", "saved", "deriveddatacache", "__pycache__"}
HOST_SCRIPT = "Demo/validate_host.ps1"
ZIP_NAME = "ArtPipelineTools_source_demo.zip"


def source_files(plugin_root):
    """Explicit source allowlist; unknown extensions and generated paths stay out."""
    root = Path(plugin_root).resolve(strict=True)
    selected = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(root)
        parts = relative.parts
        if any(part.casefold() in BLOCKED_DIRS for part in parts):
            continue
        name = relative.as_posix()
        suffix = path.suffix.casefold()
        allowed = (
            name == "ArtPipelineTools.uplugin"
            or (parts[0] == "Source" and suffix in {".h", ".cpp", ".cs", ".inl"})
            or (parts[0] == "Config" and suffix in {".ini", ".json"})
            or (parts[0] == "Rules" and suffix == ".json")
            or (parts[:2] == ("Content", "Python") and suffix == ".py")
            or name == "Content/EditorUtilities/README.md"
            or name == HOST_SCRIPT
        )
        if not allowed:
            continue
        if not path.resolve(strict=True).is_relative_to(root):
            raise ValueError(f"Source link escapes plugin root: {name}")
        data = path.read_bytes()
        # A binary renamed as source must not sneak into the handoff archive.
        if b"\0" in data:
            raise ValueError(f"Binary content in source allowlist: {name}")
        data.decode("utf-8-sig")
        selected.append(("ArtPipelineTools/" + name, data))
    if not any(name.endswith("/ArtPipelineTools.uplugin") for name, _ in selected):
        raise ValueError("Plugin descriptor is missing")
    return sorted(selected, key=lambda item: item[0])


def synthetic_snapshot():
    return {
        "schema": "art_pipeline_demo_snapshot.v1",
        "synthetic": True,
        "notice": "合成展示数据；非真实资产状态；非 Slate 截图；不执行导入。",
        "asset_label": "DEMO_PROP（虚构示例）",
        "stages": [
            {"stage": f"S{i}", "name": name, "recorded_status": status,
             "note": note}
            for i, (name, status, note) in enumerate([
                ("生成", "pass", "仅演示文件存在状态"),
                ("选择", "pass", "真实人工签字未提供"),
                ("修复", "incomplete", "示例：等待重新记录拓扑检查"),
                ("UV", "not_run", "显示最后写入结果，不重新计算 MCP 关卡"),
                ("贴图", "not_run", "缺失数据显示未知"),
                ("材质", "not_run", "演示标签，不代表已完成"),
                ("骨骼", "not_run", "按真实资产类型与规格解释"),
                ("变形", "not_run", "宿主与人工验收待执行"),
                ("导出", "not_run", "本包不提供 FBX"),
                ("UE 导入", "not_run", "没有真实导入回执；dry-run 不算成功"),
                ("交付", "not_run", "离线展示不构成验收"),
            ])
        ],
        "checks": [
            {"rule": "示例：拓扑记录", "status": "incomplete", "detail": "输入变化后应重新检查"},
            {"rule": "示例：缺失字段", "status": "unknown", "detail": "显示 —，不猜测实际值"},
            {"rule": "示例：试运行规则", "status": "info", "detail": "解释 Observe/trial，不声称真实资产已检查"},
        ],
        "approval_explanation": [
            "生成计划：仅明确的非空、全部 pass 检查才允许进入批准步骤。",
            "人工确认：核对目标路径、FBX SHA256 和新回执路径。",
            "批准一次：尝试前消费资格；失败也需重新计划与确认。",
            "输入变化、切换选择或刷新：旧计划作废；已有目标与回执拒绝覆盖。",
        ],
    }


def preview_html(snapshot):
    # Inline data avoids file:// fetch restrictions and keeps the page standalone.
    embedded = json.dumps(snapshot, ensure_ascii=False).replace("<", "\\u003c")
    return """<!doctype html>
<html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Art Pipeline · 离线展示</title>
<style>
body{margin:0;background:#111722;color:#e6edf6;font:16px/1.6 system-ui,sans-serif}
main{max-width:1100px;margin:auto;padding:30px}h1{margin:0 0 12px}h2{margin-top:12px}
.badge{padding:14px;background:#423315;border:1px solid #c39846;border-radius:8px}
button,input{font:inherit;border:1px solid #52627b;background:#1b2738;color:inherit;border-radius:6px;padding:7px 14px;margin:6px 6px 6px 0}
button[aria-selected=true]{background:#285889}section{background:#172130;border:1px solid #304159;border-radius:8px;padding:20px;margin-top:14px}
table{border-collapse:collapse;width:100%;font-size:14px}th,td{text-align:left;padding:9px;border-bottom:1px solid #304159}
th{color:#92c7ff}code{color:#f1d28d}.muted{color:#a6b5c9}.flow{padding:12px;background:#202f43;border-radius:6px}
[hidden]{display:none!important}li{margin:9px 0}a{color:#9bcdff}
</style>
<main><h1>Art Pipeline Tools · 展示预览</h1>
<p class="badge"><strong>合成数据 · 非 Slate 截图 · 不执行导入</strong><br>
本页是可离线打开的讲解模型，不连接网络、不调用 UE 或 MCP，不代表编译、导入、性能或视觉验收通过。</p>
<nav aria-label="展示页签">
<button data-tab="overview" aria-selected="true">1 · 三分钟概览</button>
<button data-tab="stages" aria-selected="false">2 · 阶段与检查</button>
<button data-tab="approval" aria-selected="false">3 · 单次批准</button></nav>
<section id="overview"><h2>从 DCC 证据到 UE 人工验收</h2>
<p class="flow">DCC 预检 / 导出 → FBX + metadata → UE 计划 → 人工批准 → 导入与读回 → 人工视觉验收</p>
<p>本工具把确定性规则、结构化状态与人工决定放在同一工作流中。实际 Slate 插件有资源审查、导入检查、管线三个 Tab；本页只解释这些职责。</p>
<ol><li><strong>0:00–1:00 规则与审查：</strong>介绍规则库、Observe/Enforce 与 trial 的边界。用检查结果定位问题，人工判断视觉质量。</li>
<li><strong>1:00–2:30 阶段与证据：</strong>切换“阶段与检查”，指出 incomplete、未知字段及 S9。刷新只读，MCP 最后写入状态仍是依据。</li>
<li><strong>2:30–4:00 批准与防覆盖：</strong>切换“单次批准”，讲解摘要绑定、过时拒绝、新目标与单次执行。</li>
<li><strong>4:00–5:00 验证边界：</strong>展示源码包与 SHA256 清单，说明仍需 UE 编译、真实回调与人工验收。</li></ol>
<p class="muted">没有真实资产、manifest 签字、项目预算或导入成功回执。展示检查为虚构说明条目。</p></section>
<section id="stages" hidden><h2>DEMO_PROP · 合成状态</h2>
<p>以真实 MCP stage_status 为准；本表不调用 stage_status、不计算生产关卡。</p>
<label>筛选阶段 / 状态 <input id="filter" type="search" placeholder="例如 S9 / incomplete"></label>
<table><thead><tr><th>阶段</th><th>演示名称</th><th>记录状态</th><th>说明</th></tr></thead><tbody id="stageRows"></tbody></table>
<h3>规则检查说明（合成）</h3><table><thead><tr><th>条目</th><th>状态</th><th>解释</th></tr></thead><tbody id="checkRows"></tbody></table></section>
<section id="approval" hidden><h2>真实插件中的单次批准</h2>
<p class="flow">只读刷新 → 生成 dry-run 计划 → 人工模态确认 → 单次 apply → 读回与人工验收</p>
<ol id="approvalSteps"></ol><p>计划绑定 manifest、FBX、metadata、平台配置、工具和回执摘要。批准前重新验证输入与目的地；受控导入期间检查只写 Message Log。</p>
<p><strong>本页没有批准或导入按钮。</strong>交互只有页签和筛选。离线脚本也不生成真实 manifest、FBX 或伪造回执。</p>
<p class="muted">此处描述实现契约，尚待目标 UE 编辑器验证。详细操作见展示包 README 与仓库 docs/UE_DEMO_HANDOFF.md。</p></section>
<footer><p class="muted">源码：ArtPipelineTools_source_demo.zip · 文件摘要：source_manifest.json · 合成数据：synthetic_snapshot.json</p></footer></main>
<script>
const snapshot=SNAPSHOT_DATA;
function cell(row,value){const td=document.createElement('td');td.textContent=value;row.append(td)}
function stages(){const term=document.getElementById('filter').value.toLowerCase();const body=document.getElementById('stageRows');body.replaceChildren();for(const item of snapshot.stages){if(!Object.values(item).join(' ').toLowerCase().includes(term))continue;const tr=document.createElement('tr');for(const key of ['stage','name','recorded_status','note'])cell(tr,item[key]);body.append(tr)}}
for(const item of snapshot.checks){const tr=document.createElement('tr');for(const key of ['rule','status','detail'])cell(tr,item[key]);document.getElementById('checkRows').append(tr)}
for(const text of snapshot.approval_explanation){const li=document.createElement('li');li.textContent=text;document.getElementById('approvalSteps').append(li)}
for(const button of document.querySelectorAll('[data-tab]'))button.addEventListener('click',()=>{for(const other of document.querySelectorAll('[data-tab]'))other.setAttribute('aria-selected',String(other===button));for(const section of document.querySelectorAll('section'))section.hidden=section.id!==button.dataset.tab});
document.getElementById('filter').addEventListener('input',stages);stages();
</script></html>
""".replace("SNAPSHOT_DATA", embedded)


def build_package(output_dir, *, plugin_root=PLUGIN_ROOT):
    output = Path(output_dir).resolve()
    if output.exists():
        raise FileExistsError(f"Refusing existing output directory: {output}")
    if output.is_relative_to(Path(plugin_root).resolve()):
        raise ValueError("Output must be outside the plugin source directory")
    files = source_files(plugin_root)
    snapshot = synthetic_snapshot()
    output.mkdir(parents=True, exist_ok=False)
    archive_path = output / ZIP_NAME
    with zipfile.ZipFile(archive_path, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in files:
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, data)
    inventory = {
        "schema": "art_pipeline_source_package.v1",
        "source_kind": "source_only_not_compiled",
        "archive": ZIP_NAME,
        "archive_sha256": hashlib.sha256(archive_path.read_bytes()).hexdigest(),
        "files": [{"path": name, "size_bytes": len(data),
                   "sha256": hashlib.sha256(data).hexdigest()} for name, data in files],
    }
    for filename, data in (("synthetic_snapshot.json", snapshot), ("source_manifest.json", inventory)):
        with (output / filename).open("x", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
    with (output / "preview.html").open("x", encoding="utf-8") as handle:
        handle.write(preview_html(snapshot))
    readme = (
        "# Art Pipeline 离线展示包\n\n"
        "打开 preview.html，按页签完成 3–5 分钟讲解；无需服务器或网络。\n\n"
        "**合成数据 / 非 Slate 截图 / 不执行导入。** 本包不证明 UE 编译、真实导入、性能或视觉验收。\n\n"
        "- synthetic_snapshot.json：虚构展示状态，不是生产 manifest 或导入回执。\n"
        "- ArtPipelineTools_source_demo.zip：白名单插件源码，没有 Binaries/Intermediate/缓存或二进制资产。\n"
        "- source_manifest.json：排序后的文件清单、逐文件及 ZIP SHA256。\n\n"
        "宿主同步、编译与人工验收步骤：仓库 [docs/UE_DEMO_HANDOFF.md]("
        + (REPO_ROOT / "docs/UE_DEMO_HANDOFF.md").as_posix()
        + ")。源码包不能直接充当已编译插件。\n"
    )
    with (output / "README.md").open("x", encoding="utf-8") as handle:
        handle.write(readme)
    return inventory


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path,
                        help="New output directory, e.g. local_exports/ue_demo_20261028")
    args = parser.parse_args(argv)
    inventory = build_package(args.output_dir)
    print(f"Created offline presentation: {args.output_dir.resolve()}")
    print(f"Source files: {len(inventory['files'])}; SHA256: {inventory['archive_sha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
