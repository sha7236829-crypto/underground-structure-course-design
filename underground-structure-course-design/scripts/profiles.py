"""按所选构件独立检查表面、坐标、连接和节点。布局来自个人方案。"""

from course import need
from model import evidence
from sections import metadata


def roof(d):
    return "顶板 · 跨向自左墙内面起，核支座顶面、跨内底面与墙顶连接"


def base(d):
    return "底板 · 自左墙内面放样，核底面保护层、墙脚锚入和上面受拉区"


def wall(d):
    return "侧墙 · 自底板顶面向上放样，核内外面、两端连接与水平筋"


def view(p, ident):
    i, h, span, _ = metadata(p)
    d = p["design"]
    a = p["drawing"]
    need(evidence(a["design_reason"]), "先提出布局并说明与本人定稿的关系")
    label = {"底板": base, "顶板": roof, "侧墙": wall}[p["member"]](d)
    keep = [
        "strip_mm",
        "plan_centers",
        "section_centers",
        "views",
        "design_reason",
        "ends_mm",
        "node",
        "scale",
        "section_scale",
        "mark_radius_mm",
        "font",
        "show_cuts",
        "distribution",
        "break_lines",
    ]
    v = {k: a[k] for k in keep if k in a}
    v.update(
        {
            k: d[k]
            for k in [
                "faces",
                "zones",
                "cover_mm",
                "steel_grade",
                "anchor_note",
                "no_ties_reason",
                "zone_basis",
                "source",
            ]
        }
    )
    v.update(
        member=p["member"],
        span_mm=span,
        thickness_mm=h,
        material=p["concrete"]["grade"] + " / " + d["steel_grade"],
        notes=a["notes"],
        sheet_mm=[420, 297],
        revision=ident,
        layout="personal",
        profile=label,
    )
    if i % 2 or v["views"] == "combined":
        if d["anchor_note"] not in v["notes"]:
            v["notes"] = [d["anchor_note"]] + list(v["notes"])
    need(1 <= len(v["notes"]) <= 3, "预留一条说明给本人锚固依据")
    return v
