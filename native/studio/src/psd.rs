use std::{
    io::{self, BufWriter, Write},
    path::{Path, PathBuf},
};

use crate::inference::{LayerGroup, Segmentation};
use image::RgbaImage;

mod reader;
pub(crate) use reader::read;

const MAX_PSD_LAYERS: usize = i16::MAX as usize;
const MAX_PSD_SECTION_BYTES: u64 = 2_000_000_000;
const MAX_SIDE: i32 = 8192;
const MAX_GROUP_DEPTH: usize = 32;

// Standard ResolutionInfo image resource (1005), 72 dpi in 16.16 format,
// pixel/inch resolution units and inch display units. Include conventional
// document resolution metadata for host interoperability.
const IMAGE_RESOURCES: &[u8] = &[
    b'8', b'B', b'I', b'M', 0x03, 0xed, // signature and resource ID
    0, 0, // empty Pascal name, padded to an even length
    0, 0, 0, 16, // resource data length
    0, 72, 0, 0, 0, 1, 0, 1, // horizontal resolution and units
    0, 72, 0, 0, 0, 1, 0, 1, // vertical resolution and units
];

pub(crate) fn validate_groups(groups: &[LayerGroup], width: u32, height: u32) -> io::Result<()> {
    let partial = groups
        .iter()
        .filter(|g| g.opacity > 0 && g.opacity < 255)
        .count();
    if groups.len() > MAX_GROUP_DEPTH
        || partial as u64 * u64::from(width) * u64::from(height) * 4 > 256 << 20
    {
        return Err(io::Error::other("PSD 嵌套层级或半透明组超出预览预算"));
    }
    if groups
        .iter()
        .any(|g| g.name.len() > 4096 || g.name.contains('\0'))
    {
        return Err(io::Error::other("PSD 组名超长或含空字符"));
    }
    Ok(())
}

/// Include transparent RGB values so edits at feathered edges remain lossless.
pub(crate) fn pixel_rect(image: &RgbaImage) -> [u32; 4] {
    let (mut left, mut top) = image.dimensions();
    let (mut right, mut bottom) = (0, 0);
    for (x, y, p) in image.enumerate_pixels() {
        if p.0 != [0; 4] {
            left = left.min(x);
            top = top.min(y);
            right = right.max(x + 1);
            bottom = bottom.max(y + 1);
        }
    }
    if right == 0 {
        [0; 4]
    } else {
        [left, top, right - left, bottom - top]
    }
}

pub(crate) fn extends_canvas([x, y, w, h]: [i32; 4], canvas: &RgbaImage) -> bool {
    x < 0 || y < 0 || x + w > canvas.width() as i32 || y + h > canvas.height() as i32
}

/// Retain original PSD margins, but expand the rectangle if the artist painted
/// outside it. Replacing (rather than blending) also supports erasing.
pub(crate) fn update_region(
    [x, y]: [i32; 2],
    original: &RgbaImage,
    canvas: &RgbaImage,
) -> ([i32; 2], RgbaImage) {
    let [cx, cy, cw, ch] = pixel_rect(canvas).map(|v| v as i32);
    let (mut left, mut top) = (x, y);
    let (mut right, mut bottom) = (x + original.width() as i32, y + original.height() as i32);
    if cw > 0 && ch > 0 {
        left = left.min(cx);
        top = top.min(cy);
        right = right.max(cx + cw);
        bottom = bottom.max(cy + ch);
    }
    let mut image = RgbaImage::new((right - left) as u32, (bottom - top) as u32);
    image::imageops::replace(
        &mut image,
        original,
        i64::from(x - left),
        i64::from(y - top),
    );
    image::imageops::replace(&mut image, canvas, i64::from(-left), i64::from(-top));
    ([left, top], image)
}

fn check_rect([x, y, w, h]: [i32; 4], width: u32, height: u32) -> io::Result<()> {
    if !(0..=MAX_SIDE).contains(&w)
        || !(0..=MAX_SIDE).contains(&h)
        || !(-MAX_SIDE..=MAX_SIDE).contains(&x)
        || !(-MAX_SIDE..=MAX_SIDE).contains(&y)
        || (x + w).max(width as i32) - x.min(0) > MAX_SIDE
        || (y + h).max(height as i32) - y.min(0) > MAX_SIDE
    {
        return Err(io::Error::other("PSD 图层边界超出 8192 像素编辑范围"));
    }
    Ok(())
}

pub(crate) fn restore_region(
    root: &Path,
    file: &Path,
    bounds: [i32; 4],
    canvas: &RgbaImage,
    remaining: &mut u64,
) -> Result<([i32; 2], RgbaImage), Box<dyn std::error::Error>> {
    check_rect(bounds, canvas.width(), canvas.height())?;
    let [x, y, w, h] = bounds;
    let size = (w as u32, h as u32);
    if w as u64 * h as u64 * 4 > *remaining {
        return Err("PSD 图层大小超出工作台内存预算".into());
    }
    let original = if extends_canvas(bounds, canvas) && w > 0 && h > 0 {
        let path = root.join("offcanvas").join(file).canonicalize()?;
        if !path.starts_with(root) {
            return Err("画布外的 PSD 图层数据不在清单目录内".into());
        }
        let pixels = crate::inference::open_image(&path)?.into_rgba8();
        if pixels.dimensions() != size {
            return Err("PSD 画布外图层的尺寸与清单不符".into());
        }
        pixels
    } else {
        RgbaImage::new(size.0, size.1)
    };
    let (origin, image) = update_region([x, y], &original, canvas);
    *remaining = remaining
        .checked_sub(image.as_raw().len() as u64)
        .ok_or("图层大小超出工作台内存预算")?;
    Ok((origin, image))
}

/// PSD stores a bounding divider before each group's contents, followed by
/// the named folder record. Reopen interrupted paths instead of reordering art.
enum Record<'a> {
    Boundary,
    Folder(&'a LayerGroup),
    Pixels(usize),
}

fn records_in_draw_order(document: &Segmentation) -> io::Result<Vec<Record<'_>>> {
    let mut result = Vec::new();
    let mut previous: &[LayerGroup] = &[];
    for (index, layer) in document.layers.iter().enumerate() {
        validate_groups(
            &layer.groups,
            document.image.width(),
            document.image.height(),
        )?;
        let shared = previous
            .iter()
            .zip(&layer.groups)
            .take_while(|(a, b)| a == b)
            .count();
        result.extend(previous[shared..].iter().rev().map(Record::Folder));
        result.extend(layer.groups[shared..].iter().map(|_| Record::Boundary));
        result.push(Record::Pixels(index));
        previous = &layer.groups;
    }
    result.extend(previous.iter().rev().map(Record::Folder));
    Ok(result)
}

/// Encodes one raw scanline using PSD PackBits RLE.
///
/// Follows the classic Apple PackBits contract:
/// - Literal run of `n` bytes (`1..=128`): header `(n - 1) as u8`, followed by `n` raw bytes.
/// - Repeat run of `n` identical bytes (`2..=128`): header `(257 - n) as u8`, followed by 1 byte.
fn packbits_encode_row(row: &[u8], out: &mut Vec<u8>) {
    let mut i = 0;
    let len = row.len();
    while i < len {
        // Prefer repeat runs when at least 3 identical bytes appear (or 2 at the very end/middle
        // where it saves space compared to splitting a literal run).
        let mut run = 1;
        while i + run < len && run < 128 && row[i + run] == row[i] {
            run += 1;
        }
        if run >= 3 {
            out.push((257 - run) as u8);
            out.push(row[i]);
            i += run;
            continue;
        }
        let lit_start = i;
        i += run;
        while i < len && i - lit_start < 128 {
            let mut next_run = 1;
            while i + next_run < len && next_run < 128 && row[i + next_run] == row[i] {
                next_run += 1;
            }
            if next_run >= 3 {
                break;
            }
            let take = next_run.min(128 - (i - lit_start));
            i += take;
        }
        let lit_len = i - lit_start;
        out.push((lit_len - 1) as u8);
        out.extend_from_slice(&row[lit_start..i]);
    }
}

struct EncodedChannel {
    row_lengths: Vec<u16>,
    data: Vec<u8>,
}

impl EncodedChannel {
    fn encoded_len(&self) -> io::Result<u64> {
        let header = 2u64
            .checked_add(
                (self.row_lengths.len() as u64)
                    .checked_mul(2)
                    .ok_or_else(|| io::Error::other("PSD 行长度表超出格式限制"))?,
            )
            .ok_or_else(|| io::Error::other("PSD 通道长度溢出"))?;
        header
            .checked_add(self.data.len() as u64)
            .ok_or_else(|| io::Error::other("PSD 通道长度溢出"))
    }

    fn write_to(&self, out: &mut impl Write) -> io::Result<()> {
        out.write_all(&1u16.to_be_bytes())?; // compression = 1 (PackBits RLE)
        for &len in &self.row_lengths {
            out.write_all(&len.to_be_bytes())?;
        }
        out.write_all(&self.data)
    }
}

fn encode_plane_rle(image: &RgbaImage, channel: usize) -> io::Result<EncodedChannel> {
    let (width, height) = image.dimensions();
    let w = width as usize;
    let h = height as usize;
    let raw = image.as_raw();
    let mut row = vec![0u8; w];
    let mut row_buf = Vec::with_capacity(w + w / 64 + 8);
    let mut row_lengths = Vec::with_capacity(h);
    let mut data = Vec::with_capacity((w * h) / 4 + 64);

    for y in 0..h {
        let base = y * w * 4 + channel;
        for x in 0..w {
            row[x] = raw[base + x * 4];
        }
        row_buf.clear();
        packbits_encode_row(&row, &mut row_buf);
        let row_len = u16::try_from(row_buf.len())
            .map_err(|_| io::Error::other("PSD 单行压缩数据超过 65535 字节"))?;
        row_lengths.push(row_len);
        data.extend_from_slice(&row_buf);
    }

    Ok(EncodedChannel { row_lengths, data })
}

fn encode_rgba_channels(image: &RgbaImage) -> io::Result<[EncodedChannel; 4]> {
    Ok([
        encode_plane_rle(image, 0)?,
        encode_plane_rle(image, 1)?,
        encode_plane_rle(image, 2)?,
        encode_plane_rle(image, 3)?,
    ])
}

pub fn export(document: &Segmentation, folder: &Path) -> io::Result<PathBuf> {
    let (width, height) = document.image.dimensions();
    let order = records_in_draw_order(document)?;
    let count = order.len();
    if width == 0 || height == 0 || width > MAX_SIDE as u32 || height > MAX_SIDE as u32 {
        return Err(io::Error::other("PSD 画布尺寸无效"));
    }
    if document.layers.len() < 2 {
        return Err(io::Error::other(
            "导出分层 PSD 至少需要两个像素图层，请先分层",
        ));
    }
    if count > MAX_PSD_LAYERS {
        return Err(io::Error::other("PSD 图层数量超过格式上限（32767）"));
    }
    let mut records = Vec::new();
    let mut encoded_layers = Vec::with_capacity(count);
    let mut channel_bytes_total: u64 = 0;

    for (sequence, entry) in order.into_iter().enumerate() {
        let mut channels = None;
        let mut bounds = [0i32; 4];
        let (name, opacity, visible, divider, pass, blend_key, clip_flag) = match entry {
            Record::Boundary => ("</Layer group>", 255, true, 3u32, false, *b"norm", 0u8),
            Record::Folder(g) => (
                g.name.as_str(),
                g.opacity,
                g.visible,
                if g.expanded { 1 } else { 2 },
                g.pass_through,
                *b"norm",
                0u8,
            ),
            Record::Pixels(index) => {
                let layer = &document.layers[index];
                let ([x, y], pixels) = document.psd_region(index);
                let (w, h) = (pixels.width() as i32, pixels.height() as i32);
                check_rect([x, y, w, h], width, height)?;
                bounds = [y, x, y + h, x + w];
                if w > 0 && h > 0 {
                    channels = Some(encode_rgba_channels(&pixels)?);
                }
                (layer.name.as_str(), layer.opacity, layer.visible, 0, false, *layer.blend_mode.psd_key(), u8::from(layer.clipping_mask))
            }
        };
        if name.len() > 4096 || name.contains('\0') {
            return Err(io::Error::other("PSD 图层名称过长或含空字符"));
        }
        for value in bounds {
            records.extend(value.to_be_bytes());
        }
        records.extend(4u16.to_be_bytes());
        for (idx, channel_id) in [0i16, 1, 2, -1].into_iter().enumerate() {
            let len = if let Some(ch) = &channels {
                ch[idx].encoded_len()?
            } else {
                2
            };
            let len_u32 =
                u32::try_from(len).map_err(|_| io::Error::other("PSD 单个通道超过格式上限"))?;
            channel_bytes_total = channel_bytes_total
                .checked_add(len)
                .ok_or_else(|| io::Error::other("PSD 图层总大小溢出"))?;
            records.extend(channel_id.to_be_bytes());
            records.extend(len_u32.to_be_bytes());
        }
        records.extend(b"8BIM");
        records.extend(blend_key);
        records.extend([opacity, clip_flag, if visible { 0 } else { 2 }, 0]);

        let ascii: Vec<u8> = name
            .chars()
            .take(63)
            .map(|ch| {
                if ch.is_ascii_graphic() {
                    ch as u8
                } else {
                    b'_'
                }
            })
            .collect();
        let mut extra = vec![0u8; 8]; // empty mask + empty blending ranges
        extra.push(ascii.len() as u8);
        extra.extend(ascii);
        extra.resize(extra.len().next_multiple_of(4), 0);

        if divider != 0 {
            extra.extend(b"8BIMlsct");
            extra.extend(if divider == 3 { 4u32 } else { 12u32 }.to_be_bytes());
            extra.extend(divider.to_be_bytes());
            if divider != 3 {
                extra.extend(if pass { b"8BIMpass" } else { b"8BIMnorm" });
            }
        }
        extra.extend(b"8BIMlyid");
        extra.extend(4u32.to_be_bytes());
        extra.extend((sequence as u32 + 1).to_be_bytes());
        let name: Vec<u16> = name.encode_utf16().collect();
        let name_units =
            u32::try_from(name.len()).map_err(|_| io::Error::other("PSD 图层名称过长"))?;
        let raw_luni_len = name_units
            .checked_mul(2)
            .and_then(|v| v.checked_add(4))
            .ok_or_else(|| io::Error::other("PSD 图层名称长度溢出"))?;
        let luni_len = raw_luni_len.next_multiple_of(4);
        extra.extend(b"8BIMluni");
        extra.extend(luni_len.to_be_bytes());
        extra.extend(name_units.to_be_bytes());
        for unit in name {
            extra.extend(unit.to_be_bytes());
        }
        extra.resize(extra.len() + (luni_len - raw_luni_len) as usize, 0);
        let extra_len =
            u32::try_from(extra.len()).map_err(|_| io::Error::other("PSD 图层附加字段过长"))?;
        records.extend(extra_len.to_be_bytes());
        records.extend(extra);

        encoded_layers.push(channels);
    }

    let size_u64 = 2u64
        .checked_add(records.len() as u64)
        .and_then(|v| v.checked_add(channel_bytes_total))
        .ok_or_else(|| io::Error::other("PSD 图层段大小溢出"))?;
    let padded_size = size_u64.next_multiple_of(2);
    if padded_size > MAX_PSD_SECTION_BYTES {
        return Err(io::Error::other("PSD 图层数据超过格式限制（2 GB）"));
    }
    let size =
        u32::try_from(padded_size).map_err(|_| io::Error::other("PSD 图层数据超过格式限制"))?;
    let section_len = size
        .checked_add(8)
        .ok_or_else(|| io::Error::other("PSD 图层段头长度溢出"))?;

    // A PSD with a negative layer count carries a white-matted merged preview.
    // Only its preview uses this convention. Pixel layers retain straight RGBA.
    let mut merged = document.composite();
    for pixel in merged.pixels_mut() {
        let alpha = u32::from(pixel[3]);
        for rgb in &mut pixel.0[..3] {
            *rgb = ((u32::from(*rgb) * alpha + 255 * (255 - alpha) + 127) / 255) as u8;
        }
    }
    let merged_channels = encode_rgba_channels(&merged)?;

    let pending = tempfile::Builder::new()
        .prefix("pygmalion-")
        .suffix(".psd")
        .tempfile_in(folder)?;
    let mut out = BufWriter::new(pending.as_file());
    out.write_all(b"8BPS\0\x01\0\0\0\0\0\0\0\x04")?;
    out.write_all(&height.to_be_bytes())?;
    out.write_all(&width.to_be_bytes())?;
    out.write_all(&[0, 8, 0, 3])?; // 8-bit RGB
    out.write_all(&0u32.to_be_bytes())?; // empty RGB Color Mode Data
    out.write_all(&(IMAGE_RESOURCES.len() as u32).to_be_bytes())?;
    out.write_all(IMAGE_RESOURCES)?;
    out.write_all(&section_len.to_be_bytes())?;
    out.write_all(&size.to_be_bytes())?;
    out.write_all(&(-(count as i16)).to_be_bytes())?;
    out.write_all(&records)?;
    for channels in &encoded_layers {
        if let Some(channels) = channels {
            for ch in channels {
                ch.write_to(&mut out)?;
            }
        } else {
            out.write_all(&[0; 8])?; // Four empty channels with raw compression.
        }
    }
    if padded_size > size_u64 {
        out.write_all(&[0])?;
    }
    out.write_all(&[0; 4])?; // Global layer mask info length = 0

    // Merged composite preview (compression = 1, shared row-length table across all 4 channels).
    out.write_all(&1u16.to_be_bytes())?;
    for ch in &merged_channels {
        for &len in &ch.row_lengths {
            out.write_all(&len.to_be_bytes())?;
        }
    }
    for ch in &merged_channels {
        out.write_all(&ch.data)?;
    }

    out.flush()?;
    drop(out);
    let (_, path) = pending.keep()?;
    Ok(path)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn packbits_decode_row(encoded: &[u8], expected_len: usize) -> Vec<u8> {
        let mut out = Vec::with_capacity(expected_len);
        let mut i = 0;
        while i < encoded.len() {
            let n = encoded[i] as i8;
            i += 1;
            if n >= 0 {
                let count = n as usize + 1;
                out.extend_from_slice(&encoded[i..i + count]);
                i += count;
            } else if n > -128 {
                let count = (1 - n as i16) as usize;
                let byte = encoded[i];
                i += 1;
                out.extend(std::iter::repeat_n(byte, count));
            }
        }
        assert_eq!(out.len(), expected_len);
        out
    }

    #[test]
    fn packbits_roundtrips_repeats_literals_and_mixed_rows() {
        let samples: Vec<Vec<u8>> = vec![
            vec![0; 300],
            (0..=255).collect(),
            vec![7, 7, 7, 7, 1, 2, 3, 9, 9, 9, 4, 5, 5, 6],
            vec![42],
            vec![],
        ];
        for sample in samples {
            let mut enc = Vec::new();
            packbits_encode_row(&sample, &mut enc);
            assert_eq!(packbits_decode_row(&enc, sample.len()), sample);
        }
        let mut zeros = Vec::new();
        packbits_encode_row(&vec![0u8; 256], &mut zeros);
        assert_eq!(zeros.len(), 4); // 2 repeat packets of 128 bytes
    }

    #[test]
    fn exported_psd_has_resolution_resource_with_exact_section_boundaries() {
        let input = tempfile::tempdir().unwrap();
        let output = tempfile::tempdir().unwrap();
        for (name, color) in [("01.png", [40, 80, 120, 255]), ("02.png", [220, 90, 70, 93])] {
            RgbaImage::from_pixel(4, 3, image::Rgba(color))
                .save(input.path().join(name)).unwrap();
        }
        let document = Segmentation::import_png_folder(input.path()).unwrap();
        let path = export(&document, output.path()).unwrap();
        let bytes = std::fs::read(&path).unwrap();
        let u32_at = |at: usize| u32::from_be_bytes(bytes[at..at + 4].try_into().unwrap()) as usize;
        assert_eq!(&bytes[..6], b"8BPS\0\x01");
        assert_eq!(u32_at(26), 0); // RGB Color Mode Data is empty.
        let resource_len = u32_at(30);
        assert_eq!(resource_len, 28);
        assert_eq!(&bytes[34..38], b"8BIM");
        assert_eq!(u16::from_be_bytes(bytes[38..40].try_into().unwrap()), 1005);
        assert_eq!(&bytes[40..42], &[0, 0]); // even-padded empty Pascal name
        assert_eq!(u32_at(42), 16);
        assert_eq!(u32_at(46), 72 << 16);
        assert_eq!(&bytes[50..54], &[0, 1, 0, 1]);
        assert_eq!(u32_at(54), 72 << 16);
        assert_eq!(&bytes[58..62], &[0, 1, 0, 1]);
        let layer_section = 34 + resource_len;
        let layer_section_len = u32_at(layer_section);
        let layer_info_len = u32_at(layer_section + 4);
        assert_eq!(layer_section_len, layer_info_len + 8);
        assert_eq!(i16::from_be_bytes(bytes[layer_section + 8..layer_section + 10]
            .try_into().unwrap()), -2);
        let global_mask = layer_section + 8 + layer_info_len;
        assert_eq!(u32_at(global_mask), 0);
        let composite = layer_section + 4 + layer_section_len;
        assert_eq!(composite, global_mask + 4);
        assert_eq!(&bytes[composite..composite + 2], &[0, 1]);
        let reopened = Segmentation::import_psd(&path).unwrap();
        for i in 0..document.layers.len() {
            assert_eq!(reopened.layer_image(i), document.layer_image(i));
        }
    }

    #[test]
    fn rle_psd_roundtrips_unicode_names_opacity_and_visibility() {
        let input = tempfile::tempdir().expect("temp input");
        let output = tempfile::tempdir().expect("temp output");
        let mut img_a = RgbaImage::from_pixel(64, 32, image::Rgba([0, 0, 0, 0]));
        for x in 10..24 {
            img_a.put_pixel(x, 8, image::Rgba([244, 136, 173, 255]));
        }
        let mut img_b = RgbaImage::from_pixel(64, 32, image::Rgba([0, 0, 0, 0]));
        for x in 30..45 {
            img_b.put_pixel(x, 12, image::Rgba([81, 62, 132, 200]));
        }
        img_a.save(input.path().join("01.png")).expect("save a");
        img_b.save(input.path().join("02.png")).expect("save b");
        let mut doc = Segmentation::import_png_folder(input.path()).expect("import pngs");
        doc.layers[0].name = "后发_HairBack".into();
        doc.layers[0].visible = false;
        doc.layers[1].name = "前发_HairFront".into();
        doc.layers[1].opacity = 180;

        let psd_path = export(&doc, output.path()).expect("export rle psd");
        let bytes = std::fs::read(&psd_path).expect("read psd");
        // Significantly smaller than raw 2 layers + composite (3 * 64 * 32 * 4 = 24,576 B)
        assert!(
            bytes.len() < 4096,
            "expected RLE compression, got {} bytes",
            bytes.len()
        );

        let reopened = Segmentation::import_psd(&psd_path).expect("reimport psd");
        assert_eq!(reopened.layers.len(), 2);
        assert_eq!(reopened.layers[0].name, "后发_HairBack");
        assert!(!reopened.layers[0].visible);
        assert_eq!(reopened.layers[1].name, "前发_HairFront");
        assert_eq!(reopened.layers[1].opacity, 180);
        assert_eq!(reopened.layer_image(0), img_a);
        assert_eq!(reopened.layer_image(1), img_b);
    }

    #[test]
    fn grouped_psd_preserves_nested_group_flags_and_draw_order() {
        let input = tempfile::tempdir().expect("temp input");
        let output = tempfile::tempdir().expect("temp output");
        for (name, color) in [
            ("01_bottom.png", [20, 80, 160, 255]),
            ("02_top.png", [220, 30, 90, 128]),
        ] {
            RgbaImage::from_pixel(24, 16, image::Rgba(color))
                .save(input.path().join(name))
                .expect("save layer");
        }
        let mut doc = Segmentation::import_png_folder(input.path()).expect("import pngs");
        let shared = LayerGroup {
            id: 41,
            name: "头".into(),
            visible: true,
            opacity: 173,
            expanded: true,
            pass_through: false,
        };
        let hidden = LayerGroup {
            id: 42,
            name: "隐藏".into(),
            visible: false,
            opacity: 255,
            expanded: false,
            pass_through: true,
        };
        doc.layers[0].groups = vec![shared.clone()];
        let nested = LayerGroup {
            name: "测试组".into(),
            ..shared.clone()
        };
        doc.layers[1].groups = vec![shared.clone(), nested, hidden.clone()];
        let path = export(&doc, output.path()).expect("export grouped PSD");
        let reopened = Segmentation::import_psd(&path).expect("import grouped PSD");
        assert_eq!(reopened.layers.len(), 2);
        assert_eq!(reopened.layers[0].name, doc.layers[0].name);
        assert_eq!(reopened.layers[1].name, doc.layers[1].name);
        assert_eq!(reopened.layers[0].groups[0].name, "头");
        assert_eq!(reopened.layers[0].groups[0].opacity, 173);
        assert_eq!(reopened.layers[1].groups[1].name, "测试组");
        assert_eq!(reopened.layers[1].groups[2].name, "隐藏");
        assert!(!reopened.layers[1].groups[2].visible);
        assert!(!reopened.layers[1].groups[2].expanded);
        assert_eq!(reopened.layer_image(0), doc.layer_image(0));
        assert_eq!(reopened.layer_image(1), doc.layer_image(1));
    }

    #[test]
    fn resource_metadata_keeps_offcanvas_rgba_unicode_and_groups_lossless() {
        let input = tempfile::tempdir().unwrap();
        let output = tempfile::tempdir().unwrap();
        let original = RgbaImage::from_fn(7, 5, |x, y| image::Rgba([
            (x * 31) as u8, (y * 43) as u8, 17, ((x + y) * 23) as u8,
        ]));
        let mut clipped = RgbaImage::new(4, 3);
        image::imageops::replace(&mut clipped, &original, -2, -1);
        clipped.save(input.path().join("01.png")).unwrap();
        std::fs::create_dir(input.path().join("offcanvas")).unwrap();
        original.save(input.path().join("offcanvas/01.png")).unwrap();
        RgbaImage::from_pixel(4, 3, image::Rgba([100, 120, 140, 91]))
            .save(input.path().join("02.png")).unwrap();
        let manifest = input.path().join("layers.json");
        std::fs::write(&manifest, serde_json::json!({
            "model":"offcanvas fixture","canvas":[4,3],"layers":[
                {"id":"outside","name":"画布外_后发🦊","file":"01.png",
                 "group_path":"头部/后发","psd_bounds":[-2,-1,7,5],
                 "visible":false,"opacity":173},
                {"id":"inside","name":"前景","file":"02.png"}
            ]
        }).to_string()).unwrap();
        let source = Segmentation::reopen(&manifest).unwrap();
        let first = export(&source, output.path()).unwrap();
        let reopened = Segmentation::import_psd(&first).unwrap();
        let second = export(&reopened, output.path()).unwrap();
        let again = Segmentation::import_psd(&second).unwrap();
        for document in [&source, &reopened, &again] {
            assert_eq!(document.layers.len(), 2);
            assert_eq!(document.layers[0].name, "画布外_后发🦊");
            assert_eq!(document.layers[0].group_path(), "头部/后发");
            assert!(!document.layers[0].visible);
            assert_eq!(document.layers[0].opacity, 173);
            assert_eq!(document.layers[1].name, "前景");
            let (origin, pixels) = document.psd_region(0);
            assert_eq!(origin, [-2, -1]);
            assert_eq!(pixels.as_ref(), &original);
            assert_eq!(document.layer_image(0), clipped);
            assert_eq!(document.layer_image(1), source.layer_image(1));
        }
        for path in [first, second] {
            let bytes = std::fs::read(path).unwrap();
            assert_eq!(&bytes[30..34], &28u32.to_be_bytes());
            assert_eq!(&bytes[34..38], b"8BIM");
        }
    }
}
