use std::{
    io::{self, BufWriter, Write},
    path::{Path, PathBuf},
};

use crate::inference::Segmentation;
use image::RgbaImage;

pub fn export(document: &Segmentation, folder: &Path) -> io::Result<PathBuf> {
    let (width, height) = document.image.dimensions();
    let count = document.layers.len();
    let plane = width * height;
    let mut records = Vec::new();
    for layer in document.layers.iter().rev() {
        records.extend([0; 8]);
        records.extend(height.to_be_bytes());
        records.extend(width.to_be_bytes());
        records.extend(4u16.to_be_bytes());
        for channel in [0i16, 1, 2, -1] {
            records.extend(channel.to_be_bytes());
            records.extend((plane + 2).to_be_bytes());
        }
        records.extend(b"8BIMnorm");
        records.extend([layer.opacity, 0, if layer.visible { 0 } else { 2 }, 0]);
        let ascii: Vec<_> = layer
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
        let mut extra = vec![0; 8];
        extra.push(ascii.len() as u8);
        extra.extend(ascii);
        extra.resize(extra.len().next_multiple_of(4), 0);
        let name: Vec<_> = layer.name.encode_utf16().collect();
        let length = (4 + 2 * name.len()) as u32;
        extra.extend(b"8BIMluni");
        extra.extend(length.to_be_bytes());
        extra.extend((name.len() as u32).to_be_bytes());
        for unit in name {
            extra.extend(unit.to_be_bytes());
        }
        extra.resize(extra.len().next_multiple_of(4), 0);
        records.extend((extra.len() as u32).to_be_bytes());
        records.extend(extra);
    }

    let size = 2u64 + records.len() as u64 + count as u64 * 4 * u64::from(plane + 2);
    let size = u32::try_from(size.next_multiple_of(2))
        .ok()
        .filter(|n| *n <= 2_000_000_000)
        .ok_or_else(|| io::Error::other("PSD 图层数据超过格式限制"))?;
    let pending = tempfile::Builder::new()
        .prefix("pygmalion-")
        .suffix(".psd")
        .tempfile_in(folder)?;
    let mut out = BufWriter::new(pending.as_file());
    out.write_all(b"8BPS\0\x01\0\0\0\0\0\0\0\x04")?;
    out.write_all(&height.to_be_bytes())?;
    out.write_all(&width.to_be_bytes())?;
    out.write_all(&[0, 8, 0, 3])?;
    out.write_all(&[0; 8])?;
    out.write_all(&(size + 8).to_be_bytes())?;
    out.write_all(&size.to_be_bytes())?;
    out.write_all(&(-(count as i16)).to_be_bytes())?;
    out.write_all(&records)?;
    let merged = document.composite();
    let mut buffer = Vec::with_capacity(plane as usize);
    for index in (0..count).rev() {
        let layer = document.layer_image(index);
        for channel in 0..4 {
            out.write_all(&[0, 0])?;
            write_plane(&mut out, &layer, channel, &mut buffer)?;
        }
    }
    out.write_all(&[0; 4])?;
    out.write_all(&[0, 0])?;
    for channel in 0..4 {
        write_plane(&mut out, &merged, channel, &mut buffer)?;
    }
    out.flush()?;
    drop(out);
    let (_, path) = pending.keep()?;
    Ok(path)
}

fn write_plane(
    out: &mut impl Write,
    image: &RgbaImage,
    channel: usize,
    buffer: &mut Vec<u8>,
) -> io::Result<()> {
    buffer.clear();
    buffer.extend(image.pixels().map(|pixel| pixel[channel]));
    out.write_all(buffer)
}
