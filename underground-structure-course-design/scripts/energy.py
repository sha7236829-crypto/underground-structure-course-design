"""独立复算从原始条件重建作用，不读取主算刚度、等效结点力及端力。"""

import math

import numpy as np
from numpy.polynomial import Polynomial as P


def moments(p, c):
    g = p["geometry"]
    s = p["soil"]
    l, r, t, b, w, h, z, u = [
        g[k] * 0.001 for k in "left right top bottom net_w net_h burial water".split()
    ]
    B = w + l + r
    L = B - (l + r) / 2
    H = h + (t + b) / 2
    unit = p["concrete"]["gamma"] * c["Gv"]
    k = (1 - math.sin(math.radians(s["phi_deg"]))) / (
        1 + math.sin(math.radians(s["phi_deg"]))
    )

    def vertical(y):
        return s["gamma"] * min(y, u) + s["submerged"] * max(0, y - u)

    def water(y):
        return max(y - u, 0) * s["water_weight"]

    def wall(y):
        return (vertical(y) * k + water(y)) * c["Gh"] + s["surcharge"] * k * c["Qh"]

    roof = (vertical(z) + water(z)) * c["Gv"] + unit * t + s["surcharge"] * c["Qv"]
    # 以投影后的竖向力、矩直接解底板净荷载两个系数
    gx, gw = np.polynomial.legendre.leggauss(3)
    A = np.zeros((2, 2))
    for a, f in [(0, l / 2), (l / 2, B - r / 2), (B - r / 2, B)]:
        for x, m in zip(gx, gw):
            xx = a + (f - a) * (x + 1) / 2
            A += m * (f - a) / 2 * np.outer([1, min(L, max(0, xx - l / 2))], [1, xx])
    val, slope = np.linalg.solve(A, [unit * h * (l + r), unit * h * r * L])
    knots = sorted(set([0, H, min(H, max(0, u - z - t / 2))]))
    side = [(y, wall(z + t / 2 + y)) for y in knots]
    bot = lambda x: roof + val + slope * x
    paths = [
        [(0, roof), (L, roof)],
        side,
        [(0, bot(B - r / 2)), (L, bot(l / 2))],
        [(H - x, v) for x, v in reversed(side)],
    ]
    K = np.zeros((5, 5))
    R = np.zeros(5)
    for i, (points, thick) in enumerate(zip(paths, [t, r, b, l])):
        length = points[-1][0]
        u0 = P([0, 1])
        j = (i + 1) % 4
        shapes = {i: 1 - u0 / length, j: u0 / length}

        def integral(f, a, b):
            F = f.integ()
            return F(b) - F(a)

        segs = [
            (a, b, pa + (u0 - a) * ((pb - pa) / (b - a)))
            for (a, pa), (b, pb) in zip(points, points[1:])
        ]
        ra = sum(integral(q * (1 - u0 / length), a, b) for a, b, q in segs)
        M = 0
        V = ra
        for a, b, q in segs:
            shear = (-q).integ(k=V, lbnd=a)
            curve = shear.integ(k=M, lbnd=a)
            M = curve(b)
            V = shear(b)
            for m, f in shapes.items():
                R[m] -= integral(f * curve, a, b) / thick**3
                for n, hf in shapes.items():
                    K[m, n] += integral(f * hf, a, b) / thick**3
    K[4, :4] = K[:4, 4] = [1, -1, 1, -1]
    return np.linalg.solve(K, R)[:4]
