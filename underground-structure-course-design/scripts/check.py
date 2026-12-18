"""按本人的方案生成核查表，机检结果永远不能代替人工审查。"""

import hashlib
import math
import re


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def valid(s):
    return isinstance(s, str) and s.strip() not in ("", "待填", "未知", "待确认", "__")


def digest(f):
    return hashlib.sha256(f.read_bytes()).hexdigest()


def items(p):
    require(valid(p["member"]) and valid(p["source"]), "缺构件或原题依据")
    require(p["mode"] in ("cad", "hand"), "选择 cad 或 hand")
    for k in ["required", "chosen", "extra_checks"]:
        require(isinstance(p[k], list) and all(map(valid, p[k])), k + " 项目无效")
    require(
        len(p["sheet_mm"]) == 2
        and all(
            type(x) in (int, float) and math.isfinite(x) and x > 0
            for x in p["sheet_mm"]
        ),
        "填写图幅",
    )
    base = [
        "原题、分组与教师补充",
        "参数来源与单位",
        "净尺寸、外包、杆中心线分列及埋深基准",
        "超载取舍、工况与组合口径",
        "分层、水位折点、角域合力和一次计重",
        "荷载、内力和平衡复算",
        "构件受拉面、裂缝模型和中间量",
        "负号、上下标、引线压字、图幅越界及旧图作废",
        "所选构件计算、构造及专项验算",
        "手写计算书逐页核对",
        p["member"] + "配筋详图与定稿一致",
        "必要设计说明",
        "一页图、比例、图签及标注完整清晰",
        "实际几何及钢筋位置",
        "返修关闭及最新预览本人确认",
    ]

    base.extend(
        [
            "本次课设按内摩擦角算 Ka，K0 只记录，区分刚度比 k（其他题按其依据）",
            "定稿与历史稿分开、图内图外编号一致、章节无粘连",
            "构件分区明细与计算正文核对，不能仅查结论",
        ]
    )
    choices = {
        "顶板": [
            "上部作用、支座与跨内控制截面",
            "上下面与墙端连接、加强区和中段分别标注",
        ],
        "底板": [
            "反力口径、水压、底板自重与净荷载",
            "底面与顶面、底板墙脚、节点至支座边的转换",
        ],
        "侧墙": [
            "顶部到底部荷载变化、沿高控制截面和内外侧",
            "墙顶和墙脚连接、竖向与水平筋、剖切方向",
        ],
    }
    base.extend(choices.get(p["member"].replace("边墙", "侧墙"), []))
    base.append(
        "DXF 可编辑及图面预览" if p["mode"] == "cad" else "手绘原件尺量及全页照片"
    )
    add = {
        "整体横断面": "整体净空、外包、厚度和构件定位",
        "地下水位": "水位基准与标高",
        "荷载示意": "荷载位置、方向及口径",
        "加强区": "加强区起止及实际布置",
    }
    for x in p["required"] + p["chosen"]:
        base.append("核对视图或内容 " + x)
        if x in add:
            base.append(add[x])
    for k in ["dimensions", "bars"]:
        require(
            isinstance(p[k], dict) and p[k] and all(map(valid, p[k])), k + " 不能为空"
        )
        for name, a in p[k].items():
            require(valid(a["source"]), "缺少依据 " + name)
            if k == "dimensions":
                require(
                    all(
                        type(a[i]) in (int, float) and math.isfinite(a[i]) and a[i] > 0
                        for i in ["mm", "scale"]
                    ),
                    name + " 尺寸或比例错误",
                )
            else:
                require(
                    re.fullmatch(r"Φ[1-9]\d*(?:@[1-9]\d*(?:×[1-9]\d*)?)?", a["spec"]),
                    name + " 规格格式错误",
                )
            base.append(name + " 对照 " + a["source"])
    return list(dict.fromkeys(base + p["extra_checks"]))


def check(p, doc):
    items(p)
    audit = doc.audit()
    require(
        doc.units == 4 and not audit.has_errors and not audit.fixes,
        "非毫米图或文件需修复",
    )
    es = []

    def visit(block, seen):
        for e in block:
            l = doc.layers.get(e.dxf.layer)
            if l.is_off() or l.is_frozen() or e.dxf.get("invisible", 0):
                continue
            if e.dxftype() == "INSERT":
                n = e.dxf.name
                require(
                    n not in seen
                    and e.dxf.xscale == e.dxf.yscale == 1
                    and e.mcount == 1,
                    "缩放块、阵列或循环引用须另核",
                )
                visit(doc.blocks.get(n), seen + [n])
            else:
                es.append(e)

    visit(doc.modelspace(), [])
    for layer in ("STRUCT", "REBAR"):
        require(
            any(
                e.dxf.layer == layer
                and e.dxftype() in ("LINE", "LWPOLYLINE", "CIRCLE", "ARC", "POLYLINE")
                for e in es
            ),
            "缺实体 " + layer,
        )
    live = {e.dxf.handle: e for e in es}
    facts = {}
    for k in ["dimensions", "bars"]:
        for name, a in p[k].items():
            h = a["handle"]
            if k == "bars" and a.get("shared_with"):
                parent = p["bars"][a["shared_with"]]
                require(
                    h in facts
                    and h == parent["handle"]
                    and a["spec"] == parent["spec"]
                    and a["display"] == parent["display"],
                    "共用剖面映射不符",
                )
                continue
            require(h in live and h not in facts, "缺少或重复句柄 " + name)
            e = live[h]
            if k == "dimensions":
                require(
                    e.dxftype() == "DIMENSION"
                    and e.dimtype in (0, 1)
                    and e.dxf.get("text", "") in ("", "<>"),
                    "非线性尺寸或文字覆盖 " + name,
                )
                scale = e.override().get("dimlfac", 1)
                raw = e.get_measurement()
                shown = [
                    x.plain_text()
                    for x in e.get_geometry_block()
                    if x.dxftype() in ("TEXT", "MTEXT")
                ]
                require(
                    len(shown) == 1
                    and abs(float(shown[0]) - a["mm"]) < 0.01
                    and math.isclose(scale, a["scale"])
                    and abs(raw * scale - a["mm"]) < 0.01,
                    "尺寸冲突 " + name,
                )
                facts[h] = f"{name} {raw:g} × {scale:g} = {raw * scale:g} mm"
            else:
                require(e.dxftype() in ("TEXT", "MTEXT"), "缺配筋文字")
                s = re.sub(r"\s+", "", e.plain_text()).replace("φ", "Φ")
                require(
                    a.get("display", name) in s
                    and re.findall(r"Φ\d+(?:@\d+(?:\.\d+)?(?:×\d+)?)?", s)
                    == [a["spec"]],
                    "钢筋冲突 " + name,
                )
                facts[h] = s
    import titleblock

    require("views" in p and "title" in p, "缺少标准图签与真实视图清单")
    titleblock.verify(doc, p["sheet_mm"], p["title"], p["views"])
    require(
        all(a["scale"] in p["views"].values() for a in p["dimensions"].values()),
        "图签漏列尺寸对应比例",
    )
    require(
        {t["letter"] for t in p["hook_rules"].values()}
        == {c["letter"] for c in p["cuts"]},
        "剖切编号缺失",
    )
    def circle(h):
        e=live[h]
        require(e.dxftype()=="LWPOLYLINE" and e.closed and len(e)==2 and abs(e.dxf.const_width-.58)<1e-6 and all(q[4]==1 for q in e),"位置圈须为加粗圆环")
        return tuple((e[0][j]+e[1][j])/2 for j in (0,1))
    for face,h in p["rings"]:
        xy=circle(h)
        for side,key,wall in p["crossbars"]:
            if face!=side:continue
            bar=live[key]
            axis=int(wall)
            radius=abs(live[h][0][0]-live[h][1][0])/2
            require(abs(xy[axis]-bar[1][axis])>radius+.29+bar.dxf.const_width/2,"拉筋圈与分布筋重合，重选代表排位")
    for cut in p["cuts"]:
        axis=int(cut["wall"])
        if not cut.get("implicit"):
            arrow, wing, pointer = [live[cut[k]].dxf for k in ("arrow", "wing", "pointer")]
    
            sign = 1 if axis else -1
            tip = arrow.end
            require(
                abs(tip[axis] - cut["axis"]) < 1e-5
                and tip.isclose(wing.end)
                and abs(wing.start[axis] - cut["axis"]) < 1e-5,
                "剖切位置偏移",
            )
            require(
                sign * (tip[axis] - arrow.start[axis]) > 0
                and abs(tip[1 - axis] - arrow.start[1 - axis]) < 1e-6
                and pointer.vtx0.isclose(tip)
                and all(
                    sign * (tip[axis] - v[axis]) > 0 for v in (pointer.vtx1, pointer.vtx2)
                ),
                "投影方向反转",
            )
            require(live[cut["label"]].dxf.text == cut["letter"], "剖切编号不符")
        row = [circle(h) for h in cut["marks"]]
        require(all(abs(pt[axis] - cut["axis"]) < 1e-5 for pt in row), "剖切未穿过拉筋")
        offsets = sorted((pt[1 - axis] - cut["origin"]) * cut["scale"] for pt in row)
        hooks = sorted(
            t["offset"]
            for t in p["hook_rules"].values()
            if t["letter"] == cut["letter"]
        )
        require(
            len(offsets) == len(hooks)
            and all(abs(x - y) < 0.01 for x, y in zip(offsets, hooks)),
            "平剖肢数或坐标不符",
        )
    if "geometry" in p:
        from detail import geometry

        require(
            geometry(doc) == p["geometry"],
            "构件或钢筋坐标已偏离生成记录，需重核间距、方向及剖面",
        )
    if p.get("hook_handles"):
        require(
            p.get("plan_marks")
            and all(
                h in live
                and live[h].dxftype() == "LWPOLYLINE"
                and live[h].dxf.layer == "REBAR"
                for h in p["plan_marks"]
            ),
            "平面拉筋位置圆缺失",
        )
    else:
        require(
            valid(p.get("no_ties_reason"))
            and not any("拉筋" in name for name in p["bars"]),
            "缺双端弯钩或无拉筋设计依据",
        )
    if p.get("hook_handles"):
        for h in p["hook_handles"]:
            rule = p["hook_rules"][h]
            pieces = list(live[h].virtual_entities())
            require(
                [e.dxftype() for e in pieces] == ["LINE", "ARC", "LINE", "ARC", "LINE"],
                "弯钩段数错误",
            )
            for tail in [pieces[0], pieces[-1]]:
                require(
                    abs(
                        tail.dxf.start.distance(tail.dxf.end) * rule["scale"]
                        - rule["tail"]
                    )
                    < 0.01,
                    "弯钩直段长度与设计不符",
                )
                if rule["angle"] == 180:
                    require(
                        abs(tail.dxf.start.x - tail.dxf.end.x) < 1e-5, "回折段不平行"
                    )
            hooks = pieces[1::2]
            require(
                abs(
                    (hooks[0].dxf.center.x - rule["left"]) * rule["scale"]
                    - rule["offset"]
                )
                < 0.01,
                "剖面拉筋对应筋不符",
            )
            require(
                len(hooks) == 2
                and all(
                    math.isclose(
                        (q.dxf.end_angle - q.dxf.start_angle) % 360, rule["angle"]
                    )
                    for q in hooks
                ),
                "弯钩圆弧不符",
            )
            def wraps_bar(e):
                if (
                    e.dxf.layer == "REBAR"
                    and e.dxftype() == "LWPOLYLINE"
                    and e.closed
                    and len(e) == 2
                    and e.dxf.const_width > 0
                    and all(pt[4] == 1 for pt in e)
                ):
                    cx = (e[0][0] + e[1][0]) / 2
                    cy = (e[0][1] + e[1][1]) / 2
                    r = math.hypot(e[1][0] - e[0][0], e[1][1] - e[0][1]) / 2
                    return (
                        math.isclose(q.dxf.center.x, cx, abs_tol=1e-5)
                        and math.isclose(q.dxf.center.y, cy, abs_tol=1e-5)
                        and math.isclose(
                            q.dxf.radius - live[h].dxf.const_width / 2,
                            r,
                            abs_tol=1e-6,
                        )
                    )
                return False

            for q in hooks:
                require(
                    any(wraps_bar(e) for e in es),
                    "弯钩未包绕实际主筋",
                )
    return facts
