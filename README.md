# 空白底图到二维布局

`floorplan-layout` 是给空间设计工作流使用的 Agent Skill。它把空白或局部待布置的建筑平面发展成可核对的二维布局，再将已经确定的构件位置交给 [spatial-design](https://github.com/wunianze666-netizen/opc-space-design) 做同坐标三维、逐件查看和 PDF。主要适用于办公室、写字楼和其他可标定的室内空间。

## 安装与配合

将本仓库的 [`skill/floorplan-layout`](skill/floorplan-layout) 和 [spatial-design 目录](https://github.com/wunianze666-netizen/opc-space-design/tree/main/skill/spatial-design) 放在用户级 Skills 目录下。Codex 通常使用 `~/.agents/skills/`。已有 `spatial-design` 时，只需安装本仓库的 Skill。也可从 [Releases](https://github.com/wunianze666-netizen/floorplan-layout/releases) 下载包含安装说明的 ZIP。

启动新会话，可发送以下指令。

> 收到平面图时先判读指定页和范围。空白图先用 `$floorplan-layout` 做设计平面，再把同一组坐标交给 `$spatial-design` 做三维、逐件展示和 PDF。局部已布置的先锁定原位置再补齐。已有完整布置的直接用 `$spatial-design`。缺关键尺寸时先给概念和复尺项。

## 从命令行复跑

使用 Python 3.11 或以上及 [spatial-design 的依赖](https://github.com/wunianze666-netizen/opc-space-design/blob/main/skill/spatial-design/requirements.txt)。下面的示例假定两个项目仓库在同级目录。将输出目录改成一个新路径即可复跑。

```powershell
$spatial = "../opc-space-design/skill/spatial-design"
python -m pip install -r "$spatial/requirements.txt"
python examples/verify_handoff.py --spatial $spatial --out ./demo-handoff
```

示例执行 [临窗小团队办公室](skill/floorplan-layout/references/example-intake.json) 的判图、排布与三维交付，并核对交接前后的布局坐标。完成后可打开 `demo-handoff/delivery/设计平面图.pdf`、`demo-handoff/delivery/方案展示.pdf` 与 `demo-handoff/delivery/空间展示/整区总览.html`。

使用项目原图时，按 [交接与运行](skill/floorplan-layout/references/workflow.md) 核实坐标、门窗、结构及功能需求。需要原始 DXF 对照时可传 `--source-dxf`，已有确定的必需配套可录入 `must_have`。可施工尺寸还需项目现场与专业复核。
