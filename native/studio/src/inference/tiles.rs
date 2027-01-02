//! Compact storage for sparse layer art. The document and PNGs remain full size.
use super::{Layer, LayerPixels, Segmentation, apply_layer_color_grade, scale_alpha};
use image::{RgbaImage, imageops};
use std::borrow::Cow;
use std::sync::Arc;

// Bound all four channels, including the RGB behind alpha=0. Keep two texels of
// margin so preview bilinear filtering sees the same samples as the full image.
fn compact(img: RgbaImage) -> ([u32; 2], RgbaImage) {
    let (w, h) = img.dimensions();
    if w < 16 || h < 16 {
        return ([0; 2], img);
    }
    let row_bytes = w as usize * 4;
    let zero = vec![0u8; row_bytes];
    let (mut x0, mut y0, mut x1, mut y1) = (w, h, 0, 0);
    for (y, row) in img.as_raw().chunks_exact(row_bytes).enumerate() {
        if row == zero {
            continue;
        }
        let y = y as u32;
        y0 = y0.min(y);
        y1 = y + 1;
        if x0 > 0
            && let Some(x) = row[..x0 as usize * 4]
                .chunks_exact(4)
                .position(|p| p != [0; 4])
        {
            x0 = x as u32;
        }
        if x1 < w
            && let Some(x) = row[x1 as usize * 4..]
                .rchunks_exact(4)
                .position(|p| p != [0; 4])
        {
            x1 = w - x as u32;
        }
    }
    if y1 == 0 {
        return ([0; 2], RgbaImage::new(1, 1));
    }
    let (x, y) = (x0.saturating_sub(2), y0.saturating_sub(2));
    let (width, height) = ((x1 + 2).min(w) - x, (y1 + 2).min(h) - y);
    if u64::from(width) * u64::from(height) * 5 >= u64::from(w) * u64::from(h) * 4 {
        return ([0; 2], img);
    }
    (
        [x, y],
        imageops::crop_imm(&img, x, y, width, height).to_image(),
    )
}

pub(super) fn pack(data: LayerPixels) -> ([u32; 2], Arc<LayerPixels>) {
    match data {
        LayerPixels::Rgba(image) => {
            let (at, rgba) = compact(image);
            (at, Arc::new(LayerPixels::Rgba(rgba)))
        }
        mask => ([0; 2], Arc::new(mask)),
    }
}

impl Layer {
    pub(super) fn alpha_at(&self, source: &RgbaImage, x: u32, y: u32) -> u8 {
        if !self.visible {
            return 0;
        }
        let a = match self.pixels.as_ref() {
            LayerPixels::Mask(m) => {
                if m[(y * source.width() + x) as usize] == 0 {
                    return 0;
                }
                source[(x, y)][3]
            }
            LayerPixels::Rgba(img) => {
                let [dx, dy] = self.pixel_origin;
                if x < dx || y < dy || x - dx >= img.width() || y - dy >= img.height() {
                    return 0;
                }
                img[(x - dx, y - dy)][3]
            }
        };
        scale_alpha(a, self.opacity)
    }
}

impl Segmentation {
    pub(crate) fn layer_region(&self, index: usize) -> ([u32; 2], Cow<'_, RgbaImage>) {
        let layer = &self.layers[index];
        let mut region = match layer.pixels.as_ref() {
            LayerPixels::Rgba(image) => Cow::Borrowed(image),
            LayerPixels::Mask(mask) => {
                let mut image = self.image.clone();
                for (p, &flag) in image.pixels_mut().zip(mask) {
                    if flag == 0 {
                        p.0 = [0; 4];
                    }
                }
                Cow::Owned(image)
            }
        };
        if layer.has_color_grade() {
            apply_layer_color_grade(layer, region.to_mut());
        }
        (layer.pixel_origin, region)
    }

    pub fn layer_image(&self, index: usize) -> RgbaImage {
        let ([x, y], pixels) = self.layer_region(index);
        if pixels.dimensions() == self.image.dimensions() {
            return pixels.into_owned();
        }
        let mut image = RgbaImage::new(self.image.width(), self.image.height());
        // replace, not source-over, to preserve colors under transparent pixels.
        imageops::replace(&mut image, pixels.as_ref(), x.into(), y.into());
        image
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use image::Rgba;

    fn sample() -> Segmentation {
        let mut art = RgbaImage::new(1024, 512);
        for x in 701..720 {
            for y in 402..420 {
                art[(x, y)] = Rgba([103, 48, 138, 180]);
                art[(x + 41, y - 36)] = Rgba([225, 50, 81, 92]);
            }
        }
        Segmentation {
            foreground: None,
            model_name: "Sparse".into(),
            image: RgbaImage::new(1024, 512),
            layers: vec![Layer::from_pixels(
                "test".into(),
                LayerPixels::Rgba(art),
                true,
                128,
            )],
            evidence: Default::default(),
        }
    }
    #[test]
    fn offsets_survive_repeated_split_and_copy() {
        let mut seg = sample();
        let original = seg.composite();
        assert_eq!(seg.layers[0].pixel_origin, [699, 364]);
        assert_eq!(seg.layer_region(0).1.dimensions(), (64, 58));
        seg.layers = seg.split_parts(0, None, 4).unwrap();
        assert_eq!(seg.layers.len(), 2);
        assert_eq!(seg.composite(), original);
        let layer = seg.layer_image(1);
        let p = layer
            .enumerate_pixels()
            .find(|(_, _, px)| px[3] > 0)
            .unwrap();
        let [x, y] = [p.0, p.1];
        let parts = seg
            .split_parts(
                1,
                Some([
                    x as f32 / 1024.,
                    y as f32 / 512.,
                    (x + 9) as f32 / 1024.,
                    (y + 10) as f32 / 512.,
                ]),
                4,
            )
            .unwrap();
        seg.layers.splice(1..2, parts);
        assert_eq!(seg.composite(), original);
    }
    #[test]
    fn rgba_round_trip_preserves_transparent_rgb_and_single_pixels() {
        let mut seg = sample();
        for p in [(0, 0), (860, 460), (1023, 511)] {
            let mut art = RgbaImage::new(1024, 512);
            art[p] = Rgba([206, 75, 0, 0]);
            art[(806, 422)] = Rgba([27, 93, 7, 232]);
            assert!(seg.replace_layer_image(0, art.clone()));
            assert_eq!(seg.layer_image(0), art);
            assert!(seg.layer_thumbnail(0, 32).pixels().any(|p| p[3] > 0));
        }
        let empty = RgbaImage::new(1024, 512);
        assert!(seg.replace_layer_image(0, empty.clone()));
        assert_eq!(seg.layer_image(0), empty);
    }
    #[test]
    fn displaced_clip_samples_unmoved_base_without_touching_other_layers() {
        let mut seg = sample();
        let mut cover = RgbaImage::new(1024, 512);
        for x in 690..715 {
            for y in 410..423 {
                cover[(x, y)] = Rgba([0, 221, 30, 232]);
            }
        }
        seg.insert_layer_image(1, "tint".into(), cover);
        seg.layers[1].clipping_mask = true;
        let original = seg.composite();
        let shifted = seg.composite_with_peel(Some(1), 8., false);
        assert_eq!(shifted[(699, 411)][3], 0);
        assert!(shifted[(716, 409)][1] > original[(716, 409)][1]);
        assert_eq!(shifted[(720, 409)][3], 0);
        seg.layers[0].visible = false;
        assert!(seg.composite().pixels().all(|p| p[3] == 0));
    }
}

#[test]
fn keep_boundary_review_after_save_and_reopen() -> super::Result<()> {
    let out = tempfile::tempdir()?;
    let mut doc = Segmentation {
        model_name: "test".into(),
        evidence: Default::default(),
        foreground: Some(serde_json::from_str(
            r#"{"method":"isnet","review_required":true,"reason":"脚踝被裁切","clipped_edges":["bottom"],"confidence":0.7}"#,
        )?),
        image: RgbaImage::new(18, 24),
        layers: vec![],
    };
    doc.insert_layer_image(0, "head".into(), doc.image.clone());
    let manifest = doc.export(out.path())?;
    let reopened = Segmentation::reopen(&manifest.join("layers.json"))?;
    let note = reopened.foreground.ok_or("missing foreground review")?;
    assert!(note.review_required);
    assert_eq!(note.reason, "脚踝被裁切");
    assert_eq!(serde_json::to_value(note)?["confidence"], 0.7);
    Ok(())
}
