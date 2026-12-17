"""python run.py 动作 项目目录 [参数]"""

import datetime
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "scripts"))
import model
import sections
from course import load, need, save, sha

NAMES = {
    "parameters.md": "02_设计参数表.md",
    "book.docx": "03_计算书.docx",
    "drawing.dxf": "04_施工图.dxf",
    "preview.png": "05_施工图预览.png",
    "report.md": "06_验收报告.md",
}
MANUAL = {
    "basis": "个人题设与模型",
    "pages": "八图及逐页公式",
    "layout": "图纸表达与连接",
    "preview": "本人确认本版预览",
}


def token(x):
    return hashlib.sha256(
        json.dumps(x, ensure_ascii=False, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()


def calculate(p):
    geo = model.inputs(p)
    cs = [model.solve(p, geo, v) for v in p["combinations"]]
    return dict(id=token(p)[:12], geo=geo, cases=cs)


def summary(p, r):
    a = r["geo"]
    rows = [
        "# " + p["title"] + " · " + r["id"],
        p["source"],
        "净尺寸、外包、中心线分别为（m）",
    ]
    rows += [" × ".join(f"{a[k]:g}" for k in keys) for keys in ["wh", "BD", "LH"]]
    rows += ["Ka = " + str(a["Ka"]), p["member"] + " · " + p["scope"]]
    for case in r["cases"]:
        rows += [
            case["name"]
            + "　最大角点弯矩差 %.3g，平衡残差 %.3g"
            % (case["difference"], case["residual"])
        ]
    if "design" in r:
        rows += [k + "　" + v for k, v in sections.roles(p).items()]
        rows += r["design"]["failed"] + r["design"]["pending"]
    rows += [
        "## 输入快照",
        "~~~json",
        json.dumps(p, ensure_ascii=False, indent=2),
        "~~~",
    ]
    return "\n\n".join(rows)


def results(p, r):
    r["design"] = sections.evaluate(p, r["cases"])
    return r


def gate(p, r, folder, state):
    tests = []

    def row(name, status, reason):
        tests.append([name, status, str(reason)])

    def automatic(key, fn):
        try:
            note = fn()
            row(key, "PASS", note or "当前版核对完成")
        except Exception as e:
            row(key, "FAIL", str(e))

    import publish

    meta = load(folder / "manifest.json")
    current = meta["key"] == token(p)

    def integrity():
        need(current, "项目数据改变")
        need(
            set(meta["artifacts"])
            == {
                "project.json",
                "mapping.json",
                "results.json",
                "preview.png",
                "title.png",
                "section.png",
                "review.png",
                "book.docx",
                "parameters.md",
                "drawing.dxf",
                *[f"fig{i}.png" for i in range(1, 9)],
            },
            "交付依赖不完整",
        )
        for f, sig in meta["artifacts"].items():
            need(sha(folder / f) == sig, "定稿变更 " + f)
        need(token(load(folder / "results.json")) == token(r), "计算记录与复算不一致")

    automatic("输入版本与计算快照", integrity)
    row(
        "荷载、节点平衡与余能复算",
        "PASS",
        "最大差 %.3g" % max(z["difference"] for z in r["cases"]),
    )
    for k, tag in [("failed", "FAIL"), ("pending", "PENDING")]:
        issues = r["design"][k]
        row(
            "配筋与裂缝筛查" if k == "failed" else "模型范围",
            "PASS" if not issues else tag,
            "；".join(issues) or "限定范围内无拦截项",
        )
    automatic("计算书与八幅插图", lambda: publish.verify_book(p, r, folder))
    automatic("CAD 与部位数据", lambda: publish.verify_dxf(p, r, folder))
    for k, label in MANUAL.items():
        item = state.get("records", {}).get(k, {})
        status = item.get("status", "NOT_CHECKED")
        why = item.get("evidence", "未检查")
        if status == "PASS" and (
            not model.evidence(why)
            or len(why) < 5
            or item.get("version") != meta["key"]
            or item.get("binding") != token(meta)
        ):
            status = "PENDING"
        if status == "PASS" and k == "preview" and not why.startswith("本人确认："):
            status = "PENDING"
        row(label, status, why)
    status = (
        "FAIL"
        if any(t[1] == "FAIL" for t in tests)
        else "PENDING"
        if any(t[1] != "PASS" for t in tests)
        else "PASS"
    )
    content = [
        "# 交付核查 · " + r["id"],
        "**"
        + status
        + "**　仅限可手抄电子底稿和图纸。手写实物另核，未进行正式工程审批。",
        "项目 | 状态 | 依据",
        "---|---|---",
    ]
    content += [" | ".join(t) for t in tests]
    (folder / "report.md").write_text("\n".join(content), encoding="utf8")
    print("\n".join(" ".join(t) for t in tests))
    return status


def run(action, path, args):
    home = path.resolve()
    work = home / "_work"
    file = work / "project.json"
    settings = work / "settings.json"
    need(
        not work.is_symlink() and work.resolve().parent == home, "工作目录必须在项目内"
    )
    if action == "init":
        work.mkdir(parents=True, exist_ok=True)
        (home / "01_原始资料").mkdir(exist_ok=True)
        if not file.exists():
            shutil.copyfile(ROOT / "assets/project.json", file)
        if not settings.exists():
            save(settings, {"mode": "auto"})
        print("当前模式", load(settings)["mode"], file)
        print(
            "首次集中核对：分组与几何 / 侧压与超载 / 选件、材料和组合 / 交付范围。本项目仅编辑 project.json。"
        )
        return
    if action == "doctor":
        from doctor import doctor

        print(doctor())
        return
    opt = load(settings)
    if action == "mode":
        need(args and args[0] in ("auto", "guided"), "auto 或 guided")
        opt["mode"] = args[0]
        save(settings, opt)
        print("当前模式", opt["mode"])
        return
    p = load(file)
    key = token(p)
    ver = key[:12]
    folder = work / ver
    statefile = folder / "state.json"
    state = load(statefile) if statefile.exists() else {}

    def log(event):
        with (work / "history.jsonl").open("a", encoding="utf8") as f:
            f.write(
                json.dumps(
                    [datetime.datetime.now().isoformat(), ver, event],
                    ensure_ascii=False,
                )
                + "\n"
            )

    changed = [
        n
        for n, h in opt.get("published_hash", {}).items()
        if n in NAMES.values() and (not (home / n).is_file() or sha(home / n) != h)
    ]
    if action == "status":
        if changed:
            print("已交付副本发生变更，旧确认失效", changed)
        print(
            opt["mode"],
            ver,
            "历史输出已失效" if opt.get("active") != key else "活动版本",
            state,
        )
        return
    if changed and opt.get("active") == key:
        state["records"] = {}
        save(statefile, state)
        log(["已导出副本改变", changed])
        if action not in ("record", "rebuild"):
            raise ValueError("交付副本变更，请核实后重建 " + str(changed))
    if action == "record":
        need(
            len(args) >= 3
            and args[0] in (*MANUAL, "choice", "scheme")
            and args[1] in ("PASS", "FAIL", "PENDING", "NOT_CHECKED"),
            "核实记录内容与状态",
        )
    if opt.get("active") != key or action == "rebuild" or action == "record":
        # 用户已有文件即使与旧版同名也不覆盖。旧交付稿单独归档。
        if "published" in opt:
            need(set(opt["published"]) == set(NAMES.values()), "不识别的旧交付记录")
            need((work / "archive").resolve().parent == work, "归档路径越界")
            archive = (
                work / "archive" / datetime.datetime.now().strftime("%Y%m%d%H%M%S%f")
            )
            archive.mkdir(parents=True)
            for n in opt["published"]:
                f = home / n
                if f.is_file():
                    need(
                        f.resolve().parent == home and not f.is_symlink(),
                        "归档目标不是本项目文件",
                    )
                    f.rename(archive / n)
            opt.pop("published")
            opt.pop("published_hash", None)
        oldkey = opt.get("active")
        opt["active"] = key
        save(settings, opt)
        if oldkey != key:
            state = {}
            if statefile.exists():
                save(statefile, state)
        if oldkey != key:
            log("切换数据，旧版确认失效")
    folder.mkdir(exist_ok=True)
    need(folder.resolve().parent == work, "版本路径越界")
    if action == "record":
        k, flag = args[:2]
        why = " ".join(args[2:]).strip()
        if k in ("choice", "scheme") and flag != "PASS":
            state["records"] = {}
        if k == "preview" and flag == "PASS":
            need(
                why.startswith("本人确认：") and len(why) > 9,
                "请记录真实用户原话，以本人确认：开头",
            )
        if flag == "PASS":
            need(model.evidence(why) and len(why) >= 5, "肯定证据缺失或含否定意见")
            if k == "preview":
                need(
                    all(
                        state.get("records", {}).get(x, {}).get("status") == "PASS"
                        for x in ("basis", "pages", "layout")
                    ),
                    "先核其余三项",
                )
            if k in MANUAL:
                m = load(folder / "manifest.json")
                need(
                    all(sha(folder / n) == h for n, h in m["artifacts"].items()),
                    "输出已变更",
                )
                need(
                    not any(
                        line.get("evidence") == why
                        for line in state.get("records", {}).values()
                    ),
                    "证据重复",
                )
        if k != "preview" and flag != "PASS":
            state.get("records", {}).pop("preview", None)
        state.setdefault("records", {})[k] = dict(
            status=flag,
            evidence=why,
            version=key,
            binding=token(load(folder / "manifest.json"))
            if (folder / "manifest.json").exists()
            else None,
        )
        save(statefile, state)
        log([k, flag, why])
        return
    for name in ("choice", "scheme"):
        if name == "scheme" and action in ("calculate", "book"):
            continue
        item = state.get("records", {}).get(name)
        need(
            not item or item.get("status") == "PASS",
            "先处理已明确反对或待定的决定 " + name,
        )
    if opt["mode"] == "guided":
        for k in (
            ["choice"] if action in ("calculate", "book") else ["choice", "scheme"]
        ):
            need(
                state.get("records", {}).get(k, {}).get("status") == "PASS",
                "引导模式等待本人确认 " + k,
            )
    r = calculate(p)
    if action == "calculate":
        save(folder / "analysis.json", r)
        for case in r["cases"]:
            for row in case["rows"]:
                print(
                    case["name"],
                    row["name"],
                    "净段 Mmin/Mmax/|V|max",
                    min(x[1] for x in row["sections"]),
                    max(x[1] for x in row["sections"]),
                    max(abs(x[2]) for x in row["sections"]),
                )
        print(summary(p, r).split("##")[0])
        try:
            results(p, r)
        except Exception as e:
            raise ValueError("已完成框架，截面仍缺数据 " + str(e)) from e
        print(r["design"])
        return
    results(p, r)
    if action == "book":
        import booklet
        import publish

        draft = folder / "word_only"
        need(not draft.exists(), "独立底稿已存在，保留旧稿")
        need(not r["design"]["failed"], "有未解决的配筋或裂缝超限")
        with tempfile.TemporaryDirectory(dir=work) as temp:
            temp = Path(temp)
            booklet.render(p, r, temp, temp / "book.docx")
            publish.verify_book(p, r, temp)
            shutil.copytree(temp, draft)
        print("独立手抄底稿，非最终交付", draft)
        return
    if action == "build":
        import booklet
        import publish

        if (folder / "manifest.json").exists():
            print("本版已有底稿。复核用 check，重建请用 rebuild。")
            return
        build(folder, work, p, r)
        log("生成待核底稿")
        print(folder)
        return
    if action == "rebuild":
        need((folder / "manifest.json").exists(), "无旧版，使用 build")
        build(folder, work, p, r)
        log("重建，旧确认作废")
        return
    if action == "private":
        need(
            len(args) == 2 and args[1] == "--authorized",
            "仅本人主动要求时可创建实名副本",
        )
        from personal import make

        print(make(folder, load(args[0]), True))
        return
    need(
        action in ("check", "export"),
        "可用 init doctor mode calculate build rebuild record check export status",
    )
    status = gate(p, r, folder, state)
    need(status == "PASS", "未通过，查看 " + str(folder / "report.md"))
    if action == "export":
        need(
            not any((home / n).exists() for n in NAMES.values()),
            "同名成果已存在，保留原件",
        )
        need(token(load(file)) == key, "导出时输入改变")
        for k, n in NAMES.items():
            with (home / n).open("xb") as target:
                target.write((folder / k).read_bytes())
        opt["published"] = list(NAMES.values())
        opt["published_hash"] = {n: sha(home / n) for n in NAMES.values()}
        save(settings, opt)
        log("交付")
        print(home)


def build(folder, work, p, r):
    import booklet
    import publish

    need(
        not r["design"]["failed"],
        "数值筛查未通过，请先计算并修订 " + str(r["design"]["failed"]),
    )
    need(all(z["load"]["contact_min"] >= 0 for z in r["cases"]), "接触区假设失效")
    with tempfile.TemporaryDirectory(dir=work) as tmp:
        tmp = Path(tmp)
        save(tmp / "project.json", p)
        save(tmp / "results.json", r)
        (tmp / "parameters.md").write_text(summary(p, r), encoding="utf8")
        publish.draw(p, r, tmp)
        booklet.render(p, r, tmp, tmp / "book.docx")
        publish.verify_book(p, r, tmp)
        publish.verify_dxf(p, r, tmp)
        need(token(load(work / "project.json")) == token(p), "生成时输入变化")
        save(
            tmp / "manifest.json",
            dict(
                key=token(p),
                artifacts={f.name: sha(f) for f in tmp.iterdir() if f.is_file()},
            ),
        )
        if (folder / "manifest.json").exists():
            shutil.copytree(
                folder,
                work / "archive" / datetime.datetime.now().strftime("%Y%m%d%H%M%S%f"),
            )
        prior = load(folder / "state.json") if (folder / "state.json").exists() else {}
        save(
            folder / "state.json",
            {
                "records": {
                    k: v
                    for k, v in prior.get("records", {}).items()
                    if k in ("choice", "scheme")
                }
            },
        )
        for f in tmp.iterdir():
            shutil.copyfile(f, folder / f.name)
        gate(p, r, folder, {})


if __name__ == "__main__":
    try:
        need(len(sys.argv) >= 3, 'python run.py init "我的课设"')
        run(sys.argv[1], Path(sys.argv[2]), sys.argv[3:])
    except Exception as e:
        print("停止：", type(e).__name__, str(e))
        sys.exit(1)
