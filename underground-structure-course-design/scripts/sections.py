"""只作给定假设下的一米带教学验算，不自动选筋或改用有利模型。"""

import math
import re

from course import need
from model import evidence, positive, selected


def bars(spec):
    m = re.fullmatch(r"Φ([1-9]\d*)@([1-9]\d*)", spec)
    need(m, "钢筋用 Φ直径@间距")
    d, s = map(int, m.groups())
    need(d < s, "直径必须小于间距")
    return d, math.pi * d * d * 250 / s


def metadata(p):
    v = p["design"]
    i = selected(p)
    g = p["geometry"]
    h = g[("top", "right", "bottom", "left")[i]]
    span = g["net_h" if i % 2 else "net_w"]
    labels = ["内侧", "外侧"] if i % 2 else ["上面", "下面"]
    need([f["name"] for f in v["faces"]] == labels, "面名顺序错误")
    positive(v["cover_mm"], "保护层")
    need(
        all(
            evidence(v[k])
            for k in ("steel_grade", "source", "anchor_note", "zone_basis")
        ),
        "请落实材料、分区、锚固与来源",
    )
    for f in v["faces"]:
        need(evidence(f["source"]), "缺面别依据")
        for role in ["along", "across"]:
            d, _ = bars(f[role])
            depth = positive(f[role + "_depth_mm"], "筋心深度")
            need(
                v["cover_mm"] <= depth - d / 2 and depth + d / 2 < h / 2,
                "筋心/保护层不符",
            )
        need(
            abs(f["along_depth_mm"] - f["across_depth_mm"])
            >= (bars(f["along"])[0] + bars(f["across"])[0]) / 2,
            "同面钢筋重叠",
        )
    end = 0
    for z in v["zones"]:
        if z.get("spec"):
            need(evidence(z.get("note")) and z.get("rows"), "核实分区拉筋依据及肢数")
            if "alternate_rows" in z:
                need(z["alternate_rows"], "缺少错排肢数")
        need(
            z["start_mm"] == end and z["end_mm"] > end and evidence(z["source"]),
            "分区不连续或缺出处",
        )
        end = z["end_mm"]
    need(
        end == span or (not v["zones"] and evidence(v.get("no_ties_reason"))),
        "缺分区或未覆盖全长",
    )
    return i, h, span, labels


def evaluate(p, combos):
    i, h, span, labels = metadata(p)
    v = p["design"]
    s = v["section"]
    for k in "fc ft ftk fy fyv Es alpha1 xi_b min_ratio alpha_cr shear_alpha shear_cap".split():
        positive(s[k], k)
    need(
        evidence(s["basis"]) and s["model"] in ("受弯简化", "偏压外核"),
        "必须先确定受力模型和依据",
    )
    need(
        0 < s["min_ratio"] < 1 and s["xi_b"] < 1 and len(s["limits"]) == 2,
        "检查限值和配筋率",
    )
    for lim in s["limits"]:
        positive(lim, "裂缝限值")
    out = []
    warnings = []
    fail = []
    for c in combos:
        if any(t[3] < -1e-6 for t in c["rows"][i]["sections"]):
            warnings.append("轴拉超出简化范围")
        if c["load"]["contact_min"] < 0:
            warnings.append(c["name"] + " 有效接触压力为负，需另核接触模型")
    if s["model"] == "偏压外核":
        warnings.append("偏压承载力及剪力须另作 N-M-V 专项复核，不自动判通过")
    for idx, f in enumerate(v["faces"]):
        dia, area = bars(f["along"])
        h0 = h - f["along_depth_mm"]
        factor = s["alpha1"] * s["fc"] * 1000
        sign = (1 if idx == 0 else -1) * (-1 if i == 0 else 1)
        r = dict(
            face=labels[idx],
            area=area,
            other=bars(f["across"])[1],
            h0=h0,
            minimum=s["min_ratio"] * 1000 * h,
            checks=[],
        )
        if area < r["minimum"]:
            fail.append(f["name"] + " 实配小于给定最小面积")
        for z in combos:
            row = z["rows"][i]
            x, m, shear, n = max(row["sections"], key=lambda e: e[1] * sign)
            if m * sign <= 1e-8:
                continue
            m0 = abs(m) * 1e6
            a = dict(case=z["name"], kind=z["kind"], x=x, m=m, n=n, v=shear)
            if n < 0:
                warnings.append("存在轴拉，超出本简化模型")
            if z["kind"] == "承载" and s["model"] == "受弯简化":
                alpha = m0 / (factor * h0 * h0)
                a.update(alpha=alpha)
                if alpha > 0.5:
                    fail.append(f["name"] + " 压区方程无实解")
                else:
                    xi = 1 - math.sqrt(1 - 2 * alpha)
                    As = factor * h0 * xi / s["fy"]
                    a.update(xi=xi, As=As)
                    if (
                        xi > s["xi_b"]
                        or As > area
                        or area * s["fy"] / (factor * h0) > s["xi_b"]
                    ):
                        fail.append(f["name"] + " 受弯超限或超出单筋假设")
            elif z["kind"] == "正常":
                if s["model"] == "受弯简化":
                    stress = m0 / (0.87 * h0 * area)
                else:
                    ex = [
                        e
                        for e in s["external"]
                        if e["case"] == z["name"] and e["face"] == f["name"]
                    ]
                    if len(ex) != 1:
                        warnings.append(f["name"] + " 缺对应偏压钢筋应力依据")
                        r["checks"].append(a)
                        continue
                    e = ex[0]
                    need(
                        n > 0
                        and evidence(e["source"])
                        and abs(e["N"] - n) < 0.01
                        and abs(e["M"] - m) < 0.01
                        and abs(e["x"] - x) < 0.001,
                        "外核数据及当前截面 N、M 不符",
                    )
                    stress = positive(e["stress"], "偏压应力")
                    a["source"] = e["source"]
                rho = max(0.01, area / (500 * h))
                cs = min(65, max(20, f["along_depth_mm"] - dia / 2))
                psi = min(1, max(0.2, 1.1 - 0.65 * s["ftk"] / (rho * stress)))
                crack = (
                    s["alpha_cr"]
                    * psi
                    * stress
                    / s["Es"]
                    * (1.9 * cs + 0.08 * dia / rho)
                )
                a.update(
                    rho=rho,
                    cs=cs,
                    psi=psi,
                    stress=stress,
                    w=crack,
                    limit=s["limits"][idx],
                )
                if crack > a["limit"]:
                    fail.append(f["name"] + " 裂缝超限")
            r["checks"].append(a)
        out.append(r)
    # 按每个连续分区复核剪力，底板及左墙局部轴与图上放样轴相反。
    shear = []
    from model import integ, stations

    for z in combos:
        if z["kind"] != "承载":
            continue
        row = z["rows"][i]
        lo = row["sections"][0][0]
        path = z["load"]["lines"][i]
        v0 = row["ends"][0][2]
        for zone in v["zones"] or [
            dict(start_mm=0, end_mm=span, name="全段", spec=None)
        ]:
            left, right = zone["start_mm"], zone["end_mm"]
            if i >= 2:
                left, right = span - right, span - left
            pos = stations(path, v0, lo + left / 1000, lo + right / 1000)
            V, x = max((abs(v0 - integ(path, t)[0]), t) for t in pos)
            h0 = min(r["h0"] for r in out)
            vc = s["shear_alpha"] * s["ft"] * h0
            cap = s["shear_cap"] * s["fc"] * h0
            av = 0
            if zone["spec"] and s["verified_ties"] is True:
                need(p["drawing"]["strip_mm"] == 1000, "按肢数验算限 1 m 带")
                legs = min(
                    len(zone[k]) for k in ("rows", "alternate_rows") if k in zone
                )
                d, pitch = map(int, zone["spec"].split("×")[0][1:].split("@"))
                av = legs * math.pi * d * d / 4 / pitch
            total = min(cap, vc + s["fyv"] * av * h0 / 1000)
            shear.append(
                dict(
                    case=z["name"],
                    zone=zone["name"],
                    V=V,
                    x=x,
                    vc=vc,
                    area=av,
                    cap=cap,
                    total=total,
                )
            )
            if V > total:
                fail.append(zone["name"] + " 剪力超给定课堂公式限值")
    return dict(
        faces=out, shear=shear, failed=sorted(set(fail)), pending=sorted(set(warnings))
    )


def roles(p):
    d = p["design"]
    out = {
        "构件": p["member"] + ("·" + p["wall_side"] if p["member"] == "侧墙" else ""),
        "混凝土": p["concrete"]["grade"],
        "钢筋": d["steel_grade"],
        "厚度": str(metadata(p)[1]),
        "保护层": str(d["cover_mm"]),
        "锚固": d["anchor_note"],
    }
    for f in d["faces"]:
        for k, role in [
            ("along", "竖向" if p["member"] == "侧墙" else "跨向"),
            ("across", "水平" if p["member"] == "侧墙" else "纵向"),
        ]:
            out[f["name"] + role] = f[k]
    for z in d["zones"]:
        key = f"{z['name']} {z['start_mm']}–{z['end_mm']}"
        need(key not in out, "分区键重复")
        out[key] = z["spec"] or "无附加筋"
    return out
