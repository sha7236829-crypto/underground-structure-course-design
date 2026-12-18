"""从当前版计算记录构造可编辑手抄底稿。"""

import re

from course import need
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor
from figures import NAMES, draw
from sections import roles


def order_for(p):
    opt = p.get("booklet", {})
    order = opt.get("order", list(range(1, 9)))
    need(
        sorted(order) == list(range(1, 9)) and order[0] == 1 and order[-1] == 8,
        "章节次序须保留八章及首尾",
    )
    need(opt.get("style", "hand") in ("hand", "standard"), "选择 hand 或 standard")
    return order


def unit_guard(body):
    for row in body.splitlines():
        need(
            not re.search(r"(?i)(?:mm[²2]|kN[·.⋅*]?m)\s*[/／]\s*m(?![m²³23])", row),
            "请核对板带面积或弯矩单位",
        )
        if re.search(r"kN\s*[/／]\s*m(?![²³23])", row, re.I):
            need(
                "线荷载" in row
                and not re.search(r"(?:剪力|轴力|[VN](?:_?d)?\s*=)[^，。]*kN\s*[/／]\s*m(?![²³23])", row),
                "请区别线荷载和板带内力",
            )


def formal_source(p):
    s = p.get("booklet", {}).get("basis") or p["source"]
    parts = re.split(r"[；;\n]", s)
    kept = [
        t.strip()
        for t in parts
        if t.strip() and not re.search("往届|以往课|历届|同学|学长|格式参考", t)
    ]
    need(kept, "请在 booklet.basis 单列本题依据，不含样例")
    return "；".join(kept)


def internal_tables(cases):
    # 并列同一位置。另一工况在此处没有驻点时，按该工况的分段荷载积分。
    from math import isclose
    from model import integ

    for j in range(0, len(cases), 2):
        pair = cases[j : j + 2]
        rows = []
        for k in range(4):
            members = [case["rows"][k] for case in pair]
            r = members[0]
            start, end = (v[0] for v in r["ends"])
            left, right = r["sections"][0][0], r["sections"][-1][0]
            names = [
                ["左节点", "左支座边", "跨中", "右支座边", "右节点"],
                ["墙顶节点", "顶板底面", "墙中", "底板顶面", "墙底节点"],
                ["右节点", "右支座边", "跨中", "左支座边", "左节点"],
                ["墙底节点", "底板顶面", "墙中", "顶板底面", "墙顶节点"],
            ][k]
            raw_xs = sorted(t[0] for m in members for t in m["ends"] + m["sections"])
            xs = []
            for x in raw_xs:
                if not xs or not isclose(x, xs[-1], abs_tol=1e-8):
                    xs.append(x)
            for x in xs:
                label = next(
                    (
                        n
                        for pos, n in zip(
                            [start, left, (left + right) / 2, right, end], names
                        )
                        if isclose(pos, x, abs_tol=1e-8)
                    ),
                    None,
                )
                vals = []
                for case, m in zip(pair, members):
                    points = m["ends"] + m["sections"]
                    hit = next(
                        (v for v in points if isclose(v[0], x, abs_tol=1e-8)), None
                    )
                    if hit:
                        _, moment, shear, axial = hit
                    else:
                        # 两内边之间轴力为常量或随墙自重线性变化，与 model.py 一致。
                        _, m0, v0, _ = m["ends"][0]
                        q, qm = integ(case["load"]["lines"][k], x)
                        moment, shear = m0 + v0 * x - qm, v0 - q
                        nl, nr = m["sections"][0][3], m["sections"][-1][3]
                        frac = min(1.0, max(0.0, (x - left) / (right - left)))
                        axial = nl + (nr - nl) * frac
                    if abs(shear) < 1e-6 and not label:
                        label = "剪力零点"
                    vals.extend(
                        f"{v:.2f}".replace("-0.00", "0.00")
                        for v in (moment, abs(shear), axial)
                    )
                rows.append([r["name"], label or "荷载折点", f"{x:.3f}", *vals])
        yield [c["name"] for c in pair], rows


def force_table(d,names,rows):
    t=d.add_table(rows=0,cols=3+3*len(names))
    t.alignment=WD_TABLE_ALIGNMENT.CENTER
    t.autofit=False
    widths=[14,21,14]+[19]*3*len(names)
    for col,w in zip(t.columns,widths): col.width=Mm(w)
    borders=OxmlElement("w:tblBorders")
    for edge in ("top","left","bottom","right","insideH","insideV"):
        el=OxmlElement("w:"+edge)
        for k,v in dict(val="single",sz="4",color="666666").items():el.set(qn("w:"+k),v)
        borders.append(el)
    t._tbl.tblPr.append(borders)
    headers=[["构件","截面位置","x"]+sum(([n,"",""] for n in names),[]),["","",""]+["M","|V|","N"]*len(names)]
    for i,values in enumerate(headers+rows):
        row=t.add_row()
        pr=row._tr.get_or_add_trPr()
        pr.append(OxmlElement("w:cantSplit"))
        if i<2:pr.append(OxmlElement("w:tblHeader"))
        for cell,w,v in zip(row.cells,widths,values):
            cell.width=Mm(w)
            cell.vertical_alignment=1
            para=cell.paragraphs[0]
            para.alignment=1
            para.paragraph_format.space_after=para.paragraph_format.space_before=Pt(1)
            run=para.add_run(v)
            run.font.name="Times New Roman"
            run._element.rPr.rFonts.set(qn("w:eastAsia"),"宋体")
            run.font.size=Pt(9)
            run.bold=i<2
            if i<2:
                shade=OxmlElement("w:shd")
                shade.set(qn("w:fill"),"EEEEEE")
                cell._tc.get_or_add_tcPr().append(shade)
    for i in range(len(names)):t.cell(0,3+i*3).merge(t.cell(0,5+i*3))
    for i in range(3):t.cell(0,i).merge(t.cell(1,i))
    for cell in t.rows[0].cells:
        for q in cell.paragraphs[1:]:
            if not q.text:q._p.getparent().remove(q._p)


def render(p, r, folder, path):
    a = r["geo"]
    C = r["cases"]
    D = r["design"]
    v = p["design"]
    s = v["section"]
    # 按定稿构件分面列示。
    name = draw(p, r, folder)
    base = next(z for z in C if z["name"] == name)
    q = base["load"]
    d = Document()
    page = d.sections[0]
    page.page_width = Mm(210)
    page.page_height = Mm(297)
    page.left_margin = page.right_margin = Mm(21)
    page.top_margin = Mm(21)
    page.bottom_margin = Mm(20)

    def fmt(run, size=11, bold=False, color="152B38"):
        run.font.name = "Times New Roman"
        run.font.size = Pt(size)
        run.bold = bold
        run.font.color.rgb = RGBColor.from_string("000000" if color!="FFFFFF" else "FFFFFF")
        run._element.rPr.rFonts.set(
            qn("w:eastAsia"), "宋体" if not bold else "微软雅黑"
        )

    def line(t, size=11, bold=False):
        x = d.add_paragraph()
        x.paragraph_format.space_after = Pt(6)
        x.paragraph_format.line_spacing = 1.14
        fmt(x.add_run(str(t)), size, bold)

    order = order_for(p)
    hand = p.get("booklet", {}).get("style", "hand") == "hand"
    nums = "一二三四五六七八"
    groups = {}

    def head(title):
        if title[0] in nums:
            k = nums.index(title[0]) + 1
            # 记录章节开始之前的边界，连同其分页符一起移动。
            groups.setdefault(k, len(d._element.body) - 1)
            title = nums[order.index(k)] + title[1:]
        if len(d.paragraphs):
            d.add_page_break()
        x = d.add_heading("", level=1)
        x.paragraph_format.space_before = Pt(0)
        fmt(x.add_run(title), 16, True, "125D63")

    def table(rows):
        t = d.add_table(rows=0, cols=len(rows[0]))
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        t.style="Table Grid"
        for j, row in enumerate(rows):
            cells = t.add_row().cells
            for k, c in enumerate(cells):
                cell = c._tc.get_or_add_tcPr()
                fill = OxmlElement("w:shd")
                fill.set(
                    qn("w:fill"),
                    "EEEEEE" if not j else "FFFFFF",
                )
                cell.append(fill)
                x = c.paragraphs[0]
                x.paragraph_format.space_after = Pt(3)
                x.paragraph_format.space_before = Pt(3)
                fmt(x.add_run(str(row[k])), 9.5, not j, "000000")
        line("", 5)

    def pic(n, w=145):
        x = d.add_paragraph()
        x.alignment = 1
        x.paragraph_format.keep_with_next = True
        x.paragraph_format.space_after = Pt(1)
        x.add_run().add_picture(str(folder / f"fig{n}.png"), width=Mm(w))
        x = d.add_paragraph()
        x.alignment = 1
        extra = " · " + name if n in [3, 5, 6] else ""
        fmt(x.add_run(f"图 {n}　{NAMES[n - 1]}" + extra), 10, True, "125D63")

    ft = page.footer.paragraphs[0]
    ft.alignment = 1
    f = OxmlElement("w:fldSimple")
    f.set(qn("w:instr"), "PAGE")
    ft._p.append(f)
    head("一、设计名称、内容与依据")
    line(p["title"], 14, True)
    line(
        "本计算按结构纵向 1 m 宽板带计算。内力按该 1 m 板带计，剪力 V、轴力 N 用 kN，弯矩 M 用 kN·m；钢筋面积按该 1 m 板带计，用 mm²。"
    )
    line("分组 " + p["group"] + "。选取" + p["member"] + "进行配筋复核。" + p["scope"])
    line("设计依据　" + formal_source(p))
    line("计算模型　取闭合刚架中心线，四角刚接。杆长由净尺寸与两端半厚相加。")
    for i, key in enumerate(("frame", "contact", "corners"), 1):
        line(f"（{i}）" + p["assumptions"][key], 10)
    line("几何以地表到顶板顶面计埋深。面荷载 q 用 kPa。")
    table(
        [
            ["基本数据", "数值", "单位"],
            ["净宽 × 净高", f"{a['w']:g} × {a['h']:g}", "m"],
            ["左、右墙厚", f"{a['l']:g} / {a['r']:g}", "m"],
            ["顶、底板厚", f"{a['t']:g} / {a['b']:g}", "m"],
            ["混凝土", p["concrete"]["grade"], str(p["concrete"]["gamma"]) + " kN/m³"],
            ["弹性模量", p["concrete"]["E_MPa"], "MPa"],
        ]
    )
    line("材料依据　" + p["concrete"]["source"])
    line("组合系数为完整乘数，已计入本题要求的系数，不重复乘重要性系数。")
    table(
        [["工况", "类别", "竖向永久", "水平永久", "竖向超载", "水平超载"]]
        + [
            [z[k] for k in ["name", "kind", "Gv", "Gh", "Qv", "Qh"]]
            for z in p["combinations"]
        ]
    )
    for z in p["combinations"]:
        line(z["name"] + "　" + z["source"], 10)
    for item in [] if hand else p["decisions"]:
        line(
            "变更　"
            + " / ".join(item[k] for k in ["issue", "choice", "basis", "impact"]),
            10,
        )
    head("二、设计资料与横断面尺寸")
    line(
        f"外宽 B = {a['w']} + {a['l']} + {a['r']} = {a['B']:g} m，外高 D = {a['h']} + {a['t']} + {a['b']} = {a['D']:g} m。"
    )
    line(
        f"L = 净宽 + 两墙各半厚 = {a['L']:g} m。H = 净高 + 两板各半厚 = {a['H']:g} m。"
    )
    pic(1)
    line(
        f"地表向下为正。顶、底轴深度 {a['top']:g}、{a['base']:g} m。地下水位深 {a['water']:g} m。"
    )
    pic(2)
    line(
        "墙杆上载荷取轴线深度。水位穿过杆件时分段计算。板墙角块按外包范围校核，竖向墙重仅计净高。"
    )
    head("三、荷载计算及组合")
    soil = p["soil"]
    wc = p["concrete"]["gamma"]
    line(
        f"依据　{soil['source']}。γ、γ′、γw = {soil['gamma']}、{soil['submerged']}、{soil['water_weight']} kN/m³。"
    )
    line(
        f"本班采用 Ka = tan²(45° − {soil['phi_deg']}°/2) = {a['Ka']:.6f}。K₀ = {soil['K0']} 只记录。"
    )
    line("σ′(z) = γ min(z,u) + γ′ max(0,z−u)，pw = γw max(0,z−u)，u 为水位深度。")
    line(f"地面超载 Q = {soil['surcharge']} kPa。依据　{soil['surcharge_basis']}。")
    line(
        f"顶板上覆标准压力 {q['over']:.3f} kPa。混凝土面积 BD−wh = {a['B'] * a['D'] - a['w'] * a['h']:.3f} m²，自重 {(a['B'] * a['D'] - a['w'] * a['h']) * wc:.3f} kN。"
    )
    line("顶载 = Gv(上覆 + 板自重) + Qv Q。侧压 = Gh(Ka σ′ + pw) + Qh Ka Q。")
    line(
        "平均总反力 = 竖向总力/(B × 1 m)，底板净载扣板自重。异厚墙按投影后力矩平衡调整反力斜率。"
    )
    table(
        [
            [
                "工况",
                "顶载(kPa)",
                "总竖力(kN)",
                "平均反力(kPa)",
                "净底左(kPa)",
                "净底右(kPa)",
            ]
        ]
        + [
            [z["name"]]
            + [
                f"{q0:.2f}"
                for q0 in [
                    z["load"]["roof"],
                    z["load"]["total"],
                    z["load"]["mean"],
                    *z["load"]["bottom"],
                ]
            ]
            for z in C
        ]
    )
    pic(3, 131)
    line(
        f"本图工况角域水平合力（上、下）{q['cornerH'][0]:.3f}、{q['cornerH'][1]:.3f} kN。竖向角点 A、B、D、C 向下为正："
        + "、".join(f"{x:.3f}" for x in q["cornerV"])
        + " kN。",
        10,
    )
    line(
        f"按 {name}，顶面荷载为 {q['roof']:.3f} kPa，总竖力 {q['total']:.3f} kN 除以 {a['B']:g} m 与 1 m 的乘积得 {q['mean']:.3f} kPa。两墙净高重分别为 {q['weights'][0]:.3f}、{q['weights'][1]:.3f} kN。",
        10,
    )
    head("四、结构内力计算")
    line(str(order.index(4)+1)+".1 闭合刚架模型",11,True)
    if hand:
        line("（1）坐标、自由度与杆件刚度", 11, True)
    line(
        "顺时针 A→B→D→C→A，各杆局部横向指向内部。截面内侧受拉为正，轴力受压为正。略轴向变形；以底板为横移基准，保留相对侧移。"
    )
    pic(4, 120)
    line(
        "EI = E × 1000 × t³/12（E 取 MPa，t 取 m）。等效结点荷载按各段 Hermite 形函数积分。主算 ΣTᵀkT·d = ΣTᵀf，杆端作用 e = kTd−f。"
    )
    line(
        name
        + "　未知量按四角转角和相对横移排序。下表为混合单位方程，计算使用未舍入值。",
        10,
    )
    table(
        [["A", "B", "D", "C", "横移", "右端"]]
        + [
            [f"{x:.4g}" for x in row + [v0]]
            for row, v0 in zip(base["matrix"], base["rhs"])
        ]
    )
    line(
        "解　" + "，".join(f"{x:.6g}" for x in base["solution"]) + "（rad，末项 m）", 10
    )
    line(
        ("（2）独立复算　" if hand else "")
        + "另从原题重建荷载，以四角截面弯矩为未知量，约束侧向合力平衡，令 Σ∫M²/(2EI) ds 最小。"
    )
    table(
        [["工况", "最大弯矩差(kN·m)", "节点残差"]]
        + [[z["name"], f"{z['difference']:.2e}", f"{z['residual']:.2e}"] for z in C]
    )
    head("四、杆端与截面弯矩（续）")
    line(str(order.index(4)+1)+".2 位移法求解基本组合内力",11,True)
    line(
        "局部坐标 x 自杆起点，本节 w 为杆上线荷载（kN/m），V=−e₀−∫w ds，M=e₁−e₀x−∫w(s)(x−s)ds。下图弯矩单位 kN·m，绘于受拉侧。"
    )
    line(
        "图示截面符号。固定端起点 −∫w x(1−x/l)² dx，终点 −∫w x²(1−x/l)/l dx。按实际分段积分。",
        10,
    )
    pic(5, 128)
    for case in C:
        line(case["name"]+"　角点复算 M（kN·m）　"+"，".join(f"{m:.3f}" for m in case["alternate"]),10)
    for j,(names,rows) in enumerate(internal_tables(C)):
        d.add_page_break()
        line(str(order.index(4)+1)+".3 控制截面内力"+("（续）" if j else ""),13,True)
        line("结构纵向 1 m 板带。M 用 kN·m，|V|、N 用 kN。内侧受拉为正，轴力受压为正。",10)
        line("x 自杆件起点沿轴线量取（m）。顶板 A→B，右墙 B→D，底板 D→C，左墙 C→A。",10)
        force_table(d,names,rows)
    pic(6,116)
    d.add_page_break()
    line(str(order.index(4)+1)+".4 "+p["member"]+"弯矩包络与正常使用组合",13,True)
    pic(7,140)
    line(nums[order.index(5)]+"、" + p["member"] + "配筋与受剪",15,True)
    groups[5]=len(d._element.body)-2
    line(
        "材料与假设　"
        + s["basis"]
        + "，"
        + s["model"]
        + "。钢筋 "
        + v["steel_grade"]
        + "。"
    )
    line(
        "As = πd² × 1000/(4s)。h₀ = 构件厚度 − 受拉面筋心深度。单筋受弯简化时按绝对值换算。"
    )
    line(
        f"αs = |M|×10⁶/(α₁ fc b h₀²)，ξ=1−√(1−2αs)，As,需 = α₁ fc b h₀ ξ/fy。α₁={s['alpha1']}，fc={s['fc']} MPa，fy={s['fy']} MPa，ξb={s['xi_b']}。"
    )
    for idx, face in enumerate(D["faces"], 1):
        if hand:
            line(f"（{idx}）{face['face']}受力筋", 11, True)
        line(
            f"{face['face']}　h₀={face['h0']:g} mm，实配 {face['area']:.1f}，最小 {face['minimum']:.1f}，另一方向 {face['other']:.1f} mm²。",
            10,
        )
        for t in face["checks"]:
            if "As" in t:
                line(
                    f"{t['case']}　x={t['x']:.3f} m，M={t['m']:.2f} kN·m，αs={t['alpha']:.4f}，ξ={t['xi']:.4f}，需 {t['As']:.1f} mm²。",
                    10,
                )
    for face, bar in zip(D["faces"], v["faces"]):
        dia, step = bar["along"][1:].split("@")
        line(
            f"{face['face']}实配 π×{dia}²×1000/(4×{step})={face['area']:.1f} mm²。筋心距面 {bar['along_depth_mm']} mm。",
            10,
        )
    line(
        f"教学受剪筛查：Vc={s['shear_alpha']}×{s['ft']}×h₀，Vs=fyv (A_v/s) h₀/1000（A_v/s 用 mm²/mm，fyv={s['fyv']} MPa）。限值取 Vc+Vs 和给定截面上限中小值。"
    )
    table(
        [["工况", "区段", "|V| (kN)", "Vc (kN)", "A_v/s (mm²/mm)", "限值 (kN)"]]
        + [
            [t["case"], t["zone"]]
            + [f"{t[k]:.3f}" for k in ("V", "vc", "area", "total")]
            for t in D["shear"]
        ]
    )
    line("加筋贡献仅在有效肢数及构造已确认时计入。每区取净段剪力幅值包络并核给定上限。")
    for z in v["zones"]:
        if z["spec"]:
            from hooks import hook_note

            line(z["name"] + "　" + hook_note(z), 10)
        line(
            f"{z['name']}  {z['start_mm']}～{z['end_mm']} mm，{z['spec'] or '无附加筋'}。{z['note']}，依据 {z['source']}。",
            10,
        )
    head("五、净段剪力（续）")
    pic(8, 110)
    head("六、裂缝宽度与控制工况")

    line(
        "虚线为已录入承载工况逐点上、下界。裂缝另取正常组合。受弯简化 σs=|M|×10⁶/(0.87h₀ As)，偏压采用对应外核应力。"
    )
    line(
        f"ρ=max(0.01,As/(0.5bh))，ψ=1.1−0.65 ftk/(ρσs)，限于 0.2～1.0。ftk={s['ftk']} MPa，Es={s['Es']} MPa。"
    )
    line(f"w = {s['alpha_cr']} ψσs/Es × (1.9cs+0.08d/ρ)，cs 按 20～65 mm 限定。")
    for face in D["faces"]:
        for t in face["checks"]:
            if "w" in t:
                line(
                    f"{face['face']}　{t['case']}　M={t['m']:.3f} kN·m，N={t['n']:.3f} kN，σs={t['stress']:.2f} MPa，ρ={t['rho']:.5f}，ψ={t['psi']:.4f}，cs={t['cs']:.1f} mm，w={t['w']:.3f} mm，限值 {t['limit']} mm。"
                    + t.get("source", ""),
                    10,
                )
    for face in D["faces"]:
        for t in face["checks"]:
            if "w" in t:
                line(
                    f"{face['face']}代入：w={s['alpha_cr']}×{t['psi']:.4f}×{t['stress']:.2f}/{s['Es']}×(1.9×{t['cs']:.2f}+0.08×d/{t['rho']:.5f})={t['w']:.3f} mm。",
                    10,
                )
    groups[7]=len(d._element.body)-1
    line(nums[order.index(7)]+"、其他验算与课程边界",15,True)
    line(
        f"给定水位的基底水浮力标准值 γw max(0,z+D−u) B × 1 m = {q['uplift']:.3f} kN。该值不等于完整抗浮验算。"
    )
    for z in C:
        line(
            f"{z['name']}　反力斜率 {z['load']['slope']:.4f} kPa/m，最小有效接触应力 {z['load']['contact_min']:.3f} kPa。"
        )
    for item in p.get("additional", []):
        line(item)
    line(
        "承载、沉降、防水及其他专项以任务范围和另附依据为准。接触脱开、额外作用、非本模型支承需另算。手抄前核对图表、符号及本人选择。"
    )
    groups[8] = len(d._element.body) - 1
    if not hand or order[-2] != 7:
        d.add_page_break()
    line("八、设计结论", 15, True)
    member=p["member"]
    bars="；".join(f"{f['name']}受力筋 {f['along']}，另一方向 {f['across']}" for f in v["faces"])
    cracks=[f"{f['face']}最大计算裂缝宽度 {max(q):.3f} mm" for f in D['faces'] if (q:=[t['w'] for t in f['checks'] if 'w' in t])]
    line(f"本设计按结构纵向 1 m 宽板带分析单层单跨闭合刚架，计算顶板、两侧墙和底板内力。选取{member}进行配筋复核，混凝土采用{p['concrete']['grade']}，钢筋采用{v['steel_grade']}，保护层厚度 {v['cover_mm']} mm。{bars}。"+("；".join(cracks)+"。" if cracks else "")+"本成果限课程设计使用。")

    line(
        "；".join(z["name"] + " " + (z["spec"] or "无附加筋") for z in v["zones"])
        + "。"
        + v["anchor_note"],
        10,
    )
    if not hand:
        table([["部位 / 属性", "本人取值"]] + list(roles(p).items()))
    line(
        "待处理　"
        + "；".join(
            D["failed"] + D["pending"] or ["核实适用条件、连接详图及本版预览。"]
        )
    )
    for num, extra in enumerate(p.get("appendix", []), 1):
        head("附录 " + str(num) + "　" + extra["title"])
        for para in extra["paragraphs"]:
            line(para)
    body = d._element.body
    if order != list(range(1, 9)):
        blocks = list(body)[:-1]
        for n in order:
            for el in blocks[groups[n] : groups.get(n + 1, len(blocks))]:
                body.remove(el)
                body.insert(len(body) - 1, el)
    caption = 0
    for x in d.paragraphs:
        if x.text.startswith("图 ") and x.runs:
            caption += 1
            x.runs[0].text = re.sub(r"^图 \d+", "图 " + str(caption), x.runs[0].text)
    d.save(path)
