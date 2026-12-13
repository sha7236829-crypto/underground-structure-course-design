"""毫米纸面坐标的绘图积木。由调用者设计视图，不载入示例图。"""

import ezdxf
from ezdxf.enums import TextEntityAlignment


def new(font="simhei.ttf"):
    d = ezdxf.new("R2013", units=4, setup=True)
    for layer in "FRAME STRUCT DIM REBAR TEXT LOAD TITLE".split():
        d.layers.add(
            layer, color=7, lineweight=35 if layer in ("STRUCT", "REBAR") else 18
        )
    d.styles.add("CN", font=font)
    return d


def label(m, xy, value, height=3, layer="TEXT"):
    return m.add_text(
        str(value), height=height, dxfattribs=dict(layer=layer, style="CN")
    ).set_placement(xy, align=TextEntityAlignment.MIDDLE_CENTER)


def frame(m, w, h, title, views):
    from titleblock import stamp

    stamp(m, w, h, title, views)


def bar(m, points):
    # 折线轴线，弯钩端点、弯曲半径与锚固须按个人设计另核
    return m.add_lwpolyline(points, dxfattribs={"layer": "REBAR"})


def hook(*args, **kwargs):
    from views import draw_hook

    return draw_hook(*args, **kwargs)


def measure(m, a, b, base, scale, vertical=False):
    dim = m.add_linear_dim(
        base=base,
        p1=a,
        p2=b,
        angle=90 if vertical else 0,
        dxfattribs={"layer": "DIM"},
        override={
            "dimlfac": scale,
            "dimtxt": 2.5,
            "dimdec": 2,
            "dimscale": 1,
            "dimasz": 1.65,
            "dimexe": 1.5,
            "dimexo": 0.7,
            "dimgap": 0.55,
        },
    )
    dim.render()
    return dim.dimension.dxf.handle


def fits(rect, others, sheet, gap=3):
    x, y, r, t = rect
    return (
        0 <= x < r <= sheet[0]
        and 0 <= y < t <= sheet[1]
        and all(
            r + gap <= a or t + gap <= b or c + gap <= x or d + gap <= y
            for a, b, c, d in others
        )
    )


def render(doc, sheet, out, dpi=240):
    import matplotlib

    matplotlib.use("Agg")
    from ezdxf.addons.drawing import Frontend, RenderContext
    from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
    from ezdxf.addons.drawing.properties import LayoutProperties
    from matplotlib import pyplot as plt

    # 宋体轮廓路径经部分矢量后端会错误填充字腔。保留 DXF 原字体，按原坐标直接绘制该层字形。
    from PIL import Image, ImageDraw, ImageFont

    title = [
        e
        for e in doc.modelspace().query('TEXT[layer=="TITLE"]')
        if e.dxf.style == "SONG"
    ]
    if title:
        try:
            ImageFont.truetype("simsun.ttc", 20)
        except OSError:
            title = []
    w, h = sheet
    size = tuple(round(a * dpi / 25.4) for a in sheet)
    if min(size) < 100 or max(size) > 14000:
        raise ValueError("图幅超出预览范围")
    fig = plt.figure(
        figsize=tuple((i + 0.01) / dpi for i in size), dpi=dpi, facecolor="white"
    )
    try:
        ax = fig.add_axes([0, 0, 1, 1])
        model = doc.modelspace()
        style = LayoutProperties.from_layout(model)
        style.set_colors("#ffffff", "#000000")
        Frontend(RenderContext(doc), MatplotlibBackend(ax)).draw_layout(
            model,
            layout_properties=style,
            finalize=False,
            filter_func=lambda e: e not in title,
        )
        ax.set(xlim=(0, w), ylim=(0, h), aspect="equal")
        ax.set_axis_off()
        fig.savefig(out, dpi=dpi, facecolor="white")
    finally:
        plt.close(fig)
    if title:
        with Image.open(out) as image:
            full = image.convert("RGB")
        for e in title:
            a = e.dxf
            font = ImageFont.truetype("simsun.ttc", round(a.height * dpi / 25.4 * 2.2))
            left, top, right, bottom = font.getbbox(a.text)
            ink = Image.new("L", (right - left + 4, bottom - top + 4))
            ImageDraw.Draw(ink).text((2 - left, 2 - top), a.text, fill=255, font=font)
            ink = ink.resize(
                (round(ink.width * a.width / 2), round(ink.height / 2)),
                Image.Resampling.LANCZOS,
            )
            at = (
                round(a.insert.x * dpi / 25.4 - ink.width / 2),
                round((h - a.insert.y) * dpi / 25.4 - ink.height / 2),
            )
            full.paste("black", (*at, at[0] + ink.width, at[1] + ink.height), ink)
        full.save(out, dpi=(dpi, dpi))
    with Image.open(out) as im:
        if im.size != size or im.convert("L").getextrema()[0] > 240:
            raise ValueError("图片为空或图幅不符")
