use std::{
    io::{self, BufWriter, Write},
    path::{Path, PathBuf},
};

use crate::inference::Segmentation;
use image::RgbaImage;

const MAX_PSD_LAYERS: usize = i16::MAX as usize;
const MAX_PSD_SECTION_BYTES: u64 = 2_000_000_000;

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
            .checked_add((self.row_lengths.len() as u64).checked_mul(2).ok_or_else(|| {
                io::Error::other("PSD 行长度表超出格式限制")
            })?)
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
    let count = document.layers.len();
    if width == 0 || height == 0 {
        return Err(io::Error::other("PSD 画布尺寸无效"));
    }
    if count > MAX_PSD_LAYERS {
        return Err(io::Error::other("PSD 图层数量超过格式上限（32767）"));
    }
    // Verify plane fits in u64 without overflow before encoding.
    let _plane = u64::from(width)
        .checked_mul(u64::from(height))
        .ok_or_else(|| io::Error::other("PSD 画布像素数溢出"))?;

    let mut records = Vec::new();
    let mut encoded_layers = Vec::with_capacity(count);
    let mut channel_bytes_total: u64 = 0;

    for (layer_idx, layer) in document.layers.iter().enumerate() {
        // PSD layer rectangles are canvas-relative. Restrict PackBits to the
        // stored art, preserving its invisible RGB and absolute registration.
        let ([left,top], layer_img) = document.layer_region(layer_idx);
        let channels = encode_rgba_channels(&layer_img)?;
        records.extend(top.to_be_bytes());
        records.extend(left.to_be_bytes());
        records.extend((top + layer_img.height()).to_be_bytes());
        records.extend((left + layer_img.width()).to_be_bytes());
        records.extend(4u16.to_be_bytes());
        for (channel_id, ch) in [0i16, 1, 2, -1].into_iter().zip(&channels) {
            let len = ch.encoded_len()?;
            let len_u32 = u32::try_from(len)
                .map_err(|_| io::Error::other("PSD 单个通道超过格式上限"))?;
            channel_bytes_total = channel_bytes_total
                .checked_add(len)
                .ok_or_else(|| io::Error::other("PSD 图层总大小溢出"))?;
            records.extend(channel_id.to_be_bytes());
            records.extend(len_u32.to_be_bytes());
        }
        records.extend(b"8BIM");
        records.extend(layer.blend_mode.psd_key());
        records.extend([
            layer.opacity,
            u8::from(layer.clipping_mask),
            if layer.visible { 0 } else { 2 },
            0,
        ]);

        let ascii: Vec<u8> = layer
            .name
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

        let name: Vec<u16> = layer.name.encode_utf16().collect();
        let name_units = u32::try_from(name.len())
            .map_err(|_| io::Error::other("PSD 图层名称过长"))?;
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
        let extra_len = u32::try_from(extra.len())
            .map_err(|_| io::Error::other("PSD 图层附加字段过长"))?;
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
    let size = u32::try_from(padded_size)
        .map_err(|_| io::Error::other("PSD 图层数据超过格式限制"))?;
    let section_len = size
        .checked_add(8)
        .ok_or_else(|| io::Error::other("PSD 图层段头长度溢出"))?;

    let merged = document.composite();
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
    out.write_all(&[0; 8])?; // empty Color Mode & Image Resources
    out.write_all(&section_len.to_be_bytes())?;
    out.write_all(&size.to_be_bytes())?;
    out.write_all(&(-(count as i16)).to_be_bytes())?;
    out.write_all(&records)?;
    for channels in &encoded_layers {
        for ch in channels {
            ch.write_to(&mut out)?;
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
        assert!(bytes.len() < 4096, "expected RLE compression, got {} bytes", bytes.len());

        let reopened = Segmentation::import_psd(&psd_path).expect("reimport psd");
        assert_eq!(reopened.layers.len(), 2);
        assert_eq!(reopened.layers[0].name, "后发_HairBack");
        assert!(!reopened.layers[0].visible);
        assert_eq!(reopened.layers[1].name, "前发_HairFront");
        assert_eq!(reopened.layers[1].opacity, 180);
        assert_eq!(reopened.layer_image(0), img_a);
        assert_eq!(reopened.layer_image(1), img_b);
    }
}
