//! Non-destructive exact pixel partitioning for the layer editor.
use super::{Layer, LayerPixels, Segmentation};

impl Segmentation {
    pub(crate) fn split_parts(
        &self,
        index: usize,
        area: Option<[f32; 4]>,
        limit: usize,
    ) -> Result<Vec<Layer>, &'static str> {
        self.split_with_mask(index, area, limit, None)
    }

    pub(crate) fn split_with_mask(
        &self,
        index: usize,
        area: Option<[f32; 4]>,
        limit: usize,
        mask: Option<&[u8]>,
    ) -> Result<Vec<Layer>, &'static str> {
        // Match the project reader's maximum so a split can always be reopened.
        if self.layers.len() >= 128 {
            return Err("已达 128 层上限，请先合并图层");
        }
        let limit = limit.min(129 - self.layers.len());
        let layer = self.layers.get(index).ok_or("请先选中图层")?;
        if layer.locked {
            return Err("先解锁图层再拆分");
        }
        if self.layers.get(index + 1).is_some_and(|x| x.clipping_mask) {
            return Err("上方图层依赖当前轮廓，取消裁切关联后再拆分");
        }
        let (w, h) = self.image.dimensions();
        let len = w as usize * h as usize;
        if len == 0 || limit < 2 {
            return Err("当前没有可拆分区域");
        }
        let capacity = (super::PSD_IMPORT_BUDGET / (len as u64 * 4)) as usize;
        let limit = limit.min(capacity.saturating_sub(self.layers.len()));
        if limit < 2 {
            return Err("画布尺寸较大，拆分将超过项目回读内存上限");
        }
        let mut groups = vec![0u8; len];
        let mut opaque = 0usize;
        for (i, slot) in groups.iter_mut().enumerate() {
            let visible = match layer.pixels.as_ref() {
                LayerPixels::Mask(m) => m[i] != 0 && self.image.as_raw()[4 * i + 3] != 0,
                LayerPixels::Rgba(img) => {
                    let [dx, dy] = layer.pixel_origin;
                    let (x, y) = (i as u32 % w, i as u32 / w);
                    x >= dx
                        && y >= dy
                        && x - dx < img.width()
                        && y - dy < img.height()
                        && img[(x - dx, y - dy)][3] != 0
                }
            };
            if visible {
                *slot = 255;
                opaque += 1;
            }
        }
        if opaque < 2 {
            return Err("图层没有足够的可见内容");
        }
        let count = if let Some(mask) = mask {
            if mask.len() != groups.len() {
                return Err("选区尺寸和部件不一致");
            }
            let mut selected = 0;
            for (id, &flag) in groups.iter_mut().zip(mask) {
                if *id != 0 {
                    *id = if flag != 0 {
                        selected += 1;
                        2
                    } else {
                        1
                    };
                }
            }
            if selected == 0 || selected == opaque {
                return Err("请调整范围，保留一部分原图层");
            }
            2
        } else if let Some([l, t, r, b]) = area {
            let mut selected = 0usize;
            for (i, g) in groups.iter_mut().enumerate().filter(|(_, g)| **g != 0) {
                let x = (i % w as usize) as f32 + 0.5;
                let y = (i / w as usize) as f32 + 0.5;
                *g = if x >= l * w as f32
                    && x < r * w as f32
                    && y >= t * h as f32
                    && y < b * h as f32
                {
                    selected += 1;
                    2
                } else {
                    1
                };
            }
            if selected == 0 || selected == opaque {
                return Err("请只框住图层的一部分");
            }
            2
        } else {
            // One byte per pixel, no RGBA copy per component until it qualifies.
            let mut count = 0;
            let mut queue = Vec::new();
            for start in 0..len {
                if groups[start] != 255 {
                    continue;
                }
                groups[start] = 254;
                queue.clear();
                queue.push(start);
                let mut cursor = 0;
                while cursor < queue.len() {
                    let k = queue[cursor];
                    cursor += 1;
                    let x = k % w as usize;
                    let y = k / w as usize;
                    for row in y.saturating_sub(1)..=(y + 1).min(h as usize - 1) {
                        for col in x.saturating_sub(1)..=(x + 1).min(w as usize - 1) {
                            let n = row * w as usize + col;
                            if groups[n] == 255 {
                                groups[n] = 254;
                                queue.push(n);
                            }
                        }
                    }
                }
                let id = if queue.len() >= (opaque / 2000).max(8) && count < limit.min(64) {
                    count += 1;
                    count as u8
                } else {
                    1
                };
                for &k in &queue {
                    groups[k] = id;
                }
            }
            if count < 2 {
                return Err("未找到独立部件，可改用框选拆分");
            }
            count
        };
        let mut result = Vec::with_capacity(count);
        let mut suffix = 2;
        for id in 1..=count {
            let mut part = layer.clone();
            if id > 1 {
                loop {
                    let candidate = format!("{}_part_{suffix:02}", layer.name);
                    suffix += 1;
                    if !self
                        .layers
                        .iter()
                        .any(|l| l.name.eq_ignore_ascii_case(&candidate))
                    {
                        part.name = candidate;
                        break;
                    }
                }
            }
            let (origin, pixels) = super::tiles::pack(match layer.pixels.as_ref() {
                LayerPixels::Mask(mask) => LayerPixels::Mask(
                    mask.iter()
                        .zip(&groups)
                        .map(|(&p, &n)| if n as usize == id { p } else { 0 })
                        .collect(),
                ),
                LayerPixels::Rgba(img) => {
                    let [dx, dy] = layer.pixel_origin;
                    let out = image::RgbaImage::from_fn(img.width(), img.height(), |x, y| {
                        if groups[((y + dy) * w + x + dx) as usize] as usize == id {
                            img[(x, y)]
                        } else {
                            image::Rgba([0; 4])
                        }
                    });
                    LayerPixels::Rgba(out)
                }
            });
            part.pixel_origin = [
                origin[0] + layer.pixel_origin[0],
                origin[1] + layer.pixel_origin[1],
            ];
            part.pixels = pixels;
            result.push(part);
        }
        Ok(result)
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    fn sample() -> Segmentation {
        let mut image = image::RgbaImage::new(16, 6);
        for (x, _, p) in image.enumerate_pixels_mut() {
            if x < 5 || x >= 10 {
                *p = image::Rgba([221, 86, 40, 180]);
            }
        }
        let mut layer =
            Layer::from_pixels("hair".into(), LayerPixels::Rgba(image.clone()), true, 151);
        layer.hue_shift = 15.;
        Segmentation {
            image,
            layers: vec![layer],
            foreground: None,
            model_name: "sample".into(),
            evidence: Default::default(),
        }
    }
    #[test]
    fn split_area_and_islands_keep_composite_and_tint() {
        for rect in [None, Some([0., 0., 0.25, 1.])] {
            let mut s = sample();
            let before = s.composite();
            s.layers = s.split_parts(0, rect, 8).unwrap();
            assert_eq!(s.layers.len(), 2);
            assert_eq!(s.composite(), before);
            assert_eq!(s.layers[1].name, "hair_part_02");
        }
    }
    #[test]
    fn unusable_selections_and_locked_layers_are_rejected() {
        let mut s = sample();
        assert!(s.split_parts(0, Some([0., 0., 1., 1.]), 2).is_err());
        assert!(s.split_parts(0, Some([0.4, 0., 0.55, 1.]), 2).is_err());
        s.layers.resize(128, s.layers[0].clone());
        assert!(s.split_parts(0, None, 2).is_err());
        s.layers.truncate(1);
        s.layers[0].locked = true;
        assert!(s.split_parts(0, None, 2).is_err());
    }
}
