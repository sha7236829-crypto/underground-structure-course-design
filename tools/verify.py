"""Check the public distribution, run synthetic tests and create a stable ZIP."""
import ast
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
NAME = "underground-structure-course-design"
SKILL = ROOT / NAME
ASSETS = {
    "project.json": "cbc86c73071ec8e25416553cf354edff1a29c9a148ab6b0e98c057d4af38141d",
    "titleblock.json": "a1dfe4d2f0c5b6bec642e0b2887ef9d3139c905a652f856108066886965cc3d8",
    "titleblock.dxf": "8b5270b8b08aaafceeed8fd85cb7bc7da67596f758c7b96e8795e5e5b56f40fa",
}
SENSITIVE = re.compile(
    r"(?i)(?:[a-z]:[\\/]users[\\/]|/home/[^/]+/|wxid_[\da-z]+|"
    r"[\w.+-]+@[\w.-]+\.[a-z]{2,}|github_pat_[a-z0-9_]{20,}|gh[pousr]_[a-z0-9]{20,}|"
    r"-----BEGIN [A-Z ]*PRIVATE KEY|(?<![\d.])1[3-9]\d{9}(?!\d)|"
    r"(?:学号|学校|制图人|审核人)\s*[：:]\s*[\u4e00-\u9fff\d]{2,})"
)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def scan():
    names = (ROOT / "package-files.txt").read_text("utf8").splitlines()
    require(names == sorted(set(names)), "Manifest order or duplicates")
    actual = sorted(
        f.relative_to(ROOT).as_posix()
        for f in SKILL.rglob("*")
        if f.is_file() and "__pycache__" not in f.parts
    )
    require(actual == names, "Skill content differs from allowlist")
    for name in names:
        f = ROOT / name
        require(f.resolve() == f.absolute() and f.is_relative_to(SKILL), "Unexpected path")
        if f.parent == SKILL / "assets":
            require(hashlib.sha256(f.read_bytes()).hexdigest() == ASSETS[f.name], "Review template " + name)
        else:
            require(f.suffix in (".py", ".md") or name == NAME + "/requirements.txt", name)
        text = f.read_text("utf8")
        require(not SENSITIVE.search(text), "Privacy review needed for " + name)
        if f.suffix == ".py":
            ast.parse(text, filename=name)
        if f.suffix == ".md":
            for link in re.findall(r"\]\(([^)]+)\)", text):
                if not link.startswith("https://"):
                    dest = (f.parent / link).resolve()
                    require(dest.is_relative_to(SKILL) and dest.is_file(), "Bad link in " + name)
    require("name: " + NAME in (SKILL / "SKILL.md").read_text("utf8"), "Skill name")
    print("Checked", len(names), "allowlisted files")
    return names


def smoke():
    sys.path.insert(0, str(SKILL))
    import run
    import model
    import ezdxf
    from doctor import doctor
    from course import load
    print(doctor())
    doc = ezdxf.readfile(SKILL / "assets/titleblock.dxf")
    audit = doc.audit()
    require(not audit.errors and not audit.fixes, "DXF audit")
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp)
        run.run("init", p, [])
        data = load(p / "_work/project.json")
        require(data == load(SKILL / "assets/project.json"), "Unexpected initialization")
        try:
            run.calculate(data)
        except ValueError:
            pass
        else:
            raise AssertionError("Missing input accepted")
    require(not model.evidence("未检查") and not model.evidence("不满意"), "Negative evidence")
    data.update(title="Synthetic test", source="Test", group="Test", confirmed="Test",
                scope="Test", model_confirmed=True, wall_side="left",
                assumptions=dict(frame="test", contact="test", corners="test"),
                concrete=dict(grade="test", gamma=24, E_MPa=29000, source="test"),
                soil=dict(gamma=17, submerged=9, water_weight=10, phi_deg=27, K0=None,
                          cohesion=0, surcharge=0, source="test", surcharge_basis="test"))
    for i, combo in enumerate(data["combinations"]):
        combo.update(name="synthetic-" + str(i), source="test", Gv=1.2-i*.2, Gh=1.2-i*.2, Qv=0, Qh=0)
    for member, water in zip(("顶板", "底板", "侧墙"), (1350, 12400, 3750)):
        data.update(member=member, geometry=dict(net_w=7100, net_h=5350,
            top=470, bottom=490, left=440, right=460, burial=2500, water=water))
        result = run.calculate(data)
        require(len(result["cases"]) == 2 and all(
            len(case["rows"]) == 4 and case["residual"] < 1e-6
            and case["difference"] < 1e-5 for case in result["cases"]), "Solver regression")
    for module in ("booklet", "figures", "views"):
        code = (SKILL / "scripts" / (module + ".py")).read_text("utf8")
        require(not re.search(r"kN·m/m|mm²/m(?!m)", code), "Strip unit regression")
        for line in code.splitlines():
            if re.search(r"kN/m(?![²³])", line):
                require("线荷载" in line, "Check linear load versus force")
    from quality import validate
    validate(SKILL)
    print("Synthetic checks passed")


def pack(names):
    target = ROOT / "dist"
    target.mkdir(exist_ok=True)
    path = target / (NAME + ".zip")
    with zipfile.ZipFile(path, "w") as archive:
        for n in names:
            info = zipfile.ZipInfo(n)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, (ROOT / n).read_bytes(), zipfile.ZIP_DEFLATED, compresslevel=9)
    with zipfile.ZipFile(path) as archive:
        require(not archive.testzip() and archive.namelist() == names, "Bad archive")
        require(all(archive.read(n) == (ROOT / n).read_bytes() for n in names), "Content mismatch")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    (target / (path.name + ".sha256")).write_bytes((digest + "  " + path.name + "\n").encode())
    print("Archive SHA256", digest)


if __name__ == "__main__":
    files = scan()
    if sys.argv[1:] != ["--pack-only"]:
        smoke()
    pack(files)
