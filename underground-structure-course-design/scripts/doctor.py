import importlib
import sys

from course import need


def doctor():
    failures = []
    for name in ("numpy", "docx", "ezdxf", "matplotlib", "PIL"):
        try:
            lib = importlib.import_module(name)
            print(name, lib.__version__)
        except Exception as e:
            failures.append(f"{name}: {e}")
    if not failures:
        try:
            importlib.import_module("ezdxf.addons.drawing.matplotlib")
            from matplotlib import font_manager

            for family in ("SimSun", "SimHei"):
                try:
                    font_manager.findfont(family, fallback_to_default=False)
                except ValueError:
                    print("需本机核中文与符号字体", family)
        except Exception as e:
            failures.append(str(e))
    need(
        not failures and sys.version_info >= (3, 11),
        "缺失或不兼容："
        + str(failures)
        + "。保留示意或手绘路线，不能声称生成并复核正式 DXF。",
    )
    return "可试绘。尚未检查图纸、字形与个人数据。"
