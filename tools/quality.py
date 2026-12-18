"""仅供开发回归；程序输入均为临时构造的测试夹具。"""

import subprocess
import sys
from pathlib import Path


def expect_failure(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("应当拒绝异常输入")


def validate(skill):
    sys.path[:0] = [str(skill), str(skill / "scripts")]
    import booklet
    import check
    import detail
    import hooks
    import model
    import titleblock
    import views

    assert (
        0
        < titleblock.FRAME_OUTER_WIDTH
        < titleblock.FRAME_GRID_WIDTH
        < detail.STRUCT_LINE_WIDTH
        < titleblock.FRAME_INNER_WIDTH
        < views.CROSS_BAR_WIDTH
        < views.MAIN_BAR_WIDTH
    )
    assert views.distribution([0, 3, 6, 9, 12, 15], 1, "full", [])[1] == list(range(6))
    assert len(views.distribution(list(range(60)), 1, "sample", [])[1]) == 5
    assert views.distribution(list(range(55)), 1, "auto", [])[0] == "sample"
    assert (
        views.distribution(
            list(range(0, 110, 2)), 1, "auto", [dict(end_mm=44), dict(end_mm=108)]
        )[0]
        == "mixed"
    )
    assert booklet.formal_source(dict(source="测试任务；往届课设参考")) == "测试任务"
    expect_failure(booklet.formal_source, dict(source="往届课设"))
    expect_failure(
        booklet.order_for, dict(booklet=dict(order=[1, 2, 2, 3, 4, 5, 6, 8]))
    )
    for s in ["V=9 kN/m", "N=9 kN/m", "As=9 mm²/m", "M=9 kN·m/m"]:
        expect_failure(booklet.unit_guard, s)
    booklet.unit_guard(
        "V=9 kN，M=9 kN·m，As=9 mm²，重度 kN/m³，线荷载 kN/m，A_v/s 为 mm²/mm"
    )
    assert hooks.hook_angle({}) == 135
    expect_failure(hooks.hook_angle, dict(hook_deg=180))
    expect_failure(
        hooks.hook_angle,
        dict(hook_deg=180, hook_basis="演练", note="直段 52 mm", tail_mm=61),
    )
    # 不同工况剪力零点位置不同时，4.3 内力表应保留全部实际位置并按分段荷载积分补算，不写死行数。
    synth = dict(
        title="合成测试",
        source="测试",
        group="测试",
        confirmed="测试",
        scope="测试",
        member="顶板",
        wall_side="left",
        model_confirmed=True,
        decisions=[],
        assumptions=dict(frame="测试", contact="测试", corners="测试"),
        geometry=dict(
            net_w=7100,
            net_h=5350,
            top=470,
            bottom=490,
            left=440,
            right=460,
            burial=2500,
            water=3750,
        ),
        soil=dict(
            gamma=17,
            submerged=9,
            water_weight=10,
            phi_deg=27,
            K0=None,
            cohesion=0,
            surcharge=0,
            source="测试",
            surcharge_basis="测试",
        ),
        concrete=dict(grade="C30", gamma=24, E_MPa=29000, source="测试"),
        combinations=[
            dict(name="工况甲", kind="承载", Gv=1.35, Gh=1.35, Qv=0, Qh=0, source="测试"),
            dict(name="工况乙", kind="正常", Gv=1.0, Gh=0.7, Qv=0, Qh=0, source="测试"),
        ],
    )
    geo = model.inputs(synth)
    pair_cases = [model.solve(synth, geo, c) for c in synth["combinations"]]
    tables = list(booklet.internal_tables(pair_cases))
    assert len(tables) == 1 and tables[0][0] == ["工况甲", "工况乙"]
    rwall_zeros = [row for row in tables[0][1] if row[0] == "右墙" and row[1] == "剪力零点"]
    assert len(rwall_zeros) == 2 and rwall_zeros[0][2] != rwall_zeros[1][2]
    assert rwall_zeros[0][4] == "0.00" or rwall_zeros[1][4] == "0.00"
    assert rwall_zeros[0][7] == "0.00" or rwall_zeros[1][7] == "0.00"
    # 纯净解释器模拟没有 CAD 依赖，检查交接提示。
    r = subprocess.run(
        [sys.executable, "-B", "-X", "utf8", "-S", "scripts/detail.py"],
        cwd=skill,
        capture_output=True,
    )
    assert r.returncode and "run.py doctor" in r.stderr.decode("utf8")
    for angle, show_cuts, sc, ssc, plan_c, sec_c in [
        (135, False, None, 20, [[124, 179]], [[321, 170]]),
        (180, True, 25, 15, [[210, 224]], [[200, 118]]),
    ]:
        v = dict(
            member="顶板",
            layout="personal",
            sheet_mm=[420, 297],
            revision="QA",
            source="测试",
            material="TEST",
            zone_basis="合成",
            notes=["仅供软件测试"],
            span_mm=5670,
            strip_mm=940,
            section_scale=ssc,
            thickness_mm=410,
            cover_mm=26,
            views="combined",
            steel_grade="TEST",
            design_reason="同配合图",
            plan_centers=plan_c,
            section_centers=sec_c,
            profile="测试",
            anchor_note="测试",
            show_cuts=show_cuts,
            faces=[
                dict(
                    name=n,
                    source="合成",
                    along="Φ18@105",
                    across="Φ12@125",
                    along_first_mm=52,
                    across_first_mm=47,
                    along_depth_mm=50,
                    across_depth_mm=71,
                )
                for n in ("上面", "下面")
            ],
            zones=[
                dict(
                    name="试段",
                    spec="Φ8@175",
                    start_mm=0,
                    end_mm=5670,
                    note="模拟",
                    first_mm=63,
                    tail_mm=61,
                    rows=[2, -8],
                    source="测试",
                    hook_deg=angle,
                    hook_basis="仅验证图形",
                )
            ],
        )
        if sc is not None:
            v["scale"] = sc
        doc, p = detail.build(v)
        check.check(p, doc)
        # 核对图框墨线常量与横剖加粗圆环（无细线 CIRCLE 残留）
        frame_widths = {
            round(e.dxf.const_width, 4)
            for e in doc.modelspace().query('LWPOLYLINE[layer=="FRAME"]')
        }
        assert frame_widths == {
            titleblock.FRAME_OUTER_WIDTH,
            titleblock.FRAME_GRID_WIDTH,
            titleblock.FRAME_INNER_WIDTH,
        }
        assert not list(doc.modelspace().query('CIRCLE[layer=="REBAR"]'))
        struct_ents = list(doc.modelspace().query('*[layer=="STRUCT"]'))
        assert struct_ents and all(
            e.dxftype() == "LWPOLYLINE"
            and abs(e.dxf.const_width - detail.STRUCT_LINE_WIDTH) < 1e-6
            for e in struct_ents
        )
        cut = p["cuts"][0]
        if show_cuts:
            arrow = doc.entitydb[cut["arrow"]]
            start = arrow.dxf.start
            arrow.dxf.start = arrow.dxf.end + (arrow.dxf.end - start)
            expect_failure(check.check, p, doc)
            arrow.dxf.start = start
        else:
            assert cut.get("implicit") is True and "arrow" not in cut
        pt = doc.entitydb[cut["marks"][0]]
        pt.translate(0.5, 0, 0)
        expect_failure(check.check, p, doc)
        pt.translate(-0.5, 0, 0)
        hook = doc.entitydb[p["hook_handles"][0]]
        with hook.points("xyb") as pts:
            pts[0] = (pts[0][0], pts[0][1] + 0.45, 0)
        p["geometry"] = detail.geometry(doc)
        expect_failure(check.check, p, doc)
    # 侧墙与底板同样采用粗黑圆环且无细线 CIRCLE 残留
    for mem, fnames, pc, sc_pos in [
        ("底板", ("上面", "下面"), [[185, 200]], [[200, 110]]),
        ("侧墙", ("内侧", "外侧"), [[95, 168]], [[305, 170]]),
    ]:
        v_m = dict(
            member=mem,
            layout="personal",
            sheet_mm=[420, 297],
            revision="QA",
            source="测试",
            material="TEST",
            zone_basis="合成",
            notes=["仅供软件测试"],
            span_mm=5100,
            strip_mm=940,
            section_scale=20,
            thickness_mm=440,
            cover_mm=26,
            views="combined",
            steel_grade="TEST",
            design_reason="全构件圆环核验",
            plan_centers=pc,
            section_centers=sc_pos,
            profile="测试",
            anchor_note="测试",
            faces=[
                dict(
                    name=n,
                    source="合成",
                    along="Φ18@105",
                    across="Φ12@125",
                    along_first_mm=52,
                    across_first_mm=47,
                    along_depth_mm=50,
                    across_depth_mm=71,
                )
                for n in fnames
            ],
            zones=[
                dict(
                    name="全段",
                    spec="Φ8@175",
                    start_mm=0,
                    end_mm=5100,
                    note="模拟",
                    first_mm=63,
                    tail_mm=61,
                    rows=[2, -8],
                    source="测试",
                )
            ],
        )
        doc_m, p_m = detail.build(v_m)
        check.check(p_m, doc_m)
        assert not list(doc_m.modelspace().query('CIRCLE[layer=="REBAR"]'))
        struct_m = list(doc_m.modelspace().query('*[layer=="STRUCT"]'))
        assert struct_m and all(
            e.dxftype() == "LWPOLYLINE"
            and abs(e.dxf.const_width - detail.STRUCT_LINE_WIDTH) < 1e-6
            for e in struct_m
        )
    print("CAD, units, fallback and basis checks passed")


if __name__ == "__main__":
    validate(Path(sys.argv[1]).resolve())
