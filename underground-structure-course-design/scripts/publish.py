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
    marks = [new.entitydb[k] for k in plan["plan_marks"]]
    for i, e in enumerate(marks):
        for other in marks[:i]:
            need(
                e.dxf.center.distance(other.dxf.center)
                > e.dxf.radius + other.dxf.radius,
                "拉筋示意圆重叠",
            )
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


def verify_book(p, r, folder):
    from docx import Document
    from figures import NAMES

    f = folder / "book.docx"
    doc = Document(f)
    body = "\n".join(q.text for q in doc.paragraphs)
    for k in "一二三四五六七八":
        need(k + "、" in body, "缺少章节 " + k)
    for term in ["h₀", "ψ", "M=", "EI", "复算", "剪力", "材料"]:
        need(term in body, "缺正文 " + term)
    captions = [q.text for q in doc.paragraphs if q.text.startswith("图 ")]
    need(len(doc.inline_shapes) == len(captions) == 8, "缺少八幅图或图题")
    images = []
    for n, (x, title) in enumerate(zip(doc.inline_shapes, NAMES), 1):
        rel = x._inline.graphic.graphicData.pic.blipFill.blip.embed
        token = hashlib.sha256(doc.part.related_parts[rel].blob).hexdigest()
        need(
            token == sha(folder / f"fig{n}.png")
            and captions[n - 1].startswith(f"图 {n}　{title}"),
            "图片或图题与本版不一致",
        )
        images.append(token)
    need(len(set(images)) == 8, "有重复插图")
    table = [[c.text for c in row.cells] for row in doc.tables[-1].rows][1:]
    need(
        table == [list(x) for x in roles(p).items()],
        "书中部位、面、材料、锚固或保护层与计算不符",
    )


def verify_dxf(p, r, folder):
    import cad
    import check
    import detail

    v = view(p, r["id"])
    doc = cad.ezdxf.readfile(folder / "drawing.dxf")
    plan = load(folder / "mapping.json")
    check.check(plan, doc)
    expected, ref = detail.build(v)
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
