//! Native PSD v1 reader for 8-bit raster artwork. Keep channel rectangles local:
//! clipping a full-canvas raster first would lose the part outside the canvas.
use super::{LayerGroup, MAX_GROUP_DEPTH, MAX_SIDE, RgbaImage, check_rect, validate_groups};
use std::io::{Error, Read, Result};

pub(crate) struct PixelLayer {
    pub name: String,
    pub groups: Vec<LayerGroup>,
    pub origin: [i32; 2],
    pub image: RgbaImage,
    pub visible: bool,
    pub opacity: u8,
    pub blend_key: [u8; 4],
    pub clipping_mask: bool,
}

struct Input<'a>(&'a [u8]);

impl<'a> Input<'a> {
    fn take(&mut self, n: usize) -> Result<&'a [u8]> {
        let (data, rest) = self
            .0
            .split_at_checked(n)
            .ok_or_else(|| Error::other("PSD 数据截断或段长度无效"))?;
        self.0 = rest;
        Ok(data)
    }

    fn u8(&mut self) -> Result<u8> {
        Ok(self.take(1)?[0])
    }

    fn u16(&mut self) -> Result<u16> {
        Ok(u16::from_be_bytes(self.take(2)?.try_into().unwrap()))
    }

    fn u32(&mut self) -> Result<u32> {
        Ok(u32::from_be_bytes(self.take(4)?.try_into().unwrap()))
    }

    fn block(&mut self) -> Result<Input<'a>> {
        let n = self.u32()? as usize;
        Ok(Input(self.take(n)?))
    }
}

struct Descriptor {
    bounds: [i32; 4],
    name: String,
    channels: Vec<(i16, usize)>,
    visible: bool,
    opacity: u8,
    divider: u32,
    pass_through: bool,
    blend_key: [u8; 4],
    clipping_mask: bool,
}

fn descriptor(input: &mut Input, width: u32, height: u32) -> Result<Descriptor> {
    let (top, left) = (input.u32()? as i32, input.u32()? as i32);
    let (bottom, right) = (input.u32()? as i32, input.u32()? as i32);
    let bounds = [
        left,
        top,
        right.saturating_sub(left),
        bottom.saturating_sub(top),
    ];
    check_rect(bounds, width, height)?;
    let count = input.u16()?;
    if count > 16 {
        return Err(Error::other("PSD 图层通道数超过限制"));
    }
    let mut channels = Vec::new();
    for _ in 0..count {
        let id = input.u16()? as i16;
        let size = input.u32()? as usize;
        if size < 2 || channels.iter().any(|&(other, _)| other == id) {
            return Err(Error::other("PSD 通道重复或长度无效"));
        }
        if id < -1 {
            return Err(Error::other("含蒙版的 PSD 请使用复杂 PSD 导入或先应用蒙版"));
        }
        channels.push((id, size));
    }
    if input.take(4)? != b"8BIM" {
        return Err(Error::other("PSD 图层记录签名无效"));
    }
    let mut mode = input.take(4)?;
    let opacity = input.u8()?;
    let clipped = input.u8()? != 0;
    let visible = input.u8()? & 2 == 0;
    input.u8()?;
    let mut extra = input.block()?;
    extra.block()?; // mask metadata
    extra.block()?; // blending ranges
    let n = usize::from(extra.u8()?);
    let mut name =
        String::from_utf8_lossy(extra.take((n + 1).next_multiple_of(4) - 1)?[..n].as_ref())
            .into_owned();
    let mut divider = 0;
    while extra.0.len() >= 12 {
        if !matches!(extra.take(4)?, b"8BIM" | b"8B64") {
            return Err(Error::other("PSD 图层附加记录签名无效"));
        }
        let key = extra.take(4)?;
        let mut body = extra.block()?;
        match key {
            b"luni" => {
                let units = body.u32()? as usize;
                if units > 4096 {
                    return Err(Error::other("PSD 图层名过长"));
                }
                let units: Vec<u16> = body
                    .take(units * 2)?
                    .chunks_exact(2)
                    .map(|u| u16::from_be_bytes([u[0], u[1]]))
                    .collect();
                name = String::from_utf16(&units)
                    .map_err(|_| Error::other("PSD 图层名不是有效的 UTF-16"))?;
            }
            b"lsct" | b"lsdk" => {
                divider = body.u32()?;
                if divider > 3 {
                    return Err(Error::other("PSD 分组类型无效"));
                }
                if body.0.len() >= 8 && body.take(4)? == b"8BIM" {
                    mode = body.take(4)?;
                }
            }
            b"vmsk" | b"vsms" | b"TySh" | b"lfx2" | b"lrFX" | b"SoLd" | b"SoLE" => {
                return Err(Error::other(
                    "含矢量蒙版、文字、效果或智能对象的 PSD 请先栅格化，或使用复杂 PSD 导入",
                ));
            }
            _ => {}
        }
    }
    let blend_key: [u8; 4] = match (divider, mode) {
        (0, b"norm") => *b"norm",
        (0, b"mul ") => *b"mul ",
        (0, b"scrn") => *b"scrn",
        (0, b"over") => *b"over",
        (0, b"lddg") => *b"lddg",
        (_, b"norm") => *b"norm",
        (d, b"pass") if d != 0 => *b"pass",
        _ => {
            return Err(Error::other(
                "含不支持混合模式的 PSD 请先栅格化对应图层或使用兼容导入",
            ))
        }
    };
    name.truncate(name.trim_end_matches('\0').len());
    if name.contains('\0') || name.len() > 4096 {
        return Err(Error::other("PSD 图层名含空字符或过长"));
    }
    Ok(Descriptor {
        bounds,
        name,
        channels,
        visible,
        opacity,
        divider,
        pass_through: mode == b"pass",
        blend_key,
        clipping_mask: divider == 0 && clipped,
    })
}

fn packbits(row: &mut Input, output: &mut Vec<u8>, width: usize) -> Result<()> {
    let end = output.len() + width;
    while !row.0.is_empty() {
        let control = row.u8()? as i8;
        match control {
            0..=127 => output.extend_from_slice(row.take(control as usize + 1)?),
            -128 => (),
            _ => output.resize(output.len() + (1 - i16::from(control)) as usize, row.u8()?),
        }
        if output.len() > end {
            return Err(Error::other("PSD RLE 行超出图层宽度"));
        }
    }
    if output.len() != end {
        return Err(Error::other("PSD RLE 行数据不足"));
    }
    Ok(())
}

fn decode(bytes: &[u8], width: usize, rows: usize) -> Result<Vec<u8>> {
    let mut input = Input(bytes);
    let method = input.u16()?;
    let expected = width * rows;
    let mut output = Vec::with_capacity(expected);
    match method {
        0 => output.extend_from_slice(input.take(expected)?),
        1 => {
            let mut lengths = Input(input.take(rows * 2)?);
            for _ in 0..rows {
                let mut row = Input(input.take(lengths.u16()? as usize)?);
                packbits(&mut row, &mut output, width)?;
            }
        }
        2 | 3 => {
            let mut zip = flate2::bufread::ZlibDecoder::new(&mut input.0);
            zip.by_ref()
                .take(expected as u64 + 1)
                .read_to_end(&mut output)?;
            if method == 3 && width > 0 {
                for row in output.chunks_exact_mut(width) {
                    for x in 1..width {
                        row[x] = row[x].wrapping_add(row[x - 1]);
                    }
                }
            }
        }
        _ => return Err(Error::other("无法识别 PSD 通道压缩方式")),
    }
    if output.len() != expected || !input.0.is_empty() {
        return Err(Error::other("PSD 通道长度与图层尺寸不符"));
    }
    Ok(output)
}

fn decode_layer(input: &mut Input, desc: &Descriptor, gray: bool) -> Result<RgbaImage> {
    let [_, _, w, h] = desc.bounds;
    let mut rgba = RgbaImage::from_pixel(w as u32, h as u32, image::Rgba([0, 0, 0, 255]));
    let mut present = 0;
    for &(id, size) in &desc.channels {
        let plane = decode(input.take(size)?, w as usize, h as usize)?;
        let index = match id {
            -1 => 3,
            0..=2 if !gray || id == 0 => id as usize,
            _ => return Err(Error::other("PSD 图层颜色通道超出预期")),
        };
        present |= 1 << index;
        for (pixel, sample) in rgba.pixels_mut().zip(plane) {
            if gray && id == 0 {
                pixel.0[..3].fill(sample);
            } else {
                pixel[index] = sample;
            }
        }
    }
    if w != 0 && h != 0 && (present & 7) != (if gray { 1 } else { 7 }) {
        return Err(Error::other("PSD 图层缺少颜色通道"));
    }
    Ok(rgba)
}

pub(crate) fn read(bytes: &[u8], budget: u64) -> Result<(u32, u32, Vec<PixelLayer>)> {
    let mut input = Input(bytes);
    if input.take(4)? != b"8BPS" || input.u16()? != 1 {
        return Err(Error::other("仅支持标准 PSD v1 文件"));
    }
    input.take(6)?;
    let channels = input.u16()?;
    let (height, width) = (input.u32()?, input.u32()?);
    let (depth, mode) = (input.u16()?, input.u16()?);
    let gray = mode == 1;
    if depth != 8
        || !(mode == 3 && (3..=4).contains(&channels) || gray && (1..=2).contains(&channels))
    {
        return Err(Error::other(
            "请转换为 8 位 RGB 或灰度 PSD，移除额外专色通道",
        ));
    }
    if !(1..=MAX_SIDE as u32).contains(&width) || !(1..=MAX_SIDE as u32).contains(&height) {
        return Err(Error::other("PSD 画布尺寸不在 1 至 8192 像素范围"));
    }
    input.block()?; // color mode data
    input.block()?; // resources
    let mut section = input.block()?;
    if section.0.len() < 6 {
        return Err(Error::other("PSD 缺少可编辑的图层"));
    }
    let mut info = section.block()?;
    let count = (info.u16()? as i16).unsigned_abs() as usize;
    if count == 0 || count > 128 * (1 + MAX_GROUP_DEPTH * 2) {
        return Err(Error::other("PSD 图层或分组数量不在支持范围"));
    }
    let canvas_bytes = u64::from(width) * u64::from(height) * 4;
    let mut allocated = canvas_bytes;
    let mut pixels = 0;
    let mut records = Vec::with_capacity(count);
    for _ in 0..count {
        let desc = descriptor(&mut info, width, height)?;
        if desc.divider == 0 {
            pixels += 1;
            allocated += desc.bounds[2] as u64 * desc.bounds[3] as u64 * 4;
            if pixels > 128 || allocated > budget || (pixels + 1) * canvas_bytes > budget {
                return Err(Error::other("PSD 像素图层超过 128 层或工作台内存预算"));
            }
        }
        records.push(desc);
    }
    if pixels == 0 {
        return Err(Error::other("PSD 缺少像素图层"));
    }
    // The merged image is independent. Validate its length and compression,
    // but never use it to fabricate missing layer pixels or group metadata.
    decode(input.0, width as usize, height as usize * channels as usize)?;
    let mut data = Vec::with_capacity(count);
    for desc in records {
        let image = if desc.divider == 0 {
            Some(decode_layer(&mut info, &desc, gray)?)
        } else {
            for &(_, size) in &desc.channels {
                info.take(size)?;
            }
            None
        };
        data.push((desc, image));
    }
    if info.0.len() > 3 || info.0.iter().any(|&v| v != 0) {
        return Err(Error::other("PSD 图层段存在未解析内容"));
    }
    // Reverse file order while resolving ancestry: the named folder occurs
    // after its contents, whereas the leading divider has no folder metadata.
    let mut groups = Vec::new();
    let mut layers = Vec::with_capacity(pixels as usize);
    for (idx, (desc, image)) in data.into_iter().enumerate().rev() {
        match desc.divider {
            1 | 2 => {
                groups.push(LayerGroup {
                    id: idx as u32 + 1,
                    name: desc.name,
                    visible: desc.visible,
                    opacity: desc.opacity,
                    expanded: desc.divider == 1,
                    pass_through: desc.pass_through,
                });
                validate_groups(&groups, width, height)?;
            }
            3 => {
                groups
                    .pop()
                    .ok_or_else(|| Error::other("PSD 分组缺少文件夹记录"))?;
            }
            _ => layers.push(PixelLayer {
                name: desc.name,
                origin: [desc.bounds[0], desc.bounds[1]],
                image: image.expect("pixel record decoded above"),
                groups: groups.clone(),
                visible: desc.visible,
                opacity: desc.opacity,
                blend_key: desc.blend_key,
                clipping_mask: desc.clipping_mask,
            }),
        }
    }
    if !groups.is_empty() {
        return Err(Error::other("PSD 分组缺少边界记录"));
    }
    layers.reverse();
    Ok((width, height, layers))
}
