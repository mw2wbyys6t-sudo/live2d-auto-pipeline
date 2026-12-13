"""通用垫底层：画在所有部件之下的整身底图。

分层把立绘切成互斥的部件，每个像素只归一个层。层一动（呼吸、摆臂、头发
摆动），让开的地方就露出背景。遮挡补画只覆盖 ``AMODAL_PARTS`` 里的少数层，
其余的缝没有东西兜底。

垫底层把**原图里本来就完全不透明的像素**原样复制一份，画在最底下：

* 现有层带着源图自身的 alpha。源图 alpha=255 的像素上，静止合成已经不透明，
  垫底层压在下面不改变合成结果；源图 alpha<255 的抗锯齿边缘不进垫底层，
  所以边缘也不变。静止画面只会更接近原图（无层认领的不透明像素被它补上）。
* 上面的层移开时，露出的是那个位置原本的画面，而不是背景。

这里不扩边、不补画：每个像素都取自原图。
"""

from __future__ import annotations

from typing import Dict, Optional, Tuple

import numpy as np

from core.logger import get_logger

log = get_logger("segment.underlay")

#: 垫底层的层名。不能含 hair / skirt / tail / ear / boot_cuff 等词：
#: 骨骼与变形器按整词关键词认领图层，命中就会被挂进局部变形器跟着动。
UNDERLAY_LAYER = "body_underlay"


def build_underlay(
    img_arr: np.ndarray,
    foreground: Optional[np.ndarray],
) -> Optional[Tuple[np.ndarray, Dict[str, int]]]:
    """Build the underlay RGBA array from the source image.

    Args:
        img_arr: Source image as an ``(H, W, 4)`` uint8 array.
        foreground: Silhouette of the source image (bool). ``None`` means the
            image has no transparent silhouette — an opaque input would turn
            the underlay into a full-canvas rectangle, so nothing is built.

    Returns:
        ``(rgba, stats)`` where ``rgba`` holds the source pixels on every
        fully opaque silhouette pixel and is transparent elsewhere; ``None``
        when there is nothing to build.
    """
    arr = np.asarray(img_arr)
    if arr.ndim != 3 or arr.shape[2] < 4 or foreground is None:
        return None
    solid = (arr[:, :, 3] == 255) & np.asarray(foreground, dtype=bool)
    count = int(solid.sum())
    if count == 0:
        return None
    layer = np.zeros(arr.shape[:2] + (4,), dtype=np.uint8)
    layer[solid] = arr[solid][:, :4]
    return layer, {"solid_pixels": count}
