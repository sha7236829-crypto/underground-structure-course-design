"""课堂闭合刚架。输入 mm，输出按结构纵向一米。"""

import math

from course import coefficient, known, need, number

MEMBERS = ["顶板", "右墙", "底板", "左墙"]


def positive(v, k, zero=False):
    need(number(v) and (v >= 0 if zero else v > 0), "核实 " + k)
    return v


def evidence(t):
    return (
        known(t)
        and t.strip().upper()
        not in ("FAIL", "PENDING", "NOT_CHECKED", "NOT_APPLICABLE", "NO", "N/A")
        and not any(
            s in t
            for s in (
                "否决",
                "不同意",
                "未同意",
                "未通过",
                "不接受",
                "不合格",
                "尚有",
                "错误",
                "不正确",
                "不通过",
                "不满意",
                "未解决",
                "没检查",
                "尚未",
                "不同意",
                "未确认",
                "没有确认",
                "不一致",
                "未检查",
                "待定",
                "不认可",
                "不确认",
                "未完成",
                "暂算",
                "待核",
                "未复核",
                "未通过",
                "不合格",
                "没有检查",
                "待确认",
            )
        )
    )


def inputs(p):
    for k in ("title", "source", "group", "confirmed", "scope"):
        need(evidence(p[k]), "待确认 " + k)
    need(len(p["combinations"]) >= 2, "补齐承载与正常组合")
    need(p["member"] in ("底板", "顶板", "侧墙"), "请确认选件")
    if p["member"] == "侧墙":
        need(p["wall_side"] in ("left", "right"), "确认墙侧")
    for a in ("frame", "contact", "corners"):
        need(evidence(p["assumptions"][a]), "缺模型依据 " + a)
    need(
        p.get("model_confirmed") is True,
        "先确认单层无黏性土、均布地面作用、线性基底与角域简化适用",
    )
    for item in p["decisions"]:
        need(
            all(evidence(item[k]) for k in ("issue", "choice", "basis", "impact")),
            "未关闭的条件冲突",
        )
    g = p["geometry"]
    w, h, l, r, t, b, z, u = [
        positive(g[k], k, k in ("burial", "water")) / 1000
        for k in ("net_w", "net_h", "left", "right", "top", "bottom", "burial", "water")
    ]
    s = p["soil"]
    c = p["concrete"]
    need(s["cohesion"] == 0, "仅处理无黏性单层土")
    for k in ["gamma", "submerged", "water_weight"]:
        positive(s[k], k)
    for k in ["gamma", "E_MPa"]:
        positive(c[k], k)
    for a in [s["source"], s["surcharge_basis"], c["grade"], c["source"]]:
        need(evidence(a), "补充材料、土层或超载依据")
    positive(s["surcharge"], "超载", True)
    need(s["submerged"] <= s["gamma"], "校核浮重度与天然重度")
    ka = coefficient(s["phi_deg"], s["K0"])["Ka"]
    if s["surcharge"] > 0:
        need(
            any(v["Qv"] or v["Qh"] for v in p["combinations"]), "有超载但所有组合均漏掉"
        )
    ids = set()
    for v in p["combinations"]:
        need(
            evidence(v["source"]) and evidence(v["name"]) and v["name"] not in ids,
            "工况名称重复或无依据",
        )
        ids.add(v["name"])
        need(v["kind"] in ("承载", "正常"), "组合类型错误")
        for k in ["Gv", "Gh", "Qv", "Qh"]:
            positive(v[k], k, k.startswith("Q"))
    need(
        {v["kind"] for v in p["combinations"]} == {"承载", "正常"},
        "承载与正常组合均需提供",
    )
    need(
        w > 0 and h > 0 and all(max(l, r, t, b) < sz for sz in (w, h)),
        "核对单位或转专项模型",
    )
    return dict(
        w=w,
        h=h,
        l=l,
        r=r,
        t=t,
        b=b,
        z=z,
        water=u,
        B=w + l + r,
        D=h + t + b,
        L=w + (l + r) / 2,
        H=h + (t + b) / 2,
        Ka=ka,
        top=z + t / 2,
        base=z + t + h + b / 2,
    )


def selected(p):
    return {"顶板": 0, "底板": 2, "侧墙": 1 if p["wall_side"] == "right" else 3}[
        p["member"]
    ]


def splitline(z1, z2, water, f):
    return [(x - z1, f(x)) for x in sorted({z1, z2, min(z2, max(z1, water))})]


def loads(p, a, c):
    s = p["soil"]
    gamma = p["concrete"]["gamma"]
    t, b, l, r, z, u, B, H, L, h = [a[k] for k in "t b l r z water B H L h".split()]
    G, J, Q, R = [c[k] for k in ["Gv", "Gh", "Qv", "Qh"]]

    def soil(y):
        return min(u, y) * s["gamma"] + max(0, y - u) * s["submerged"]

    def water(y):
        return max(0, y - u) * s["water_weight"]

    q = s["surcharge"]

    def side(y):
        return J * (a["Ka"] * soil(y) + water(y)) + R * q * a["Ka"]

    over = soil(z) + water(z)
    qt = G * (over + t * gamma) + Q * q
    wl, wr = G * gamma * l * h, G * gamma * r * h
    total = B * (G * (over + (t + b) * gamma) + Q * q) + wl + wr
    qb = total / B - G * b * gamma
    # 角域竖向作用折至相邻轴线节点；关于左轴取矩，求平衡所需的线性反力斜率。
    al, ar = l / 2, r / 2
    lever = L**2 / 2 + ar * L
    k = L / 2 - B / 2 + al
    second = L**3 / 12 + k * L**2 / 2 + ar * L * (al + L + ar / 2 - B / 2)
    slope = (wr * L - (qb - qt) * lever) / second
    endL = qb + slope * (al - B / 2)
    endR = qb + slope * (al + L - B / 2)
    pl = al * (qb + slope * (al / 2 - B / 2))
    pr = ar * (qb + slope * (B - ar) / 2)
    pts = splitline(a["top"], a["base"], u, side)

    def corners(x, y):
        edges = splitline(x, y, u, side)
        return sum((b - a) * (v + w) / 2 for (a, v), (b, w) in zip(edges, edges[1:]))

    ht = corners(z, a["top"])
    hb = corners(a["base"], z + a["D"])
    lines = [
        [(0, qt), (L, qt)],
        pts,
        [(0, endR), (L, endL)],
        [(H - x, y) for x, y in reversed(pts)],
    ]
    return dict(
        lines=lines,
        over=over,
        roof=qt,
        total=total,
        mean=total / B,
        slope=slope,
        contact_min=total / B - abs(slope) * B / 2 - G * water(z + a["D"]),
        uplift=water(z + a["D"]) * B,
        weights=[wl, wr],
        cornerH=[ht, hb],
        cornerV=[al * qt, ar * qt, -pr, -pl],
        bottom=[endL, endR],
    )


def integ(pts, x):
    # 荷载合力与关于当前截面的一阶矩
    q = m = 0.0
    for (a, v), (b, w) in zip(pts, pts[1:]):
        t = min(b, x) - a
        if t <= 0:
            break
        change = (w - v) * t / (b - a)
        area = t * (v + change / 2)
        q += area
        m += (x - a) * area - t * t * (v / 2 + change / 3)
    return q, m


def stations(pts, startV, left, right):
    roots = [left, right]
    for (a, v), (b, w) in zip(pts, pts[1:]):
        lo = max(a, left)
        hi = min(b, right)
        if hi <= lo:
            continue
        roots.extend([lo, hi])
        dv = (w - v) / (b - a)
        rem = startV - integ(pts, a)[0]
        candidates = []
        if abs(dv) < 1e-10:
            if abs(v) > 1e-10:
                candidates = [rem / v]
        elif v * v + 2 * dv * rem >= 0:
            root = math.sqrt(v * v + 2 * dv * rem)
            candidates = [(-v + root) / dv, (-v - root) / dv]
        if abs(dv) > 1e-10:
            candidates.append(-v / dv)
        roots.extend(a + t for t in candidates if lo < a + t < hi)
    return sorted(set(round(z, 10) for z in roots + [(left + right) / 2]))


def solve(p, a, c):
    import numpy as np

    d = loads(p, a, c)
    lines = d["lines"]
    # 杆件长度直接取各自路径终点。
    th = [a[k] for k in ("t", "r", "b", "l")]
    EI = [p["concrete"]["E_MPa"] * 1000 * t**3 / 12 for t in th]
    # 顺时针闭环，局部正载指向内部。移除三个刚体运动，保留上下板相对横移。
    mat = np.zeros((5, 5))
    rhs = np.zeros(5)
    members = []
    for i, path in enumerate(lines):
        h = path[-1][0]
        j = (i + 1) % 4
        T = np.zeros((4, 5))
        T[1, i] = T[3, j] = 1
        if i == 1:
            T[0, 4] = -1
        if i == 3:
            T[2, 4] = 1
        k = (
            EI[i]
            / h**3
            * np.array(
                [
                    [12, 6 * h, -12, 6 * h],
                    [6 * h, 4 * h * h, -6 * h, 2 * h * h],
                    [-12, -6 * h, 12, -6 * h],
                    [6 * h, 2 * h * h, -6 * h, 4 * h * h],
                ]
            )
        )
        f = np.zeros(4)
        for (x, v), (y, w) in zip(path, path[1:]):
            for z, weight in [
                (-math.sqrt(0.6), 5 / 9),
                (0, 8 / 9),
                (math.sqrt(0.6), 5 / 9),
            ]:
                u = (z + 1) / 2
                r = (x + u * (y - x)) / h
                f += (
                    weight
                    * (y - x)
                    / 2
                    * (v + u * (w - v))
                    * np.array(
                        [
                            1 - 3 * r * r + 2 * r**3,
                            h * r * (1 - r) ** 2,
                            3 * r * r - 2 * r**3,
                            -h * r * r * (1 - r),
                        ]
                    )
                )
        mat += T.T @ k @ T
        rhs += T.T @ f
        members.append((T, k, f))
    x = np.linalg.solve(mat, rhs)
    forces = [k @ T @ x - f for T, k, f in members]
    # 复算：四个角点截面弯矩作未知量，独立按分段多项式积分余能，约束侧向平衡。
    from energy import moments

    alt = moments(p, c)
    main = np.array([v[1] for v in forces])
    diff = float(max(abs(alt - main)))
    residual = float(max(abs(mat @ x - rhs)))
    need(
        diff <= 1e-6 * max(1, max(abs(main))) and residual < 1e-6,
        "独立复算或节点平衡失败",
    )
    ht, hb = d["cornerH"]
    av, bv, cv, dv = d["cornerV"]
    wl, wr = d["weights"]
    axial = [
        ht - forces[3][2],
        bv - forces[0][2],
        hb - forces[1][2],
        -dv - forces[2][2],
    ]
    rows = []
    for i, (e, path) in enumerate(zip(forces, lines)):
        h = path[-1][0]
        lo = th[(i - 1) % 4] / 2
        hi = h - th[(i + 1) % 4] / 2

        def values(t):
            q, m = integ(path, t)
            n = axial[i] + [0, wr, 0, -wl][i] * min(1, max(0, (t - lo) / (hi - lo)))
            return list(map(float, [t, e[1] - e[0] * t - m, -e[0] - q, n]))

        need(abs(values(h)[1] + e[3]) < 1e-6, "杆端回代失败")
        rows.append(
            dict(
                name=MEMBERS[i],
                EI=EI[i],
                fixed=(-members[i][2]).tolist(),
                ends=[values(0), values(h)],
                sections=[values(t) for t in stations(path, -e[0], lo, hi)],
                series=[values(t) for t in np.linspace(0, h, 101)],
            )
        )
    err = max(
        abs(av - forces[0][0] - axial[3] + wl),
        abs(cv + forces[2][0] + axial[1] + wr),
        abs(ht - forces[1][0] - axial[0]),
        abs(hb - forces[3][0] - axial[2]),
    )
    need(err < 1e-6, "角节点合力未闭合")
    return dict(
        name=c["name"],
        kind=c["kind"],
        load=d,
        matrix=mat.tolist(),
        rhs=rhs.tolist(),
        solution=x.tolist(),
        alternate=alt.tolist(),
        difference=diff,
        residual=max(err, residual),
        rows=rows,
    )
