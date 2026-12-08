"""Check the geometry given to planning against its raw DXF source."""
from hashlib import sha256

from shapely.geometry import LineString, Polygon

from intake import import_dxf
from model import InputError


def same_shape(first, second):
    return first.equals(second) or first.hausdorff_distance(second) <= 0.001


def checked_dxf(project, raw_path, layer_map, unit):
    if raw_path.suffix.lower() != ".dxf":
        raise InputError("来源坐标自动校核接受原始 DXF 图纸")
    reconstructed, reading = import_dxf(raw_path, project, layer_map, unit)
    original = reconstructed["geometry"]
    recorded = project["geometry"]
    if not same_shape(Polygon(original["outline"]), Polygon(recorded["outline"])):
        raise InputError("原始 DXF 的净轮廓与拟出图项目坐标不一致")
    matches = {"outline":1}
    for name, key in (("fixed","polygon"),("keep_clear","polygon"),("voids","polygon"),
                      ("exits","segment"),("windows","segment")):
        shape = Polygon if key == "polygon" else LineString
        current = [(item.get("kind"), shape(item[key])) for item in recorded.get(name, [])]
        for item in original.get(name, []):
            region = shape(item[key])
            occurrence = next((i for i,(kind,candidate) in enumerate(current)
                               if kind == item.get("kind") and same_shape(region,candidate)),None)
            if occurrence is None:
                raise InputError(f"原始 DXF 的 {name} 坐标在项目中被移位、省略或录为其他类型：{item['name']}")
            current.pop(occurrence)
        if current and name in ("voids","exits","windows"):
            raise InputError(f"项目含原始 DXF 中没有的 {name} 坐标，请核对底图版本")
        matches[name] = len(original.get(name, []))
    with raw_path.open("rb") as stream:
        fingerprint = sha256(stream.read()).hexdigest()
    return {"kind":"dxf", "filename":raw_path.name, "sha256":fingerprint,
            "input_unit_to_mm":reading["unit_to_mm"], "matched_entities":matches,
            "additional_fixed":len(recorded.get("fixed", []))-matches["fixed"],
            "unmapped_layers":reading["unmapped_layers"]}
