"""本次课程的取值与交接检查。无第三方依赖。"""

import argparse
import hashlib
import json
import math
import re
import zipfile
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET


def need(test, message):
    if not test:
        raise ValueError(message)


def number(x):
    return type(x) in (int, float) and math.isfinite(x)


def known(x):
    return isinstance(x, str) and x.strip() not in (
        "",
        "未知",
        "待选",
        "待填",
        "待确认",
        "未检查",
        "null",
        "-",
        "__",
    )


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, data):
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )


def coefficient(phi, k0=None):
    need(number(phi) and 0 <= phi < 90, "请给出本人的内摩擦角（度，0≤φ<90）")
    need(k0 is None or (number(k0) and k0 >= 0), "题给 K0 仅作参考，无则留空")
    ka = math.tan(math.radians(45 - phi / 2)) ** 2
    return {
        "φ_deg": phi,
        "Ka": ka,
        "Ka_3dp": round(ka, 3),
        "K0_仅记录": k0,
        "口径": "本次课程教师答复，Ka 按内摩擦角计算。刚架线刚度比 k 另算。",
    }


def book(path):
    # 只回读，不改动源文件。检测常见错误，不替代逐页核图。
    broken = []
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("word/document.xml"))
        rel = {
            x.attrib["Id"]: x.attrib.get("Target", "")
            for x in ET.fromstring(z.read("word/_rels/document.xml.rels"))
        }
        pictures = []
        for x in root.iter():
            if x.tag.endswith("}blip"):
                key = next(
                    (v for k, v in x.attrib.items() if k.endswith("}embed")), None
                )
                name = rel.get(key, "")
                if (
                    name.startswith("media/")
                    and "word/" + name in z.namelist()
                    and z.getinfo("word/" + name).file_size > 0
                ):
                    pictures.append(
                        hashlib.sha256(z.read("word/" + name)).hexdigest()[:16]
                    )
                else:
                    broken.append(key or "外链图片")
                    pictures.append("需人工查看")
    pars = [
        "".join(t.text or "" for t in p.iter() if t.tag.endswith("}t"))
        for p in root.iter()
        if p.tag.endswith("}p")
    ]
    body = re.sub(r"\s+", "", "".join(pars)).replace("φ", "Φ").replace("＠", "@")
    selected = sorted(
        {
            x.replace("边墙", "侧墙")
            for x in re.findall(
                r"(?:选取|选定(?:构件)?|选择)(?:结构)?(顶板|底板|边墙|侧墙)(?:进行|完成|配筋)",
                body,
            )
            if x
        }
    )
    if not selected:
        selected = sorted(
            {
                x.replace("边墙", "侧墙")
                for x in re.findall(
                    r"[一二三四五六七八九十]、(顶板|底板|边墙|侧墙)配筋计算", body
                )
            }
        )
    captions = [p for p in pars if re.match(r"^图\s*\d+\s+", p)]
    warnings = []
    if len(pictures) != len(captions):
        warnings.append("独立图题数与嵌图数不同，核图内旧题与重复标号")
    if [int(re.search(r"\d+", s)[0]) for s in captions] != list(
        range(1, len(captions) + 1)
    ):
        warnings.append("独立图号不连续")
    if not pictures:
        warnings.append("未找到内嵌图，核图形对象或缺图")
    if any(
        re.search(r"[!#！＃](?:\d+\.\d+|[一二三四五六七八九十]+、)", p) for p in pars
    ):
        warnings.append("段尾疑似粘连标题，检查 ! 或 #")
    if any(c.text in ("—", "–", "-") for c in root.iter() if c.tag.endswith("}t")):
        warnings.append("表中横杠请核是否漏值，不能推定为零")
    if "中部" in body and "加强区" in body:
        warnings.append("核中段与加强区是否分别表达，不能只看结论段")
    return dict(
        外链或缺失图片=broken,
        分节数=sum(n.tag.endswith("}sectPr") for n in root.iter()),
        目录或锚点=sum(
            n.tag.endswith(("}bookmarkStart", "}hyperlink")) for n in root.iter()
        ),
        页码重启=[n.attrib for n in root.iter() if n.tag.endswith("}pgNumType")],
        文件=path.name,
        摘要=sha(path),
        识别选件=selected,
        图像顺序=pictures,
        独立图题=captions,
        表数=sum(x.tag.endswith("}tbl") for x in root.iter()),
        钢筋文字出现次数=Counter(re.findall(r"Φ\d+@\d+(?:×\d+)?", body)),
        待看原件=warnings,
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="action", required=True)
    k = sub.add_parser("ka")
    k.add_argument("phi", type=float)
    k.add_argument("--k0", type=float)
    b = sub.add_parser("books")
    b.add_argument("paths", type=Path, nargs="+")
    args = cli.parse_args()
    try:
        result = (
            coefficient(args.phi, args.k0)
            if args.action == "ka"
            else [book(p) for p in args.paths]
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except Exception as e:
        cli.error(str(e))


if __name__ == "__main__":
    main()
