//! Selected-part edits. Candidates are built from an immutable document.
//! They can be applied only to the same revision after a visual comparison.
use super::{BlendMode, Layer, LayerPixels, Segmentation, tiles};
use image::{Rgba, RgbaImage, imageops};

pub(crate) struct Change {
    pub layers: Vec<Layer>,
    pub preview: RgbaImage,
    pub changed: usize,
}

#[derive(Clone, Copy)]
pub(crate) enum Request {
    Separate { seed: [u32; 2], tolerance: u8 },
    Extend { radius: u8 },
}

impl Segmentation {
    fn raw_part(&self, index: usize) -> RgbaImage {
        let part = &self.layers[index];
        let (w, h) = self.image.dimensions();
        match part.pixels.as_ref() {
            LayerPixels::Mask(m) => RgbaImage::from_fn(w, h, |x, y| {
                if m[(y * w + x) as usize] == 0 {
                    Rgba([0; 4])
                } else {
                    self.image[(x, y)]
                }
            }),
            LayerPixels::Rgba(img) => {
                let mut out = RgbaImage::new(w, h);
                let [x, y] = part.pixel_origin;
                imageops::replace(&mut out, img, x.into(), y.into());
                out
            }
        }
    }

    pub(crate) fn local_candidate(
        &self,
        index: usize,
        request: Request,
    ) -> Result<Change, &'static str> {
        let part = self.layers.get(index).ok_or("请先选中部件")?;
        if part.locked {
            return Err("已锁定，请先解锁这个部件");
        }
        let (w, h) = self.image.dimensions();
        let area = w as usize * h as usize;
        if area == 0 || area > 12 * 1024 * 1024 {
            return Err("当前画布过大，请先导出备份并缩小画布");
        }
        let mut pixels = self.raw_part(index);
        let (layers, marked) = match request {
            Request::Separate { seed, tolerance } => {
                let selected = grow_region(&pixels, seed, tolerance)?;
                (
                    self.split_with_mask(index, None, 2, Some(&selected))?,
                    selected,
                )
            }
            Request::Extend { radius } => {
                if part.clipping_mask
                    || part.blend_mode != BlendMode::Normal
                    || !part.visible
                    || part.opacity == 0
                {
                    return Err("请选中可见且使用正常混合的底层部件");
                }
                let order = |i: usize| {
                    (
                        (i as i32) * 10 + i32::from(self.layers[i].draw_order_offset),
                        i,
                    )
                };
                let mut cover = vec![0u8; area];
                for (i, front) in self.layers.iter().enumerate() {
                    if order(i) <= order(index)
                        || front.clipping_mask
                        || front.opacity < 255
                        || !front.visible
                        || front.blend_mode != BlendMode::Normal
                    {
                        continue;
                    }
                    let [x0, y0] = front.pixel_origin;
                    let (sw, sh) = match front.pixels.as_ref() {
                        LayerPixels::Mask(_) => (w, h),
                        LayerPixels::Rgba(img) => img.dimensions(),
                    };
                    for y in y0..(y0 + sh).min(h) {
                        for x in x0..(x0 + sw).min(w) {
                            if front.alpha_at(&self.image, x, y) == 255 {
                                cover[(y * w + x) as usize] = 1;
                            }
                        }
                    }
                }
                let marked = extend(&mut pixels, &cover, radius.clamp(1, 36))?;
                let mut new_layer = part.clone();
                (new_layer.pixel_origin, new_layer.pixels) =
                    tiles::pack(LayerPixels::Rgba(pixels.clone()));
                (vec![new_layer], marked)
            }
        };
        // Include clipping, blends, masks, opacity, tint and draw order in
        // the check. Never accept a change that alters the resting portrait.
        let mut candidate = self.clone();
        candidate
            .layers
            .splice(index..=index, layers.iter().cloned());
        if candidate.composite() != self.composite() {
            return Err("此次调整会改变合成画面，已保留原部件。请检查裁切关联和顺序");
        }
        let mut changed = 0;
        for (pixel, mark) in pixels.pixels_mut().zip(marked) {
            if mark != 0 {
                changed += 1;
                for (c, accent) in [86u16, 247, 191].into_iter().enumerate() {
                    pixel[c] = ((u16::from(pixel[c]) + accent * 2) / 3) as u8;
                }
                pixel[3] = pixel[3].max(146);
            }
        }
        Ok(Change {
            layers,
            preview: pixels,
            changed,
        })
    }
}

fn neighbors(i: usize, w: usize, h: usize) -> impl Iterator<Item = usize> {
    let x = i % w;
    let y = i / w;
    [
        (x > 0).then(|| i - 1),
        (x + 1 < w).then_some(i + 1),
        (y > 0).then(|| i - w),
        (y + 1 < h).then_some(i + w),
    ]
    .into_iter()
    .flatten()
}

// The seed limits colour drift along a gradient. The local edge condition
// stops a jump through a narrow, high-contrast line of a similar hue.
fn grow_region(
    image: &RgbaImage,
    [sx, sy]: [u32; 2],
    tolerance: u8,
) -> Result<Vec<u8>, &'static str> {
    let w = image.width() as usize;
    let h = image.height() as usize;
    if sx >= w as u32 || sy >= h as u32 || image[(sx, sy)][3] < 8 {
        return Err("请点在部件的可见颜色上");
    }
    let i = sy as usize * w + sx as usize;
    let pixels = image.as_raw();
    let delta = |a: usize, b: usize| {
        let r = i32::from(pixels[4 * a]) - i32::from(pixels[4 * b]);
        let g = i32::from(pixels[4 * a + 1]) - i32::from(pixels[4 * b + 1]);
        let b = i32::from(pixels[4 * a + 2]) - i32::from(pixels[4 * b + 2]);
        2 * r * r + 4 * g * g + b * b
    };
    let limit = 7 * i32::from(tolerance.clamp(3, 120)).pow(2);
    let mut selection = vec![0u8; w * h];
    let mut todo = vec![i as u32];
    selection[i] = 1;
    while let Some(k) = todo.pop() {
        for j in neighbors(k as usize, w, h) {
            if selection[j] == 0
                && pixels[4 * j + 3] != 0
                && delta(i, j) <= limit
                && delta(k as usize, j) <= limit * 3 / 4 + 90
            {
                selection[j] = 1;
                todo.push(j as u32)
            }
        }
    }
    Ok(selection)
}

// Geodesic extension is confined to the opaque footprint of higher layers.
// Read only original colour from this part and completed previous rings.
// No writes to the artist's pre-existing pixels, including soft edges.
fn extend(image: &mut RgbaImage, cover: &[u8], radius: u8) -> Result<Vec<u8>, &'static str> {
    let w = image.width() as usize;
    let h = image.height() as usize;
    let mut marked = vec![0u8; w * h];
    let mut edge = Vec::new();
    let pixels = image.as_mut();
    for i in 0..w * h {
        if cover[i] != 0
            && pixels[4 * i + 3] == 0
            && neighbors(i, w, h).any(|j| pixels[4 * j + 3] > 48)
        {
            marked[i] = 1;
            edge.push(i as u32);
        }
    }
    if edge.is_empty() {
        return Err("没有可安全补画的位置。请检查前后顺序，或使用画笔选区补画");
    }
    let mut next = Vec::new();
    for step in 1..=radius {
        for k in edge.drain(..) {
            let i = k as usize;
            let mut sum = [0u32; 3];
            let mut weight = 0;
            for n in neighbors(i, w, h) {
                if marked[n] >= step {
                    continue;
                }
                let a = u32::from(pixels[4 * n + 3]);
                if a > 0 {
                    for c in 0..3 {
                        sum[c] += u32::from(pixels[4 * n + c]) * a;
                    }
                    weight += a;
                } else if step < radius && cover[n] != 0 && marked[n] == 0 {
                    marked[n] = step + 1;
                    next.push(n as u32)
                }
            }
            if weight == 0 {
                return Err("缺少当前部件的可见颜色，已取消补画");
            }
            for c in 0..3 {
                pixels[4 * i + c] = ((sum[c] + weight / 2) / weight) as u8;
            }
            pixels[4 * i + 3] = 255;
        }
        std::mem::swap(&mut edge, &mut next);
        if edge.is_empty() {
            break;
        }
    }
    Ok(marked)
}
