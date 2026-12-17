"""图文共用的弯钩口径。"""

import re

from course import need


def hook_angle(z):
    from model import evidence

    a = z.get("hook_deg", 135)
    need(a in (135, 180), "仅支持 135° 或 180°")
    need(
        a == 135 or evidence(z.get("hook_basis")),
        "180° 回弯须有本题依据，不能只凭参考图",
    )
    for claimed in re.findall(r"(135|180)\s*[°度]", z.get("note", "")):
        need(int(claimed) == a, "拉筋说明与角度冲突")
    for claimed in re.findall(
        r"直段(?:长度)?\s*[=:：为取]?\s*([\d.]+)\s*mm", z.get("note", ""), re.I
    ):
        need(abs(float(claimed) - z["tail_mm"]) < 0.01, "拉筋说明与直段长度冲突")
    return a


def hook_note(z):
    return f"{hook_angle(z)}° 双端弯钩，直段 {z['tail_mm']:g} mm"
