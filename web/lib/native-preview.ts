import { ALPHA_MODES, Sprite, Texture } from 'pixi.js';
import { apiClient } from './api-client';
import { readNativeRgba } from './native-frame';

export interface NativePreviewMetadata {
  backend: 'cubism_native'; width: number; height: number; drawable_count: number;
  parameters: Array<{ id: string; min: number; max: number; default: number }>;
  canvas: number[]; max_frame_rate: number; mesh_editing: false;
  pixel_formats?: string[];
}
interface NativeSession { id: string; metadata: NativePreviewMetadata }

/** Local Core frames retain the model's native masks and deformation behavior. */
export class NativePreview {
  private controller = new AbortController();
  private session: NativeSession | null = null;
  private pending = false;
  private closed = false;
  private failed = false;
  private lastRequest = 0;
  private frameClock = performance.now();
  private frameCount = 0;
  private measuredFps = 0;
  private pixels: ImageData | null = null;
  private rgba: Uint8Array | null = null;
  private pixelFormat = 'png';
  private surface = document.createElement('canvas');
  private context = this.surface.getContext('2d', { willReadFrequently: true })!;
  readonly sprite = new Sprite(Texture.EMPTY);

  constructor(private modelUrl: string, private reportError: (message: string) => void) {
    this.sprite.anchor.set(.5);
  }

  get metadata(): NativePreviewMetadata | null { return this.session?.metadata || null; }
  get fps(): number { return this.measuredFps; }

  private endpoint(id = this.session?.id || ''): string {
    return `${apiClient.baseURL}/api/cubism-preview/sessions${id ? '/' + encodeURIComponent(id) : ''}`;
  }

  private async startSession(): Promise<void> {
    const response = await fetch(this.endpoint(''), {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ model_url: this.modelUrl, width: 512, height: 768 }),
      signal: AbortSignal.any([this.controller.signal, AbortSignal.timeout(40000)]),
    });
    const body = await response.json();
    if (!response.ok || !body.success) throw Error(body.error || '本机 Cubism 预览启动失败');
    this.session = body.data;
    if (this.closed) { this.releaseSession(); return; }
    const metadata = this.session!.metadata;
    if (metadata.backend !== 'cubism_native' || !Number.isInteger(metadata.width) || !Number.isInteger(metadata.height)
        || metadata.width < 128 || metadata.height < 128 || metadata.width > 1024 || metadata.height > 1024
        || metadata.width * metadata.height > 1048576) throw Error('原生渲染器返回了无效模型信息');
    const pixelFormat = typeof DecompressionStream !== 'undefined' && metadata.pixel_formats?.includes('rgba_premultiplied_deflate') ? 'rgba_premultiplied_deflate' : 'png';
    const resized = this.surface.width !== metadata.width || this.surface.height !== metadata.height;
    const recreate = resized || this.pixelFormat !== pixelFormat || this.sprite.texture === Texture.EMPTY;
    this.pixelFormat = pixelFormat;
    if (resized) {
      this.surface.width = metadata.width; this.surface.height = metadata.height;
    }
    if (recreate) {
      const previous = this.sprite.texture;
      this.rgba = null; this.pixels = null;
      if (this.pixelFormat === 'rgba_premultiplied_deflate') {
        this.rgba = new Uint8Array(metadata.width * metadata.height * 4);
        this.sprite.texture = Texture.fromBuffer(this.rgba, metadata.width, metadata.height, { alphaMode: ALPHA_MODES.PMA });
      } else this.sprite.texture = Texture.from(this.surface);
      if (previous !== Texture.EMPTY && previous !== this.sprite.texture) previous.destroy(true);
    }
  }

  async open(): Promise<NativePreviewMetadata> {
    await this.startSession();
    if (this.closed || !this.metadata) throw Error('模型加载已取消');
    this.frameClock = performance.now();
    const defaults = Object.fromEntries(this.metadata.parameters.map(parameter => [parameter.id, parameter.default]));
    await this.render(defaults, true);
    return this.metadata;
  }

  request(parameters: Record<string, number>): void {
    if (this.closed || this.failed || this.pending || performance.now() - this.lastRequest < 1000 / 30) return;
    this.pending = true;
    this.lastRequest = performance.now();
    void this.render(parameters, true).catch(error => {
      if (!this.closed) { this.failed = true; this.reportError(error instanceof Error ? error.message : String(error)); }
    }).finally(() => { this.pending = false; });
  }

  private async render(parameters: Record<string, number>, reconnect: boolean): Promise<void> {
    if (this.closed || !this.session) return;
    const response = await fetch(this.endpoint() + '/frame', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ parameters, pixel_format:this.pixelFormat }), cache: 'no-store',
      signal: AbortSignal.any([this.controller.signal, AbortSignal.timeout(15000)]),
    });
    if (response.status === 410 && reconnect) { await this.startSession(); return this.render(parameters, false); }
    if (!response.ok) {
      const body = await response.json();
      throw Error(body.error || '本机 Cubism 预览帧读取失败');
    }
    if (response.headers.get('X-Cubism-Renderer') !== 'cubism_native') throw Error('预览帧缺少原生渲染器标识');
    if (this.pixelFormat === 'rgba_premultiplied_deflate') {
      if (response.headers.get('X-Cubism-Pixel-Format') !== this.pixelFormat || !this.rgba) throw Error('原生像素格式不匹配');
      const pixels = await readNativeRgba(response.body, this.surface.width, this.surface.height);
      if (this.closed) return;
      this.rgba.set(pixels); this.sprite.texture.baseTexture.update(); this.countFrame();
      return;
    }
    const bitmap = await createImageBitmap(await response.blob());
    try {
      if (this.closed) return;
      if (bitmap.width !== this.surface.width || bitmap.height !== this.surface.height) throw Error('原生预览图像尺寸不匹配');
      this.context.clearRect(0, 0, this.surface.width, this.surface.height);
      this.context.drawImage(bitmap, 0, 0);
      this.pixels = null;
      this.sprite.texture.baseTexture.update();
      this.countFrame();
    } finally { bitmap.close(); }
  }

  private countFrame(): void {
    this.frameCount++;
    const now = performance.now();
    if (now - this.frameClock >= 1000) {
      this.measuredFps = this.frameCount * 1000 / (now - this.frameClock);
      this.frameCount = 0; this.frameClock = now;
    }
  }

  resize(width: number, height: number): void {
    this.sprite.position.set(width / 2, height / 2);
    this.sprite.scale.set(Math.min(width / this.surface.width, height / this.surface.height));
  }

  hit(x: number, y: number): boolean {
    const local = this.sprite.toLocal({ x, y });
    const sx = Math.floor(local.x + this.surface.width / 2), sy = Math.floor(local.y + this.surface.height / 2);
    if (sx < 0 || sy < 0 || sx >= this.surface.width || sy >= this.surface.height) return false;
    if (this.rgba) return this.rgba[(sy * this.surface.width + sx) * 4 + 3] > 12;
    this.pixels ||= this.context.getImageData(0, 0, this.surface.width, this.surface.height);
    return this.pixels.data[(sy * this.surface.width + sx) * 4 + 3] > 12;
  }

  private releaseSession(): void {
    if (!this.session) return;
    const url = this.endpoint(); this.session = null;
    void fetch(url, { method: 'DELETE', keepalive: true }).catch(() => {});
  }

  destroy(): void {
    if (this.closed) return;
    this.closed = true; this.controller.abort(); this.releaseSession();
    this.sprite.destroy({ texture: this.sprite.texture !== Texture.EMPTY, baseTexture: this.sprite.texture !== Texture.EMPTY });
    this.surface.width = this.surface.height = 1; this.pixels = null; this.rgba = null;
  }
}
