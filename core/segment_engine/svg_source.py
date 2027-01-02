"""Local SVG intake. Keep vector geometry and paint order alongside a normal RGBA reference.

Only static paths are allowed. Do not hand an untrusted file path to a renderer.
This module also runs as a small standalone preview helper for the native editor.
"""
from __future__ import annotations

import io
import math
import re
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

from PIL import Image

MAX_BYTES = 4 * 1024 * 1024
MAX_SHAPES = 12000
SVG = "http://www.w3.org/2000/svg"
XLINK = "http://www.w3.org/1999/xlink"
INK = "http://www.inkscape.org/namespaces/inkscape"
ET.register_namespace("", SVG)
ET.register_namespace("xlink", XLINK)
ET.register_namespace("inkscape", INK)
SHAPES = {"circle", "ellipse", "path", "rect", "polygon", "polyline", "line", "use"}
RESOURCES = {"defs", "clipPath", "mask", "linearGradient", "radialGradient", "stop", "style"}
PAINT = {"g", "svg"} | SHAPES
LINK = re.compile(r"#[\w.-]+\Z")
INTERNAL = re.compile(r"""url\(\s*(['"]?)#[\w.-]+\1\s*\)""", re.I)
NUM = re.compile(r"([0-9]+(?:\.[0-9]*)?|\.[0-9]+)(px|mm|cm|pt|in|pc)?\Z", re.I)


# Names are data, never part of a filename. Map only to existing rig slots.
_ALIASES = {
    "face": "face 脸 脸部 脸底 脸型 面部 脸皮 facebase faceskin skinface",
    "neck": "neck 颈部 脖子 颈", "hair_back": "hairback backhair rearhair 后发 后头发 背发",
    "hair_front": "hairfront fronthair hairbangs bangs fringe 前发 刘海",
    "hair": "hair 头发 发丝", "hair_side": "hairside sidehair 侧发 鬓发",
    "eyes": "eyes eye 眼睛 眼", "eye_white": "eyewhite sclera 眼白",
    "eye_iris": "iris irides eyeiris 虹膜 眼珠", "eye_pupil": "pupil eyepupil 瞳孔",
    "eye_highlight": "eyehighlight eyehighlightlight 眼高光 眼睛高光",
    "eyebrow": "eyebrow eyebrows brow 眉毛 眉", "eyelash": "eyelash lashes 睫毛",
    "ear": "ear ears 耳 耳朵", "eyewear": "glasses eyewear 眼镜",
    "nose": "nose 鼻子 鼻", "mouth": "mouth lips 嘴 嘴巴 口 嘴部",
    "clothes_top": "clothestop top torso shirt jacket body 身体 上衣 外套 躯干",
    "clothes_inner": "clothesinner undershirt 内搭 内衬",
    "clothes_bottom": "clothesbottom skirt pants trousers 裙子 裙摆 下装 裤子",
    "arm": "arm arms 胳膊 手臂", "arm_upper": "upperarm armupper 上臂 大臂",
    "arm_lower": "lowerarm armlower forearm 前臂 小臂",
    "sleeve": "sleeve sleeves 袖子 衣袖", "cuff": "cuff 袖口",
    "hand": "hand hands palm 手掌 手", "leg": "leg legs 腿 腿部",
    "boot": "boots boot shoe shoes footwear 靴子 鞋 鞋子",
    "sock": "legwear socks sock 袜子", "tail": "tail 尾 尾巴",
    "neckwear": "neckwear ribbon tie 领带 领结 蝴蝶结",
    "collar": "collar 领口 衣领", "accessories": "accessory accessories 饰品 配饰",
    "held_item": "helditem prop 手持物 道具", "wings": "wing wings 翅膀",
}
SLOTS = {word: key for key, labels in _ALIASES.items() for word in labels.split()}
BOTH = {"arm": "arms", "leg": "legs", "ear": "ears", "sleeve": "sleeves", "hand": "hands",
        "boot": "footwear", "sock": "legwear", "eyebrow": "eyebrows", "eye_white": "eyewhite",
        "eye_iris": "irides", "eyelash": "eyelash", "eyes": "eyes"}
SIDES = set(BOTH) | {"arm_upper", "arm_lower", "cuff", "hair_side", "held_item",
                     "eye_pupil", "eye_highlight"}
BACKGROUND = {"background", "backdrop", "背景", "底色", "bg", "画布背景"}


def semantic(names):
    """Find the nearest recognized semantic label, using the character's L/R."""
    for label in names:
        s = re.sub(r"[\s._:\-#()（）\d]+", "", label.casefold())
        if s in BACKGROUND:
            return "@background"
        key, side = SLOTS.get(s), ""
        if not key:
            for mark, value in (("left", "L"), ("right", "R"), ("左", "L"), ("右", "R"),
                                ("l", "L"), ("r", "R")):
                if s.startswith(mark):
                    key = SLOTS.get(s[len(mark):])
                if not key and s.endswith(mark):
                    key = SLOTS.get(s[:-len(mark)])
                if key:
                    side = value
                    break
        if not key:
            continue
        if key in SIDES and side:
            return ("eye_white" if key == "eyes" else key)+"_"+side
        if key in SIDES and key not in BOTH:
            continue
        return BOTH.get(key, key)
    return None


def visible_artwork(art):
    """Exclude a named backdrop in the renderer, retaining real translucent edges."""
    selected = {i for i, (_, names) in enumerate(art.shapes) if semantic(names) != "@background"}
    if not selected:
        raise ValueError("SVG 中仅识别到背景，请检查分组名称。")
    return art.isolated(selected, art.size) if len(selected) < len(art.shapes) else art.render()


def _local(name):
    return name.rsplit("}", 1)[-1]


def _dimension(value, default):
    if not value or value.strip() == "100%":
        return default
    match = NUM.fullmatch(value.strip())
    if not match:
        raise ValueError("SVG 尺寸无法确定，请设置画布像素或 viewBox。")
    return float(match[1]) * {"": 1, "px": 1, "in": 96, "cm": 96/2.54,
                              "mm": 96/25.4, "pt": 96/72, "pc": 16}[(match[2] or "").lower()]


def _canvas(root):
    v = [float(t) for t in re.split(r"[\s,]+", root.get("viewBox", "").strip()) if t]
    if v and (len(v) != 4 or not all(math.isfinite(x) and abs(x) < 1e8 for x in v)
              or min(v[2:]) <= 0):
        raise ValueError("SVG viewBox 无效。")
    w = _dimension(root.get("width"), v[2] if v else 0)
    h = _dimension(root.get("height"), v[3] if v else 0)
    if not (0 < min(w, h) <= max(w, h) <= 1e6) or max(w, h) > 100*min(w, h):
        raise ValueError("SVG 缺少有效画布尺寸或比例过大。")
    # Small vector icons can be sampled above their display resolution.
    scale = min(3072/max(w, h), max(1., 768/max(w, h)))
    if not v:
        root.set("viewBox", f"0 0 {w:g} {h:g}")
    return max(1, round(w*scale)), max(1, round(h*scale))


def _safe_style(value):
    # Reject escaped URL tokens, external CSS and all non-fragment resource references.
    if any(t in value for t in ("\\", "/*", "@", "\0")) or re.search(
            r"url\s*\(|(?:file|https?|data|javascript):", INTERNAL.sub("", value), re.I):
        raise ValueError("SVG 仅支持画布内引用，请先把外部素材转为本地路径。")


def _parse(data):
    try:
        from defusedxml import ElementTree as safe
        from defusedxml.common import DefusedXmlException
    except ImportError as e:
        raise RuntimeError("请安装 SVG 解析组件 defusedxml。") from e
    if not 0 < len(data) <= MAX_BYTES:
        raise ValueError("SVG 文件需小于 4 MiB。")
    try:
        root = safe.fromstring(data, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    except (ET.ParseError, DefusedXmlException, LookupError) as e:
        raise ValueError("SVG 结构无效，不能包含 DTD 或实体。") from e
    if root.tag not in ("svg", f"{{{SVG}}}svg"):
        raise ValueError("文件缺少 SVG 画布。")
    ids, links = {}, []
    stack = [(root, None, 0, False)]
    count = 0
    while stack:
        node, parent, depth, in_defs = stack.pop()
        name = _local(node.tag)
        count += 1
        if depth > 48 or count > MAX_SHAPES:
            raise ValueError("SVG 嵌套或元素过多，请简化图形。")
        if name in {"metadata", "namedview", "desc", "title"} and parent is not None:
            if name == "title" and node.text and not parent.get("data-name"):
                parent.set("data-name", node.text.strip()[:96])
            parent.remove(node)
            continue
        if name not in PAINT | RESOURCES or (node.tag.startswith("{") and
                                            not node.tag.startswith("{"+SVG+"}")):
            raise ValueError(f"SVG 包含暂不支持的 {name[:32]}，请把文字和特效转换为路径。")
        node.tag = "{"+SVG+"}"+name
        node.tail = None
        if name == "style":
            _safe_style(node.text or "")
            if re.search(r"(?:^|[;{])\s*(?:width|height|filter)\s*:", node.text or "", re.I):
                raise ValueError("请将 SVG 样式中的尺寸或滤镜转换为路径属性。")
        else:
            node.text = None
        if node.get("id"):
            if node.get("id") in ids:
                raise ValueError("SVG 中存在重复的元素 ID。")
            ids[node.get("id")] = (name, in_defs, node)
        for attr, value in list(node.attrib.items()):
            key = _local(attr)
            if key.lower().startswith("on") or key == "base":
                raise ValueError("SVG 不允许脚本、事件或外部路径。")
            if attr.startswith("{") and attr not in ("{"+INK+"}label", "{"+XLINK+"}href"):
                del node.attrib[attr]
                continue
            if key == "style" and re.search(r"(?:^|;)\s*(?:width|height|filter)\s*:", value, re.I):
                raise ValueError("请将 SVG 样式中的尺寸或滤镜转换为路径属性。")
            if key == "href":
                if not LINK.fullmatch(value) or name not in {"use", "linearGradient", "radialGradient"}:
                    raise ValueError("SVG 仅允许引用文件内部的形状或渐变。")
                links.append((name, value[1:]))
            elif key not in {"d", "points", "id", "data-name", "label"}:
                _safe_style(value)
        stack.extend((child, node, depth+1, in_defs or name in RESOURCES) for child in node)
    cost = 0
    for kind, target in links:
        tag, inside, ref = ids.get(target, (None, False, None))
        if kind == "use":
            if not inside or tag not in SHAPES-{"use"} or len(ref):
                raise ValueError("请将 SVG 中复用的组合图形展开为独立路径。")
            cost += len(ref.get("d", ""))+len(ref.get("points", ""))
        elif tag not in {"linearGradient", "radialGradient"}:
            raise ValueError("SVG 渐变引用无效。")
    if cost > MAX_BYTES*2:
        raise ValueError("SVG 路径复用次数过多。")
    return root


class Artwork:
    def __init__(self, data):
        self.root = _parse(data)
        self.size = _canvas(self.root)
        self.root.set("width", str(self.size[0]))
        self.root.set("height", str(self.size[1]))
        self.groups = 0
        self.shapes = []
        self._walk(self.root, ())

    @classmethod
    def read(cls, file):
        with Path(file).open("rb") as f:
            return cls(f.read(MAX_BYTES+1))

    def _walk(self, node, names):
        tag = _local(node.tag)
        if tag in RESOURCES:
            return
        here = tuple(v[:96] for v in (node.get("data-name"), node.get("{"+INK+"}label"),
                                      node.get("aria-label"), node.get("id")) if v)
        if tag in SHAPES:
            self.shapes.append((node, here+names))
        else:
            self.groups += int(tag == "g")
            for child in node:
                self._walk(child, here+names)

    def canonical(self):
        data = ET.tostring(self.root, encoding="utf-8")
        if len(data) > MAX_BYTES:
            raise ValueError("规范化后 SVG 过大，请简化路径。")
        return data

    def render(self, size=None):
        try:
            import resvg_py
        except ImportError as exc:
            raise RuntimeError("请安装 SVG 渲染组件 resvg-py。") from exc
        w, h = size or self.size
        if w < 1 or h < 1 or max(w, h) > 3072:
            raise ValueError("SVG 输出尺寸无效。")
        self.root.set("width", str(w))
        self.root.set("height", str(h))
        try:
            png = resvg_py.svg_to_bytes(svg_string=ET.tostring(self.root, encoding="unicode"),
                                        width=w, height=h, skip_system_fonts=True, max_depth=64, dpi=96.)
        finally:
            self.root.set("width", str(self.size[0]))
            self.root.set("height", str(self.size[1]))
        with Image.open(io.BytesIO(png)) as rendered:
            if rendered.size != (w, h):
                raise ValueError("SVG 渲染尺寸与画布不一致。")
            return rendered.convert("RGBA")

    def isolated(self, selected, size):
        """Render selected path indices with original ancestors, clips and paint."""
        hidden = []
        try:
            for i, (node, _) in enumerate(self.shapes):
                if i not in selected:
                    hidden.append((node, node.tag))
                    # A defs container is not drawable, even if a class
                    # overrides the display property of every path.
                    node.tag = "{"+SVG+"}defs"
            return self.render(size)
        finally:
            for node, tag in hidden:
                node.tag = tag


def embedded(image):
    """Accept transported geometry only after a safe render matches every RGBA pixel."""
    value = image.info.get("PygmalionSVG")
    if not isinstance(value, str) or not value:
        return None
    art = Artwork(value.encode("utf-8"))
    if art.size != image.size or visible_artwork(art).tobytes() != image.convert("RGBA").tobytes():
        raise ValueError("SVG 路径与当前画面不一致，请从原始文件重新导入。")
    return art


def save_transport(image, path, art):
    from PIL.PngImagePlugin import PngInfo
    meta = PngInfo()
    if art is not None:
        meta.add_itxt("PygmalionSVG", art.canonical().decode("utf-8"))
    image.save(path, pnginfo=meta)


if __name__ == "__main__":
    try:
        art = Artwork.read(sys.argv[1])
        save_transport(visible_artwork(art), sys.argv[2], art)
        if len(sys.argv) > 3:
            Path(sys.argv[3]).write_bytes(art.canonical())
    except Exception as error:
        print(str(error)[:280], file=sys.stderr)
        raise SystemExit(1)

