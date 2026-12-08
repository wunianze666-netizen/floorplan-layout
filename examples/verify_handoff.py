"""Verify the published floorplan-layout to spatial-design handoff on a synthetic office."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys


SKILL = Path(__file__).resolve().parents[1] / "skill" / "floorplan-layout"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def run(*args):
    command = [sys.executable, str(SKILL / "scripts" / "floorplan.py"), *map(str, args)]
    result = subprocess.run(
        command, capture_output=True, encoding="utf-8",
        env={**os.environ, "PYTHONUTF8": "1"},
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip())
    return json.loads(result.stdout)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spatial", required=True, type=Path, help="Installed spatial-design Skill path")
    parser.add_argument("--out", required=True, type=Path, help="An unused output directory")
    args = parser.parse_args()

    sample = SKILL / "references" / "example-intake.json"
    spatial = args.spatial.resolve()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    drawing = run("route", sample)
    if drawing["status"] != "plan_then_render":
        raise RuntimeError("Blank reference drawing did not route to 2D planning.")

    plan = out / "plan"
    delivery = out / "delivery"
    planned = run("plan", sample, "--spatial", spatial, "--out", plan)
    if planned["status"] not in ("ready", "partial"):
        raise RuntimeError("The example produced no usable 2D layout.")

    verified = run("present", plan, "--spatial", spatial, "--out", delivery, "--brief")
    option = verified["option"]
    candidate = read_json(plan / "layouts.json")[ord(option) - ord("A")]
    exported = read_json(delivery / "方案校核" / option / "layout.json")
    if candidate["placements"] != exported["placements"]:
        raise RuntimeError("Furniture coordinates changed after handoff.")

    files = [
        delivery / "设计平面图.pdf",
        delivery / "方案展示.pdf",
        delivery / "空间展示" / "整区总览.html",
        delivery / "空间展示" / "平面图.dxf",
    ]
    if not verified["verified"] or not verified["coordinate_identity"] or not all(
        path.is_file() and path.stat().st_size > 0 for path in files
    ):
        raise RuntimeError("The downstream review or export is incomplete.")
    print(json.dumps({
        "verified": True, "coordinate_identity": True, "option": option,
        "positioned_objects": verified["positioned_objects"],
        "files": [path.relative_to(out).as_posix() for path in files],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
