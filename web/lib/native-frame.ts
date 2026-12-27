/** Bound decompression to the session's declared RGBA dimensions. */
export async function readNativeRgba(body: ReadableStream<Uint8Array<ArrayBuffer>> | null, width: number, height: number): Promise<Uint8Array<ArrayBuffer>> {
  if (!body || !Number.isInteger(width) || !Number.isInteger(height) || width < 128 || height < 128 || width > 1024 || height > 1024 || width * height > 1048576) {
    throw Error('原生预览尺寸无效');
  }
  const pixels = new Uint8Array(width * height * 4);
  const reader = body.pipeThrough(new DecompressionStream('deflate')).getReader();
  let length = 0;
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      if (length + value.byteLength > pixels.byteLength) throw Error('原生像素数据超过会话尺寸');
      pixels.set(value, length); length += value.byteLength;
    }
    if (length !== pixels.byteLength) throw Error('原生像素数据不完整');
    return pixels;
  } catch (error) { await reader.cancel().catch(() => {}); throw error; }
  finally { reader.releaseLock(); }
}
