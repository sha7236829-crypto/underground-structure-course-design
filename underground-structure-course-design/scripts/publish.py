"""结构化数据、八幅嵌图、图签及有方向的钢筋角色核对。"""

import hashlib
import math

from course import load, need, save, sha
from profiles import view
from sections import roles


def draw(p, r, folder):
    import cad
    import check
    import detail
    from ezdxf import bbox
    from PIL import Image

    v = view(p, r["id"])
    doc, plan = detail.build(v)
    f = folder / "drawing.dxf"
    doc.saveas(f)
    new = cad.ezdxf.readfile(f)
    check.check(plan, new)
    box = bbox.extents(new.modelspace())
    need(
        box.extmin.x >= -0.01
        and box.extmax.x <= 420.01
        and box.extmin.y >= -0.01
        and box.extmax.y <= 297.01,
        "存在纸面外实体",
    )
    circles=[]
    for key in plan["plan_marks"]:
        e=new.entitydb[key]
        cx,cy=[(e[0][i]+e[1][i])/2 for i in (0,1)]
        radius=abs(e[1][0]-e[0][0])/2+e.dxf.const_width/2
        need(all(math.hypot(cx-x,cy-y)>r+radius for x,y,r in circles),"位置圈过密，放大视图")
        circles.append((cx,cy,radius))
    save(folder / "mapping.json", plan)
    cad.render(new, v["sheet_mm"], folder / "preview.png")
    with Image.open(folder / "preview.png") as im:
        for name, rect in [
            ("section", plan["section_bounds"]),
            ("title", (237, 239, 413, 290)),
        ]:
            im.crop(tuple(round(i * im.width / 420) for i in rect)).save(
                folder / (name + ".png")
            )

        # 只裁本版预览，避免继承旧图。按实际数量组合分区。
        boxes = list(plan["review_boxes"].items())
        sheet = Image.new("RGB", (1800, 480 * ((len(boxes) + 1) // 2)), "white")
        for idx, (label, rect) in enumerate(boxes):
            tile = im.crop(tuple(round(i * im.width / 420) for i in rect)).convert(
                "RGB"
            )
            tile.thumbnail((884, 460))
            sheet.paste(tile, (idx % 2 * 900 + 8, idx // 2 * 480 + 8))
        sheet.save(folder / "review.png")


def verify_book(p, r, folder):
    from booklet import order_for, unit_guard, internal_tables
    from docx import Document
    from figures import NAMES

    f = folder / "book.docx"
    doc = Document(f)
    body = "\n".join(q.text for q in doc.paragraphs)
    unit_guard(
        body
        + "\n"
        + "\n".join(c.text for t in doc.tables for row in t.rows for c in row.cells)
    )
    for k in "一二三四五六七八":
        need(k + "、" in body, "缺少章节 " + k)
    for term in ["h₀", "ψ", "M=", "EI", "复算", "剪力", "材料"]:
        need(term in body, "缺正文 " + term)
    captions = [q.text for q in doc.paragraphs if q.text.startswith("图 ")]
    need(len(doc.inline_shapes) == len(captions) == 8, "缺少八幅图或图题")
    images = []
    order = order_for(p)
    picture_ids = [
        i
        for ch in order
        for i in {2: [1, 2], 3: [3], 4: [4, 5, 6, 7], 5: [8]}.get(ch, [])
    ]
    for n, (x, i) in enumerate(zip(doc.inline_shapes, picture_ids), 1):
        title = NAMES[i - 1]
        rel = x._inline.graphic.graphicData.pic.blipFill.blip.embed
        token = hashlib.sha256(doc.part.related_parts[rel].blob).hexdigest()
        need(
            token == sha(folder / f"fig{i}.png")
            and captions[n - 1].startswith(f"图 {n}　{title}"),
            "图片或图题与本版不一致",
        )
        images.append(token)
    from hooks import hook_note

    for z in p["design"]["zones"]:
        if z["spec"]:
            need(z["name"] + "　" + hook_note(z) in body, "计算书弯钩说明不符")
    need(len(set(images)) == 8, "有重复插图")
    tables=[t for t in doc.tables if t.cell(0,0).text=="构件" and t.cell(0,1).text=="截面位置"]
    expected=list(internal_tables(r["cases"]))
    need(len(tables)==len(expected),"控制截面表缺失")
    for t,(names,rows) in zip(tables,expected):
        need([t.cell(0,3+i*3).text for i in range(len(names))]==names and [[c.text for c in row.cells] for row in t.rows[2:]]==rows,"内力表与计算记录不符")
    if p.get("booklet",{}).get("style","hand")=="standard":
        need([[c.text for c in row.cells] for row in doc.tables[-1].rows][1:]==[list(x) for x in roles(p).items()],"部位表不符")
    for f in p["design"]["faces"]:
        need(f["name"]+"受力筋 "+f["along"]+"，另一方向 "+f["across"] in body,"书中配筋部位不符")
    need(p["design"]["anchor_note"] in body and p["concrete"]["grade"] in body and p["design"]["steel_grade"] in body and f"保护层厚度 {p['design']['cover_mm']} mm" in body,"定稿材料或保护层不符")


def verify_dxf(p, r, folder):
    import cad
    import check
    import detail

    v = view(p, r["id"])
    doc = cad.ezdxf.readfile(folder / "drawing.dxf")
    plan = load(folder / "mapping.json")
    check.check(plan, doc)
    expected, ref = detail.build(v)
    for key in ("hook_rules", "cuts", "representation"):
        need(ref[key] == plan[key], "本版剖切、钩形或画法记录改变")
    need(ref["geometry"] == plan["geometry"], "钢筋位置与本版不一致")

    def labels(doc):
        return sorted(
            (e.dxf.text, round(e.dxf.insert.x, 4), round(e.dxf.insert.y, 4))
            for e in doc.modelspace().query("TEXT")
        )

    need(labels(doc) == labels(expected), "图面文字或钢筋所在位置变化")
    need(plan["bars"] == ref["bars"], "图纸角色映射漂移")
    # 面别不靠查找整份文件的规格集合。逐面复核对应剖面引注和面积。
    for idx, f in enumerate(v["faces"]):
        tag = f["name"] + ("竖向" if v["member"] == "侧墙" else "跨向")
        need(
            any(tag in s and f["along"] in s for s, _, _ in labels(doc)),
            tag + " 受力筋标注不符",
        )
        need(
            math.isclose(
                plan["steel_area_mm2_per_m"][
                    tag.replace("跨向", "along").replace("竖向", "along")
                ],
                r["design"]["faces"][idx]["area"],
                abs_tol=0.001,
            ),
            "钢筋面积冲突",
        )
    need(v["material"] in [s for s, _, _ in labels(doc)], "材料不一致")
    need(
        any(
            t == v["anchor_note"] or t == ("1.  " + v["anchor_note"])
            for t, _, _ in labels(doc)
        ),
        "图面缺本人锚固说明",
    )
    return "图签、尺寸、坐标及部位已比对；需核节点和实际标注可读性"
