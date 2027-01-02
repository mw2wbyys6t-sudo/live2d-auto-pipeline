"""Prepare local reference and edit masks; conserve all non-edited RGBA pixels."""
from dataclasses import dataclass
import io
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageOps


class ArtError(Exception):
    """Safe to report through the native worker protocol."""


def png_bytes(image: Image.Image) -> bytes:
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


def read_image(filename, mask=False):
    path = Path(filename)
    if not path.is_file() or path.stat().st_size > 64 << 20:
        raise ArtError("找不到参考图或文件超过了 64 MB。")
    with Image.open(path, formats=("PNG", "JPEG", "WEBP")) as im:
        if max(im.size) > 8192 or im.width * im.height > 4096**2:
            raise ArtError("参考图过大，请缩小到 1600 万像素以内。")
        result = ImageOps.exif_transpose(im).convert("L" if mask else "RGBA")
        result.info.clear()
        return result


def _white(source):
    result = Image.new("RGB", source.size, "white")
    result.paste(source, mask=source.getchannel("A"))
    return result


def _face_mask(source, role):
    import numpy as np
    from core.segment_engine.face_detect import detect_face
    from core.segment_engine.head_parse import refine

    rgba = np.asarray(source)
    foreground = rgba[:, :, 3] > 8
    face = detect_face(np.asarray(_white(source)), foreground)
    if face is None or face.source != "yunet":
        raise ArtError("未能可靠定位面部。切换到「局部重绘」，手动框出要修改的位置。")
    x0, y0, x1, y1 = face.box
    w, h = max(x1 - x0, 1), max(y1 - y0, 1)
    mask = Image.new("L", source.size)
    draw = ImageDraw.Draw(mask)
    if role == "outfit":
        if y1+.12*h >= source.height:
            raise ArtError("当前参考图没有足够的服装区域。")
        draw.rectangle((0, y1 + .12*h, source.width, source.height), fill=255)
    elif role == "expression":
        eyes = face.eye_mid[1]
        draw.ellipse((x0 + .04*w, max(y0, eyes-.35*h), x1-.04*w, y1-.05*h), fill=255)
    elif role in {"left_pin", "right_pin"}:
        x = x0 if role == "left_pin" else x1
        draw.ellipse((x-.34*w, y0-.35*h, x+.34*w, y0+.29*h), fill=255)
    elif role == "hair":
        try:
            parts, _ = refine({}, rgba, foreground, face)
        except Exception as e:
            raise ArtError("无法读取头发分区，请改用局部重绘。") from e
        hair = np.zeros(foreground.shape, dtype=bool)
        for name in ("hair_front", "hair_back"):
            if name in parts:
                hair |= parts[name]
        if hair.sum() < .035*w*h:
            raise ArtError("头发区域识别不充分，请手动框选。")
        mask = Image.fromarray(hair.astype("uint8")*255).filter(ImageFilter.MaxFilter(5))
        ImageDraw.Draw(mask).ellipse((x0+.05*w, face.eye_mid[1]-.18*h, x1-.05*w, y1), fill=0)
    else:
        raise ArtError("局部重绘需要先选择遮罩或圈选范围。")
    return mask


def _crop(box, size):
    """Retain useful surroundings while giving small accessories enough latent pixels."""
    x0, y0, x1, y1 = box
    w, h = size
    pad = max(20, round(max(x1-x0, y1-y0)*.48))
    return max(x0-pad,0), max(y0-pad,0), min(x1+pad,w), min(y1+pad,h)


def use_figure_guide(data):
    # Only an opt-in new full-length drawing on a light studio ground. Never
    # replace a reference, user mask, close-up or requested environment.
    return (data.get("engine") == "builtin" and data.get("mode", "new") == "new"
            and data.get("figure_guide") is True and not data.get("reference") and not data.get("mask"))


def figure_guide(size):
    """Soft composition prior for SD inpainting. Does not crop the decoded image."""
    w, h = size
    mask = Image.new("L", size, 0)
    # Half widths are in canvas coordinates. The larger envelope around
    # shoulders and skirt leaves room for loose hair, sleeves and long coats.
    shape = ((.065, .108), (.11, .192), (.20, .211), (.28, .29),
             (.54, .327), (.73, .266), (.87, .205), (.94, .22))
    left = [(w * (.5 - half), h * y) for y, half in shape]
    right = [(w * (.5 + half), h * y) for y, half in reversed(shape)]
    ImageDraw.Draw(mask).polygon(left + right, fill=255)
    return mask


@dataclass
class Edit:
    image: Image.Image
    mask: Image.Image
    strength: float
    original: Image.Image | None = None
    selection: Image.Image | None = None
    crop: tuple | None = None
    inner: tuple | None = None

    @classmethod
    def prepare(cls, data, size):
        w, h = size
        role = data.get("mode", "new")
        if role == "new":
            if data.get("reference") or data.get("mask"):
                raise ArtError("有附件时请选择参考图或局部重绘模式。")
            mask = figure_guide(size) if use_figure_guide(data) else Image.new("L", size, 255)
            return cls(Image.new("RGB", size, "white"), mask, 1.)
        if not data.get("reference"):
            raise ArtError("请先添加参考图，或引用当前画布。")
        source = read_image(data["reference"])
        if not source.getbbox():
            raise ArtError("参考图完全透明，请换一张图片。")
        selection = None
        if role not in {"reference","front","left","right","back"}:
            if role == "patch" and data.get("mask"):
                selection = read_image(data["mask"], mask=True)
                if selection.size != source.size:
                    raise ArtError("遮罩与原图尺寸不一致，请重新选取。")
            elif role == "patch" and data.get("rect"):
                bounds = data["rect"]
                if not (len(bounds)==4 and all(isinstance(v,(int,float)) and 0<=v<=1 for v in bounds)
                        and bounds[2]>bounds[0] and bounds[3]>bounds[1]):
                    raise ArtError("圈选范围无效，请重新圈选。")
                selection = Image.new("L", source.size)
                rect = tuple(round(x*source.size[i%2]) for i,x in enumerate(bounds))
                if rect[2]-rect[0] >= 2 and rect[3]-rect[1] >= 2:
                    selection.paste(255, rect)
            else:
                selection = _face_mask(source,role)
            box = selection.getbbox()
            if not box or min(box[2]-box[0], box[3]-box[1])<2:
                raise ArtError("要修改的范围太小或为空，请重新选择。")
            crop = _crop(box,source.size)
        else:
            crop = (0,0,*source.size)
        strength = data.get("strength", .84 if selection else .56)
        if not isinstance(strength,(float,int)) or not .15<=strength<=1.:
            raise ArtError("重绘幅度超出可选范围。")
        if not selection and strength >= 1.:
            raise ArtError("整图参考的重绘幅度需要低于 100%，否则原图将失效。")
        sample = ImageOps.contain(_white(source.crop(crop)),size,method=Image.Resampling.LANCZOS)
        x,y = (w-sample.width)//2,(h-sample.height)//2
        inner = (x,y,x+sample.width,y+sample.height)
        image = Image.new("RGB",size,"white")
        image.paste(sample,inner)
        paint = Image.new("L",size,255)
        if selection is not None:
            paint = Image.new("L",size,0)
            small = selection.crop(crop).resize(sample.size, Image.Resampling.BOX)
            paint.paste(small.point(lambda n: 255 if n>0 else 0),inner)
        return cls(image,paint,strength,source,selection,crop,inner)

    def finish(self, result: Image.Image):
        if self.selection is None:
            return result
        if result.size != self.image.size:
            raise ArtError("局部重绘结果与请求尺寸不符，无法准确贴回原图。")
        x0,y0,x1,y1 = self.crop
        patch = result.crop(self.inner).resize((x1-x0,y1-y0), Image.Resampling.LANCZOS)
        region = self.selection.crop(self.crop)
        # Feather inward only. Do not touch even a single exterior alpha/colour byte.
        import numpy as np
        import cv2
        alpha = np.asarray(region)
        distance = cv2.distanceTransform((alpha>0).astype("uint8"),cv2.DIST_L2,3)
        falloff = max(1., min(8., min(region.size)/96.))
        coverage = Image.fromarray((np.minimum(1.,distance/falloff)*alpha).round().astype("uint8"))
        combined = self.original.copy()
        combined.paste(patch.convert("RGBA"), self.crop, coverage)
        return combined
