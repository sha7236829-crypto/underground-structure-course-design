"""从求解结果画图，不从示例取图。"""

import matplotlib
import numpy as np

matplotlib.use("Agg")
from course import need
from matplotlib import font_manager
from matplotlib import pyplot as plt
from model import MEMBERS, integ, selected

NAMES = [
    "横断面几何",
    "埋深与地下水位",
    "分布作用",
    "节点与计算体系",
    "固定端弯矩图（kN·m，按1 m板带）",
    "组合弯矩图（kN·m，按1 m板带）",
    "弯矩包络图（kN·m，按1 m板带）",
    "剪力图（kN，按1 m板带）",
]


def draw(p, r, folder):
    a = r["geo"]
    C = r["cases"]
    i = selected(p)
    base = max(
        (c for c in C if c["kind"] == "承载"),
        key=lambda z: max(abs(v[1]) for v in z["rows"][i]["sections"]),
    )
    c = base["load"]
    L, H = a["L"], a["H"]
    B, D = a["B"], a["D"]
    fonts = {x.name for x in font_manager.fontManager.ttflist}
    cn = next(
        (
            n
            for n in [
                "Microsoft YaHei",
                "SimHei",
                "Noto Sans CJK SC",
                "SimSun",
                "WenQuanYi Zen Hei",
            ]
            if n in fonts
        ),
        None,
    )
    need(cn, "缺中文字体，请先配置中文字体或交付手绘数据")
    plt.rcParams.update(
        {"font.family": cn, "axes.unicode_minus": False, "font.size": 10}
    )
    frame = np.array([[0, H], [L, H], [L, 0], [0, 0], [0, H]])

    def start():
        fig, ax = plt.subplots(figsize=(7.6, 3.18), layout="constrained")
        return fig, ax

    def end(n, axis=False):
        if not axis:
            ax.axis("off")
            ax.set_aspect("equal")
            ax.margins(0.14, 0.2)
        else:
            ax.grid(alpha=0.22)
            ax.axhline(0, lw=0.7, c="k")
        fig.savefig(folder / f"fig{n}.png", dpi=175)
        plt.close(fig)

    def rect(x, y, w, h):
        ax.plot([x, x + w, x + w, x, x], [y, y, y + h, y + h, y], c="black", lw=1.4)

    def label(x, y, msg):
        ax.text(
            x,
            y,
            msg,
            ha="center",
            va="center",
            bbox=dict(facecolor="white", alpha=0.88, pad=0.2, edgecolor="none"),
        )

    fig, ax = start()
    rect(0, 0, B, D)
    rect(a["l"], a["b"], a["w"], a["h"])
    ax.plot(frame[:, 0] + a["l"] / 2, frame[:, 1] + a["b"] / 2, "k-.", lw=0.8)
    label(B / 2, D * 0.61, f"净宽 {a['w']:g} m    净高 {a['h']:g} m")
    label(B / 2, D * 0.4, f"轴线 {L:g} × {H:g} m")
    label(B / 2, -0.56, f"外包 {B:g} × {D:g} m")
    end(1)
    fig, ax = start()
    rect(0, -a["z"] - D, B, D)
    points = [
        ("地表", 0),
        ("顶面", a["z"]),
        ("顶轴", a["top"]),
        ("底轴", a["base"]),
        ("底面", a["z"] + D),
        ("水位", a["water"]),
    ]
    levels = sorted(points, key=lambda t: t[1])
    for j, (name, y) in enumerate(levels):
        pos = -j * (max(z for _, z in levels) / 5)
        ax.plot([-0.3, B], [-y, -y], "k--" if name == "水位" else "k:", lw=1)
        ax.plot([B, B + 2], [-y, pos], "k-", lw=0.65)
        ax.text(B + 2.2, pos, f"{name}  {y:g} m", va="center")
    ax.set_xlim(-1, B + 7)
    end(2)
    fig, ax = start()
    rect(0, 0, L, H)
    for path, o, t, n in zip(
        c["lines"],
        frame,
        [[1, 0], [0, -1], [-1, 0], [0, 1]],
        [[0, -1], [-1, 0], [0, 1], [1, 0]],
    ):
        pts = np.array(path)
        u = np.linspace(0, pts[-1, 0], 9)
        values = np.interp(u, *pts.T)
        scale = min(L, H) * 0.24 / max(1, max(abs(values)))
        tips = o + np.outer(u, t)
        feet = tips - np.outer(values, n) * scale
        for src, dst in zip(feet, tips):
            ax.annotate(
                "", xy=dst, xytext=src, arrowprops={"arrowstyle": "->", "lw": 0.85}
            )
        real = o + np.outer(pts[:, 0], t) - np.outer(pts[:, 1], n) * scale
        ax.plot(*real.T, "k-", lw=0.8)
        if n[0] == 1:
            for xy, val in zip(real, pts[:, 1]):
                label(xy[0] - 1, xy[1], f"{val:.2f}")
    label(L / 2, H / 2, "轴线线荷载 kN/m")
    label(L / 2, H * 1.32, f"顶 {c['roof']:.2f}")
    label(L / 2, -H * 0.34, "底净 %.2f → %.2f" % tuple(c["bottom"]))
    end(3)
    fig, ax = start()
    rect(0, 0, L, H)
    for name, (x, y) in zip("ABDC", frame):
        ax.text(x + (0.3 if x else -0.55), y, name, fontsize=13)
        ax.scatter(x, y, c="black", s=16)
    label(L / 2, 0.64 * H, f"L = {L:g} m    H = {H:g} m")
    label(L / 2, 0.36 * H, "四角转动 + 相对横移")
    end(4)
    for num in [5, 6]:
        fig, ax = start()
        rect(0, 0, L, H)
        data = []
        for k, row in enumerate(base["rows"]):
            arr = np.array(row["series"])
            x = arr[:, 0]
            m = arr[:, 1]
            if num == 5:
                f = row["fixed"]
                m = np.array([-f[1] + f[0] * y - integ(c["lines"][k], y)[1] for y in x])
            data.append((x, m))
        sc = 0.23 * min(L, H) / max(1, max(max(abs(m)) for x, m in data))
        for (x, m), o, t, n in zip(
            data,
            frame,
            [[1, 0], [0, -1], [-1, 0], [0, 1]],
            [[0, -1], [-1, 0], [0, 1], [1, 0]],
        ):
            axis = o + np.outer(x, t)
            xy = axis + np.outer(m, n) * sc
            ax.plot(*xy.T, "k-", lw=1)
            for j in range(0, len(m), 5):
                ax.plot(*np.array([axis[j], xy[j]]).T, "k-", lw=0.45)
            for j in [0, 50]:
                at = xy[j] + np.array(n) * (0.34 if m[j] >= 0 else -0.34)
                label(*at, f"{m[j]:+.1f}")
        end(num)
    for num, col, unit in [(7, 1, "kN·m"), (8, 2, "kN")]:
        fig, ax = start()
        grid = np.linspace(0, 1, 151)
        curves = []
        for case in C:
            if case["kind"] != "承载":
                continue
            e = case["rows"][i]
            lo = e["sections"][0][0]
            hi = e["sections"][-1][0]
            v0 = e["ends"][0][2]
            m0 = e["ends"][0][1]
            xx = lo + (hi - lo) * grid
            y = []
            for t in xx:
                q, m = integ(case["load"]["lines"][i], t)
                y.append(m0 + v0 * t - m if col == 1 else v0 - q)
            curves.append(y)
            ax.plot(xx - lo, y, lw=1.1, label=case["name"])
        arr = np.array(curves)
        for yy in [arr.min(0), arr.max(0)]:
            ax.plot(xx - lo, yy, "k--", lw=0.95)
        ax.set_xlabel("净段起点距离 / m（沿 " + ["AB", "BD", "DC", "CA"][i] + "）")
        ax.set_ylabel(MEMBERS[i] + " / " + unit)
        ax.legend(fontsize=8, loc="best")
        if len(curves) == 1:
            ax.set_title("仅一组承载工况 · 示该工况", fontsize=9)
        end(num, True)
    return base["name"]
