"""Prepare local basic-image reports and a human review page; never write UE assets."""
from __future__ import annotations

import base64
from datetime import datetime, timezone
from html import escape
import json
from pathlib import Path
from uuid import uuid4

from shared.contracts import make_report
from shared.image_checks import SOURCE, basic_issue, check_environment_images, digest, read_local
from .report_bridge import save_report, save_report_csv

REPORT_NAME = "EnvironmentImages.validation_report.json"
PREVIEW_NAMES = (
    "gray_front.png", "gray_back.png", "gray_closeup.png",
    "material_front.png", "material_back.png", "material_closeup.png", "tiling_preview.png",
    "light_left.png", "light_right.png",
)
LABELS = {
    "base_color": "底色原图", "pattern_mask": "装饰遮罩",
    "gray_front.png": "灰模正面", "gray_back.png": "灰模背面", "gray_closeup.png": "灰模近景",
    "material_front.png": "材质正面", "material_back.png": "材质背面", "material_closeup.png": "材质近景",
    "tiling_preview.png": "Blender 铺贴预览", "light_left.png": "左侧光照", "light_right.png": "右侧光照",
}


def _source_previews(sample_dir: Path, bundle: dict) -> tuple[dict, list, list]:
    """Attach only allowlisted previews whose recorded source hashes match this bundle."""
    root = sample_dir.resolve(strict=True)
    stats_raw = read_local(root, "mesh_stats.json", 1024 * 1024)
    stats = json.loads(stats_raw)
    artifacts = stats.get("artifacts") if isinstance(stats, dict) else None
    if not isinstance(artifacts, dict):
        raise ValueError("Sample has no artifact hash record")
    for item in [*bundle["meshes"], *bundle["textures"].values()]:
        relative = item["file"]
        if artifacts.get(relative, {}).get("sha256") != item["sha256"]:
            raise ValueError("Preview source record differs from candidate")
        if digest(read_local(root, relative)) != item["sha256"]:
            raise ValueError("Preview source files differ from candidate")
    previews, records, omitted = {}, [], []
    for name in PREVIEW_NAMES:
        expected = artifacts.get(name, {}).get("sha256")
        if not isinstance(expected, str):
            omitted.append(name)
            continue
        data = read_local(root, name)
        if digest(data) != expected or not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError(f"Preview snapshot mismatch: {name}")
        previews[name] = data
        records.append({"name": name, "sha256": expected, "source": "blender_recorded_preview",
                        "source_record_sha256": digest(stats_raw)})
    return previews, records, omitted


def _uri(data: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(data).decode("ascii")


def _html(report: dict, images: dict, previews: dict) -> str:
    state = "基础检查通过 · 效果待人工审核" if report["passed"] else "基础检查存在错误 · 暂不可放行"
    rows = []
    for item in report["issues"]:
        details = json.dumps({"实际": item.get("current_value"), "期望": item.get("expected_value")}, ensure_ascii=False)
        rows.append(f'<tr><td>{escape(item["severity"])}</td><td>{escape(item["message"])}'
                    f'<details><summary>{escape(item["rule_id"])}</summary><pre>{escape(details)}</pre></details></td></tr>')
    cards = []
    for name, data in {**images, **previews}.items():
        label = LABELS.get(name, name)
        source = "候选纹理 · 基础数据检查" if name in images else "已有 Blender 预览 · 非 UE 验收"
        cards.append(f'<article><h3>{escape(label)}</h3><p>{source}</p><img loading="lazy" '
                     f'src="{_uri(data)}" alt="{escape(label)}"><p class="hash">SHA256 {digest(data)}</p></article>')
    tile = ""
    if "base_color" in images:
        tile = ('<h2>底色 3×3 重复 · 人工检查接缝和重复感</h2><p>浏览器直接重复原图；没有去缝或艺术修图。</p>'
                f'<div class="tile" style="background-image:url({_uri(images["base_color"])})"></div>')
    facts = escape(json.dumps(report["metadata"], ensure_ascii=False, indent=2))
    return '''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>环境资产 · 图片基础检查</title><style>
body{margin:0;background:#f3f5f7;color:#23313e;font:16px/1.65 system-ui,"Microsoft YaHei",sans-serif}
main{max-width:1140px;margin:40px auto;padding:0 24px 48px}h1{font-size:30px}h2{margin-top:36px}
.banner,article{background:white;border:1px solid #d4dfe5;border-radius:12px;padding:20px}
.banner{border-left:5px solid #547d85}table{width:100%;border-collapse:collapse;background:white}
td{padding:12px;border:1px solid #d4dfe5;vertical-align:top}td:first-child{width:85px}
.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px}article img{width:100%;height:auto;display:block;background:#ddd}
article h3{margin:0}article p{color:#607382;font-size:14px}.hash{overflow-wrap:anywhere;font-size:11px}
pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:12px}summary{cursor:pointer;color:#416d83}
.tile{max-width:900px;aspect-ratio:1;background-size:33.3333333333% 33.3333333333%;background-repeat:repeat;border:1px solid #c9d7e1}
@media(max-width:650px){.grid{grid-template-columns:1fr}main{padding:0 14px}h1{font-size:24px}}
</style></head><body><main><p>DCC → UE5 / 候选资产检查</p><h1>图片基础检查与人工预览</h1>''' + (
        f'<div class="banner"><strong>{state}</strong><p>本页由确定性规则生成，未使用 AI 视觉判定。'
        '效果、纹样、固定光照和角色同框由人工控制。没有批准、导入或发布资产。</p>'
        f'<p>生成时间：{escape(report["generated_at"])} · 仅对应记录中的文件哈希</p></div>'
        f'<h2>检查结果</h2><table>{"".join(rows)}</table><h2>图片与已有预览</h2>'
        f'<div class="grid">{"".join(cards)}</div>{tile}'
        '<h2>人工审核项目</h2><p>确认轮廓与转折、平铺和 UV 缝、装饰位置及设计、不同光照下的表现、'
        'UE 压缩与远近镜头、角色同框。页面是检查快照，不保存审核决定，也不会改变候选状态。</p>'
        f'<details><summary>查看检查范围、文件指纹与来源记录</summary><pre>{facts}</pre></details></main></body></html>'
    )


def prepare_image_review(manifest_path: str | Path, output_dir: str | Path | None = None,
                         *, sample_dir: str | Path | None = None) -> dict:
    """Write a new review directory; existing inputs and earlier reports remain intact."""
    manifest = Path(manifest_path).absolute()
    root = manifest.parent.resolve(strict=True)
    sample = Path(sample_dir).resolve(strict=True) if sample_dir is not None else None
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "_" + uuid4().hex[:8]
    output = (Path(output_dir) if output_dir is not None else
              root.parent / "image_reviews" / (root.name + "_" + stamp)).resolve()
    if output.exists():
        raise FileExistsError("Review output already exists; choose a new directory")
    if output.is_relative_to(root) or (sample is not None and output.is_relative_to(sample)):
        raise ValueError("Write review outputs outside candidate and sample inputs")
    checked = check_environment_images(manifest)
    report, previews = checked["report"], {}
    metadata = dict(report["metadata"])
    issues = list(report["issues"])
    if sample is not None and checked["bundle"] is not None:
        try:
            previews, metadata["previews"], omitted = _source_previews(sample, checked["bundle"])
            if omitted:
                issues.append(basic_issue("image.preview_missing", "warning", "部分预览没有来源记录，未附入页面。", omitted))
        except (OSError, ValueError, TypeError, AttributeError, RuntimeError) as exc:
            previews = {}
            issues.append(basic_issue("image.preview_source", "warning", "预览来源无法匹配当前资产，未附入模型预览。", str(exc)))
    else:
        issues.append(basic_issue("image.preview_missing", "warning", "未附入来源匹配的模型预览，需另行人工验收。"))
    metadata["review_page"] = "review.html"
    report = make_report(report["asset_name"], SOURCE, report["platform"], issues, metadata,
                         generated_at=report["generated_at"])
    page = _html(report, checked["images"], previews)
    report["metadata"]["review_page_sha256"] = digest(page.encode("utf-8"))
    # Recheck the manifest and image snapshots before writing the report.
    if metadata["manifest_sha256"] is not None:
        if digest(read_local(root, manifest.name, 1024 * 1024)) != metadata["manifest_sha256"]:
            raise ValueError("Manifest changed while preparing review")
    for role, data in checked["images"].items():
        if digest(read_local(root, metadata["textures"][role]["file"])) != digest(data):
            raise ValueError("Texture changed while preparing review")
    output.mkdir(parents=True, exist_ok=False)
    (output / "review.html").write_bytes(page.encode("utf-8"))
    save_report_csv(report, output / "EnvironmentImages.validation_report.csv")
    save_report(report, output / REPORT_NAME)
    return {"report": report, "report_file": str(output / REPORT_NAME),
            "preview_file": str(output / "review.html"), "output_dir": str(output)}
