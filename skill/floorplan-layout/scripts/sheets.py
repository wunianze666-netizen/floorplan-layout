"""Add a use legend and numbered positions to the coordinate-checked 2D drawing."""
from collections import OrderedDict
from pathlib import Path

from PIL import Image, ImageDraw

from export import image_pdf
from layout import footprint, template, use_of
from visual import BG, INK, MUTED, font, shorten

STANDARD = {"work":"办公工位", "meeting":"会议席位", "pantry":"茶水柜",
            "lounge":"会客休息组", "storage":"储物柜"}
GREEN = "#376353"
PALE_GREEN = "#e5ede3"
WHITE = "#fffdf7"


def groups(project, placements):
    groups = OrderedDict()
    for placement in placements:
        token = placement["type"]
        shape = footprint(placement, project)
        use = use_of(token, project)
        unit = "组"
        if use == "work":
            name = next((name for name,row in project.req["work_groups"].items() if row["polygon"].covers(shape)),
                        STANDARD["work"])
            count, unit = template(token, project).desks, "席"
        elif use == "meeting":
            name = STANDARD[use]
            count, unit = sum(piece[0] == "meeting_chair" for piece in template(token, project).pieces), "席"
        else:
            name = project.req["furniture"].get(token,{}).get("name", STANDARD.get(use,use))
            count = 1
        key = name, unit
        if key not in groups:
            groups[key] = {"name":name, "count":0, "unit":unit, "positions":[]}
        group = groups[key]
        group["count"] += count
        group["positions"].append(shape.centroid)
    return list(groups.values())


def design_sheet(folder: Path, project, placements):
    with Image.open(folder / "平面图.png") as source:
        sheet = Image.new("RGB",(2040,source.height),BG)
        sheet.paste(source,(0,0))
    draw = ImageDraw.Draw(sheet)
    draw.rounded_rectangle((1553,149,2007,989),radius=22,fill=WHITE,outline="#c5cec1",width=2)
    draw.text((1584,179),"布置索引",font=font(33,True),fill=INK)
    draw.text((1585,224),"编号对应图上家具组或功能区",font=font(20),fill=MUTED)
    draw.line((1584,263,1973,263),fill="#c5cec1",width=2)
    left, lower, right, upper = project.outline.bounds
    s = min(1220/(right-left),655/(upper-lower))
    base_x = 780-(right-left)*s/2
    base_y = 200+(655+(upper-lower)*s)/2
    used = []
    rows = groups(project,placements)
    for i,row in enumerate(rows[:14],1):
        tag = f"{i:02d}"
        y = 293 + (i-1)*44
        draw.rounded_rectangle((1584,y-6,1624,y+25), radius=6, fill=PALE_GREEN)
        draw.text((1604,y+9),tag,font=font(16,True),fill=GREEN,anchor="mm")
        label = shorten(draw,row["name"],font(20),255)
        draw.text((1640,y),label,font=font(20),fill=INK)
        draw.text((1973,y),f'{row["count"]} {row["unit"]}',font=font(18),fill=MUTED,anchor="ra")
        locations = [(base_x+(point.x-left)*s,base_y-(point.y-lower)*s) for point in row["positions"]]
        center = locations[0]
        for x,y in locations:
            if all((x-u)**2+(y-v)**2>36**2 for u,v in used):
                center = (x,y)
                break
        x,y = center
        used.append(center)
        draw.ellipse((x-14,y-14,x+14,y+14),fill=GREEN,outline=WHITE,width=2)
        draw.text((x,y+1),tag,font=font(14,True),fill=WHITE,anchor="mm")
    if len(rows)>14:
        draw.text((1585,923),f"另有 {len(rows)-14} 类见同版清单及 DXF。",font=font(17),fill=MUTED)
    draw.text((1585,958),"尺寸、通行及开口详见左图与毫米 DXF",font=font(16),fill=MUTED)
    sheet.save(folder / "二维布置展示.png")
    image_pdf(sheet, folder / "二维布置展示.pdf")
