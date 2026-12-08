"""Turn observed bare-plan geometry into an audited 2D layout and a render handoff."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROUTES = {
    "bare": ("plan_then_render", "目标区域只有底图、固定设施或原始房间划分"),
    "partial": ("complete_then_render", "保留已定布置，只补目标范围内的空白"),
    "designed": ("render_existing", "目标区域已有可利用的家具与功能布局"),
    "unclear": ("clarify", "当前页面或清晰度不足以判断布局"),
}


class LayoutError(ValueError):
    """An input or handoff that needs correction."""


def load(path):
    with path.open(encoding="utf-8-sig") as stream:
        return json.load(stream)


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def digest(data):
    native = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(native.encode("utf-8")).hexdigest()


def strings(value, label):
    if not isinstance(value, list) or any(not isinstance(item, str) or not item.strip() for item in value):
        raise LayoutError(f"{label} 须为非空文本组成的列表")
    return value


def decide(drawing):
    if not isinstance(drawing, dict) or drawing.get("state") not in tuple(ROUTES):
        raise LayoutError("drawing.state 须为 bare、partial、designed 或 unclear")
    state = drawing["state"]
    evidence = strings(drawing.get("evidence", []), "图面证据")
    if state != "unclear" and not evidence:
        raise LayoutError("判断底图类型时至少填写一条实际看见的图面证据")
    redraw = drawing.get("redesign", False)
    if type(redraw) is not bool:
        raise LayoutError("drawing.redesign 须为布尔值，只有用户明确授权重新设计时才设为 true")
    action, reason = ROUTES[state]
    if redraw and state in ("partial", "designed"):
        action, reason = "plan_then_render", "用户已明确授权对指定范围重新设计"
    return {"status": action, "drawing_state": state, "evidence": evidence, "reason": reason}


def spatial_root(path=None):
    configured = path or os.environ.get("SPATIAL_DESIGN_HOME")
    if configured:
        candidates = [Path(configured).expanduser()]
    else:
        relative_to_skill = Path(__file__).resolve().parents[2] / "spatial-design"
        home = Path.home()
        candidates = [relative_to_skill, Path.cwd() / ".agents" / "skills" / "spatial-design"]
        if os.environ.get("CODEX_HOME"):
            candidates.append(Path(os.environ["CODEX_HOME"]) / "skills" / "spatial-design")
        candidates.extend([home / directory / "skills" / "spatial-design"
                           for directory in (".agents", ".codex", ".claude", ".gemini")])
    for candidate in candidates:
        for root in (candidate, candidate / "skill" / "spatial-design"):
            if (root / "SKILL.md").is_file() and (root / "scripts" / "run.py").is_file():
                return root.resolve()
    raise LayoutError("找不到 spatial-design。安装现有 Skill 或用 --spatial 指向它的完整目录")


def engine(root):
    sys.path.insert(0, str(root / "scripts"))
    from export import option_files
    from model import InputError, parse
    from opc import checked_layouts, rank_options, search
    from visual import plan_image
    from sheets import design_sheet
    return InputError, parse, checked_layouts, rank_options, search, plan_image, option_files, design_sheet


def out_path(path):
    path = path.resolve()
    if path.exists():
        raise LayoutError(f"输出路径已存在，请换一个目录：{path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def finish(stage, target):
    if target.exists():
        raise LayoutError(f"输出路径已被占用：{target}")
    stage.rename(target)


def write_note(stage, project, route, status, selection, pending, stats):
    lines = [f"# {project['title']} · 二维布局", "", route["reason"], ""]
    if selection:
        lines += [f"先看 [方案 {selection} 二维布置展示]({selection}/二维布置展示.pdf)。",
                  "DXF、PNG 和布局数据用同一套毫米坐标。", ""]
    else:
        lines += ["查看 [底图核对图](底图核对.png)。", stats.get("reason", "请核对项目输入。"), ""]
    if pending:
        lines += ["## 待核事项", "", *[f"- {item}" for item in pending], ""]
    if status in ("ready", "partial"):
        lines += ["## 交给 spatial-design", "", "同时传交接目录中的项目、布局及清单。"
                  "保留所选布局版本，并在原坐标上深化建模和效果展示。", ""]
    (stage / "先看这里.md").write_text("\n".join(lines), encoding="utf-8")


def check_program(contract, requirements):
    if not isinstance(contract, dict) or set(contract) - {"desks", "meeting_seats", "furniture"}:
        raise LayoutError("must_have 可列 desks、meeting_seats、furniture 三类必需功能")
    desks = contract.get("desks", 0)
    meetings = contract.get("meeting_seats", [])
    needed = contract.get("furniture", {})
    if (type(desks) is not int or desks < 0 or not isinstance(meetings, list)
            or any(type(n) is not int or n not in (4, 6, 8) for n in meetings)
            or not isinstance(needed, dict)
            or any(not key.strip() or type(count) is not int or count < 1 for key, count in needed.items())):
        raise LayoutError("must_have 中的工位、会议及家具数量格式无效")
    counts = Counter({name: requirements[name] for name in ("pantry","storage","lounge")})
    for row in requirements["furniture"].values():
        counts[row["kind"]] += row["count"]
    missing = Counter(needed) - counts
    if desks > requirements["desks"]:
        missing["工位"] = desks - requirements["desks"]
    for seats, count in (Counter(meetings) - Counter(requirements["meeting_seats"])).items():
        missing[f"{seats} 席会议组"] = count
    if missing:
        raise LayoutError("布置需求漏录必需功能：" + "、".join(f"{name} 缺 {count}" for name,count in missing.items()))


def plan(intake_path, destination, spatial=None, candidate_path=None,
         source_dxf=None, source_layers=None, source_unit=None):
    intake = load(intake_path)
    route = decide(intake["drawing"])
    if route["status"] in ("render_existing", "clarify"):
        return route
    project_raw = intake["project"]
    pending = strings(intake.get("pending", []), "待核事项")
    root = spatial_root(spatial)
    input_error, parse, checked, rank, search, draw, write_option, draw_sheet = engine(root)
    target = out_path(destination)
    try:
        project = parse(project_raw, require_confirmed=False)
        mandatory = intake.get("must_have")
        if mandatory is not None:
            check_program(mandatory, project.req)
        proof = None
        if source_dxf:
            from source_grounding import checked_dxf
            proof = checked_dxf(project_raw, source_dxf, load(source_layers) if source_layers else None, source_unit)
        if route["status"] == "complete_then_render":
            retained = strings(intake.get("retained", []), "保留物件")
            known = [name for name, kind, _ in project.fixed if kind in ("existing", "wall", "service")]
            known.extend(item["name"] for item in project.req["furniture"].values() if item.get("placement"))
            if not retained or any(known.count(name) != 1 for name in retained):
                raise LayoutError("局部补全须将每项保留物件唯一录入 geometry.fixed 或锁定家具 placement")
        confirmed = project_raw["geometry"]["confirmed"]
        project_hash = digest(project_raw)
        with tempfile.TemporaryDirectory(dir=target.parent, prefix=".floorplan-") as temporary:
            stage = Path(temporary) / "layout"
            stage.mkdir()
            save(stage / "project.json", project_raw)
            draw(project, [], "原有条件核对").save(stage / "底图核对.png")
            stats = {}
            solutions = []
            if not confirmed:
                status = "needs_geometry"
                stats = {"reason": "净轮廓、门窗、固定物或尺寸尚待确认。确认后再生成可交接布局。"}
            else:
                project = parse(project_raw)
                if candidate_path:
                    solutions, stats = checked(project, load(candidate_path))
                else:
                    solutions, stats = search(project)
                wanted = project.req["options"]
                status = "ready" if len(solutions) >= wanted else "partial" if solutions else "no_layout"
                if status == "no_layout":
                    stats.setdefault("reason", "在当前保留项、通道宽度和功能数量下未找到通过校核的布局。")
            layouts, ranking_inputs = [], []
            for index, (strategy, placement, audit) in enumerate(solutions):
                name = chr(65 + index)
                layout = {"strategy": strategy, "placements": placement}
                layouts.append(layout)
                result = {"id": name, **layout, "audit": audit}
                ranking_inputs.append(result)
                write_option(stage, project, result, export_views=False, plan_pdf=True)
                draw_sheet(stage / name, project, placement)
            pick = rank(project, ranking_inputs)["recommended_option"] if layouts else None
            manifest = {"schema": 1, "status": status, "routing": route, "selected": pick,
                        "project_sha256": project_hash, "geometry_sha256": digest(project_raw["geometry"]),
                        "options": [{"id": item["id"], "sha256": digest(layout), "passed": item["audit"]["passed"]}
                                    for item, layout in zip(ranking_inputs, layouts)],
                        "pending": pending, "search": stats}
            if proof:
                manifest["source_dxf"] = proof
            if mandatory is not None:
                manifest["must_have"] = mandatory
            if layouts:
                save(stage / "layouts.json", layouts)
            write_note(stage, project_raw, route, status, pick, pending, stats)
            save(stage / "handoff.json", manifest)
            finish(stage, target)
        return {**manifest, "out": str(target)}
    except input_error as exc:
        raise LayoutError(str(exc)) from exc


def spatial_call(root, *args):
    process = subprocess.run([sys.executable, str(root / "scripts" / "run.py"), *map(str, args)],
                             encoding="utf-8", capture_output=True,
                             env={**os.environ, "PYTHONUTF8": "1"})
    if process.returncode:
        raise LayoutError(process.stderr.strip() or process.stdout.strip() or f"spatial-design 退出 {process.returncode}")
    return json.loads(process.stdout)


def render_handoff(source, destination, spatial, option, quality, blender, brief):
    source = source.resolve()
    receipt = load(source / "handoff.json")
    if receipt.get("schema") != 1 or receipt.get("status") not in ("ready", "partial"):
        raise LayoutError("二维方案尚未通过校核，无法进入精确渲染")
    project = load(source / "project.json")
    layouts = load(source / "layouts.json")
    ids = [chr(65 + i) for i in range(len(layouts))]
    expected = [{"id": name, "sha256": digest(layout), "passed": True} for name, layout in zip(ids, layouts)]
    if (digest(project) != receipt["project_sha256"] or digest(project["geometry"]) != receipt["geometry_sha256"]
            or expected != receipt["options"]):
        raise LayoutError("项目几何或布局已变更，请重新生成二维交接件")
    selection = option or receipt["selected"]
    if selection not in ids:
        raise LayoutError("所选方案不在通过校核的二维交接清单内")
    root = spatial_root(spatial)
    target = out_path(destination)
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".floorplan-render-") as temporary:
        stage = Path(temporary) / "result"
        stage.mkdir()
        bundle = stage / "方案校核"
        snapshot = Path(temporary) / "输入"
        snapshot.mkdir()
        save(snapshot / "project.json", project)
        save(snapshot / "layouts.json", layouts)
        result = spatial_call(root, "generate", snapshot / "project.json", "--layouts", snapshot / "layouts.json",
                              "--out", bundle, *(["--brief"] if brief else []))
        if len(result["options"]) != len(layouts):
            raise LayoutError("下游没有接受全部交接布局，请核对 spatial-design 版本与约束")
        verified = spatial_call(root, "verify", bundle)
        for name, original in zip(ids, layouts):
            exported = load(bundle / name / "layout.json")
            if {key: exported[key] for key in ("strategy", "placements")} != original:
                raise LayoutError(f"下游改变了方案 {name} 的坐标或角度")
        delivery = stage / "空间展示"
        commands = ["deliver", bundle, "--option", selection, "--out", delivery, "--quality", quality]
        if blender:
            commands.extend(["--blender", blender])
        detail = spatial_call(root, *commands)
        code_error, parse, _, _, _, _, write_option, draw_sheet = engine(root)
        try:
            selected_project = parse(project)
            selected_layout = load(bundle / selection / "layout.json")
            sheet_root = Path(temporary) / "展示平面"
            sheet_root.mkdir()
            write_option(sheet_root, selected_project, selected_layout, export_views=False, plan_pdf=False)
            draw_sheet(sheet_root / selection, selected_project, selected_layout["placements"])
        except code_error as exc:
            raise LayoutError(str(exc)) from exc
        shutil.copyfile(sheet_root / selection / "二维布置展示.pdf", stage / "设计平面图.pdf")
        shutil.copyfile(bundle / "方案一页比选.pdf", stage / "方案展示.pdf")
        if (bundle / "方案说明.pdf").is_file():
            shutil.copyfile(bundle / "方案说明.pdf", stage / "完整方案说明.pdf")
        info = {"schema": 1, "status": "ready", "option": selection, "verified": verified["verified"],
                "coordinate_identity": True, "layout_sha256": detail["layout_sha256"],
                "handoff_sha256": digest(layouts[ids.index(selection)]), "rendering": detail["rendering"],
                "positioned_objects": detail["positioned_objects"], "pending": receipt["pending"],
                "spatial_design": str(root)}
        if "source_dxf" in receipt:
            info["source_dxf"] = receipt["source_dxf"]
        if "must_have" in receipt:
            info["must_have"] = receipt["must_have"]
        save(stage / "联合校核.json", info)
        finish(stage, target)
    return {**info, "out": str(target)}


def main():
    parser = argparse.ArgumentParser(description="检查空白底图，设计二维平面并交接 spatial-design")
    commands = parser.add_subparsers(dest="command", required=True)
    route = commands.add_parser("route")
    route.add_argument("intake", type=Path)
    layout = commands.add_parser("plan")
    layout.add_argument("intake", type=Path)
    layout.add_argument("--out", type=Path, required=True)
    layout.add_argument("--spatial", type=Path)
    layout.add_argument("--layouts", type=Path, help="按原坐标校核人工布局")
    layout.add_argument("--source-dxf", type=Path, help="对照原始 DXF 的轮廓与建筑构件坐标")
    layout.add_argument("--source-layers", type=Path, help="原图使用非默认图层时的角色映射 JSON")
    layout.add_argument("--source-unit", choices=("mm","cm","m","in","ft"), help="已有独立依据的 DXF 单位覆盖")
    render = commands.add_parser("present")
    render.add_argument("handoff", type=Path)
    render.add_argument("--out", type=Path, required=True)
    render.add_argument("--spatial", type=Path)
    render.add_argument("--option", choices=("A", "B", "C"))
    render.add_argument("--quality", choices=("quick", "studio"), default="quick")
    render.add_argument("--blender", type=Path)
    render.add_argument("--brief", action="store_true", help="方案 PDF 摘要，适合批量试验")
    args = parser.parse_args()
    try:
        if args.command == "route":
            result = decide(load(args.intake)["drawing"])
        elif args.command == "plan":
            if (args.source_layers or args.source_unit) and not args.source_dxf:
                raise LayoutError("使用来源图层或单位须提供 --source-dxf")
            result = plan(args.intake, args.out, args.spatial, args.layouts, args.source_dxf,
                          args.source_layers, args.source_unit)
        else:
            result = render_handoff(args.handoff, args.out, args.spatial, args.option,
                                    args.quality, args.blender, args.brief)
    except ImportError as exc:
        print(f"需要 spatial-design 的 Python 依赖：{exc}", file=sys.stderr)
        return 2
    except (ValueError, KeyError, TypeError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 3 if result["status"] == "no_layout" else 0


if __name__ == "__main__":
    raise SystemExit(main())
