"""仅在本人明确要求填写身份栏后，为已复核的脱敏版另建本地副本。"""

import re

from course import known, load, need, save, sha


def make(folder, data, authorized=False):
    need(authorized is True, "未获本人明确授权，保留占位符")
    widths = {
        "[图号]": 66,
        "[日期]": 67,
        "[审核人]": 40,
        "[制图人]": 40,
        "[学号]": 64,
        "[学校]": 106,
    }
    need(
        isinstance(data, dict) and data and data.keys() <= widths.keys(),
        "仅可替换指定个人栏位",
    )
    import cad
    import check

    plan = load(folder / "mapping.json")
    src = folder / "drawing.dxf"
    record = load(folder / "manifest.json")
    need(
        all(sha(folder / n) == sig for n, sig in record["artifacts"].items()),
        "先核当前脱敏版",
    )
    d = cad.ezdxf.readfile(src)
    check.check(plan, d)
    dest = folder / "private"
    need(not dest.exists(), "私人副本目录已存在，请用新版本")
    handles = {}
    for e in d.modelspace().query('TEXT[layer=="TITLE"]'):
        a = e.dxf
        field=a.text or {(288.5,30):"[学号]",(276,22):"[制图人]",(276,14):"[审核人]"}.get((a.insert.x,a.insert.y))
        if field not in data:
            continue
        value = data[field]
        if value == "" and field == "[审核人]":
            handles[a.handle] = (field,a.text)
            a.text = ""
            continue
        need(known(value) and not re.search(r"[\r\n\\%]", value), "本人栏位格式不符")
        need(
            sum(0.65 if ord(c) < 128 else 1.2 for c in value) * a.height * a.width
            <= widths[field],
            "文字过长，请缩写，不改图框",
        )
        handles[a.handle] = (field,a.text)
        a.text = value
    need(len(handles) == len(data), "占位符缺失")
    dest.mkdir()
    f = dest / "personal.dxf"
    d.saveas(f)
    new = cad.ezdxf.readfile(f)
    cad.render(new, plan["sheet_mm"], dest / "personal.png")
    for handle, (key,original) in handles.items():
        need(new.entitydb[handle].dxf.get("text", "") == data[key], "回读不一致")
        new.entitydb[handle].dxf.text = original
    check.check(plan, new)
    save(
        dest / "origin.json",
        {"原图摘要": sha(src), "副本摘要": sha(f), "变更栏位": list(data)},
    )
    return "本人版另存 private，重新展示预览。分享前复查！不得分享 private 和个人输入。"
