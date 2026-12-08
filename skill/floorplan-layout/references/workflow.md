# 交接与运行

## 找对底图并录入

- 从用户要求确定目标楼层、范围和输入页，保留图号、版本、日期和标注来源。对原始、拆除、新建、家具布局图分别观察。图名用来定位，是否需要设计由图上实际布置决定。
- CAD 先用 `spatial-design/scripts/run.py inspect` 查真实图层与单位。拆块前确认墙、家具、开口与标注层。需要时用 `import-dxf` 映射。DWG 由有权限的 CAD 导出 DXF 或带尺寸 PDF。
- PDF、图片先用 `inspect --preview ... --page ...` 生成可核对的图。视觉描图以已知尺寸标定，正投影图用两个方向的标注交叉复核。遇到禁止按比例量图、变形、缺尺寸、糊图时用实测或图内数值确认。固定墙要留出真实门洞；外部开口与内部可达门前点分别记录。
- `geometry.confirmed` 仅在当前项目范围已核实净边界、单位、出口、开口和固定物后使用。未知净高单列。缺关键几何时可先导出方案示意和补测信息；严格交接入口会停在 `needs_geometry`。

## 输入和路由

用 [输入样例](example-intake.json) 起步。字段 `drawing.state` 是宿主在看完指定图面的判断，脚本按该值路由。各状态至少给出一条观察证据，例如「有厕所洁具，但办公室只有轴线」，或「20 工位已经分两组排好，并有会议桌和服务台」。`unclear` 可暂缺证据。用户明确批准重做指定区域时可设 `drawing.redesign`。

`project` 直接采用 `spatial-design` 项目 JSON。坐标统一为毫米，原点和 Y 方向在导出前确认。查现有 Skill 的 `references/project-input.md` 了解 `fixed`、`exits`、`keep_clear`、`voids`、`zones`、`required_approaches` 和家具类型。

`partial` 下，`retained` 列出需要保留的布置名称。相同名称对应一个 `geometry.fixed` 中的保留物件、墙体或设备，也可对应一条带 `placement` 的家具。保留件的取用空间、禁改范围和空白设计区分别建约束。请在 `requirements` 中只统计本次需要排布或核算的物件，避免把同一家具同时列作固定物和新增设施。其他现场待核问题写进 `pending`。

明确的必需数量可加入 `must_have`，独立于拟布置的 `project.requirements`。例如 `{"desks":14,"meeting_seats":[6],"furniture":{"print_station":1,"recycling_station":1}}`。先按用户原话登记必需项，再按候选方案填布置数量。脚本若检测到少填会提示缺项。动线检查点仍需用图上坐标录入，必需数量清单不能替代可达性检查。

## 逐阶段运行

先安装 [spatial-design](https://github.com/wunianze666-netizen/opc-space-design) 的完整目录，使用具备它的 Python 依赖的解释器。可用相邻的 Skill 目录、`--spatial` 参数或环境变量 `SPATIAL_DESIGN_HOME`。Windows 下可以直接调用现有 Skill 的 `.venv\Scripts\python.exe`。

```powershell
python scripts/floorplan.py route ./入场.json
python scripts/floorplan.py plan ./入场.json --spatial ./spatial-design --out ./二维方案
python scripts/floorplan.py present ./二维方案 --spatial ./spatial-design --out ./整套交付
```

原始 DXF 可读时，给 `plan` 加 `--source-dxf ./原始结构图.dxf`，有自定义图层时同时传与导入一致的 `--source-layers ./图层映射.json`。这一步按坐标核对净轮廓、原柱墙、原门窗、洞口和禁占区，附原图 SHA-256。PDF/图片仍按图上已知尺寸与人工核对记录确认。若原图允许增设隔断，保留原状几何并说明新增内容。

需要优先使用人为构思的布局时，`plan --layouts ./手排候选.json`。每套含 `strategy` 与 `placements`，按现有 Skill 的格式输入并校核。增配配套或更改家具尺寸后从二维阶段重新出版本。

`ready` 达到期望候选数。 `partial` 至少有一个候选通过但候选数未满。 `no_layout` 须检查冲突。可接受一套时使用已通过方案修改配置；复测改用新的输出目录并保留失败记录。同一条件没找到方案时避免生成看似可用的精确效果图。

`present` 会让现有 Skill 重新核对交接文件、几何和坐标。确认布局后，用现有 `interior` 和整区说明补足饰面、用途和机位。若深化导致布置变化，生成新的二维版本。 `--quality studio --blender <可执行文件>` 用于本地精渲染。若只有图像生成能力，用带门窗及家具位置的二维平面和现有 Skill 的锁定图作参考，明确表现效果与定位资料的区别。

已有设计由现有 Skill 直接读取，能提取坐标时用 `generate --layouts`、`verify`、`deliver`，多页完整报告省略 `--brief`。抽取不全时可先按原图做材质表现，收齐关键尺寸后补精确交付。

## 功能和现场条件的交接

从任务书逐项点名所在房间、具体家具和服务点。出图后把卧室、湿区、设备与保留区一起复核；检查门前和需要跨区的连接点。选中的布局文件要能对应每个主要家具，保留位置、型号待定项和所有需要复尺的图注。照片风格或效果图颜色可另行讨论。

## 联合交付入口

优先发推荐平面 PDF、设计说明 PDF、同坐标三维及空间效果图。使用 `present` 的目录可打开 `空间展示/整区总览.html` 逐件查看尺寸和位置，并提供毫米 DXF。将本次标定依据、输入版本和待核事项一并附上。现场未核实的项目不要标成可直接施工。
