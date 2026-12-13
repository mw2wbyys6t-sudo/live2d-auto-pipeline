export type PaintPoint = { x: number; y: number };
export type PaintTool = 'brush' | 'eraser' | 'lasso' | 'move' | 'crop';
type Frame = { pixels: ImageData; selection: PaintPoint[] };

export class PaintEditor {
  selection: PaintPoint[] = [];
  private frames: Frame[] = [];
  private index = -1;
  private start: PaintPoint | null = null;
  private previous: PaintPoint | null = null;
  private base: HTMLCanvasElement | null = null;
  private selected: HTMLCanvasElement | null = null;
  private initialSelection: PaintPoint[] = [];
  private tool: PaintTool = 'brush';
  color = '#e791ba';
  size = 12;

  canvas: HTMLCanvasElement;
  constructor(canvas: HTMLCanvasElement) { this.canvas = canvas; }
  get context() { return this.canvas.getContext('2d', { willReadFrequently: true })!; }
  get canUndo() { return this.index > 0; }
  get canRedo() { return this.index < this.frames.length - 1; }
  get dragging() { return this.start !== null; }

  load(image: CanvasImageSource, width: number, height: number) {
    this.canvas.width = width;
    this.canvas.height = height;
    this.context.drawImage(image, 0, 0);
    this.selection = [];
    this.frames = [];
    this.index = -1;
    this.snapshot();
  }

  private snapshot() {
    this.frames = this.frames.slice(0, this.index + 1);
    this.frames.push({ pixels: this.context.getImageData(0, 0, this.canvas.width, this.canvas.height), selection: this.selection.map(p => ({ ...p })) });
    const bytes = this.frames.reduce((sum, frame) => sum + frame.pixels.data.byteLength, 0);
    const limit = Math.min(30, Math.max(2, Math.floor(128 * 1024 * 1024 / this.frames[this.frames.length - 1].pixels.data.byteLength)));
    if (bytes > 128 * 1024 * 1024 || this.frames.length > limit) this.frames = this.frames.slice(-limit);
    this.index = this.frames.length - 1;
  }

  restore(direction: -1 | 1) {
    const frame = this.frames[this.index + direction];
    if (!frame || this.dragging) return;
    this.index += direction;
    this.canvas.width = frame.pixels.width;
    this.canvas.height = frame.pixels.height;
    this.context.putImageData(frame.pixels, 0, 0);
    this.selection = frame.selection.map(p => ({ ...p }));
  }

  clearSelection() {
    if (!this.selection.length) return;
    this.selection = [];
    this.snapshot();
  }

  private clip(context: CanvasRenderingContext2D, points = this.selection) {
    if (points.length < 3) return;
    context.beginPath();
    context.moveTo(points[0].x, points[0].y);
    points.slice(1).forEach(p => context.lineTo(p.x, p.y));
    context.closePath();
    context.clip();
  }

  private copy() {
    const copy = document.createElement('canvas');
    copy.width = this.canvas.width;
    copy.height = this.canvas.height;
    copy.getContext('2d')!.drawImage(this.canvas, 0, 0);
    return copy;
  }

  private stroke(from: PaintPoint, to: PaintPoint) {
    const context = this.context;
    context.save();
    this.clip(context);
    context.globalCompositeOperation = this.tool === 'eraser' ? 'destination-out' : 'source-over';
    context.strokeStyle = this.color;
    context.fillStyle = this.color;
    context.lineWidth = this.size;
    context.lineCap = 'round';
    context.lineJoin = 'round';
    context.beginPath();
    context.moveTo(from.x, from.y);
    context.lineTo(to.x, to.y);
    context.stroke();
    context.beginPath();
    context.arc(to.x, to.y, this.size / 2, 0, Math.PI * 2);
    context.fill();
    context.restore();
  }

  begin(tool: PaintTool, point: PaintPoint) {
    if (this.dragging) return;
    this.tool = tool;
    this.start = this.previous = point;
    this.initialSelection = this.selection.map(p => ({ ...p }));
    this.base = this.copy();
    if (tool === 'lasso' || tool === 'crop') this.selection = [point];
    if (tool === 'brush' || tool === 'eraser') this.stroke(point, point);
    if (tool === 'move') {
      this.selected = this.copy();
      const context = this.selected.getContext('2d')!;
      context.clearRect(0, 0, this.canvas.width, this.canvas.height);
      context.save();
      this.clip(context);
      context.drawImage(this.base, 0, 0);
      context.restore();
    }
  }

  move(point: PaintPoint) {
    if (!this.start || !this.previous) return;
    if (this.tool === 'brush' || this.tool === 'eraser') this.stroke(this.previous, point);
    if (this.tool === 'lasso') this.selection.push(point);
    if (this.tool === 'crop') {
      const start = this.start;
      this.selection = [start, { x: point.x, y: start.y }, point, { x: start.x, y: point.y }];
    }
    if (this.tool === 'move' && this.base && this.selected) {
      const context = this.context;
      const dx = Math.round(point.x - this.start.x), dy = Math.round(point.y - this.start.y);
      context.clearRect(0, 0, this.canvas.width, this.canvas.height);
      context.drawImage(this.base, 0, 0);
      context.save();
      this.clip(context, this.initialSelection);
      context.clearRect(0, 0, this.canvas.width, this.canvas.height);
      context.restore();
      context.drawImage(this.selected, dx, dy);
      this.selection = this.initialSelection.map(p => ({ x: p.x + dx, y: p.y + dy }));
    }
    this.previous = point;
  }

  end(cancel = false) {
    if (!this.start) return;
    if (cancel && this.base) {
      this.context.clearRect(0, 0, this.canvas.width, this.canvas.height);
      this.context.drawImage(this.base, 0, 0);
      this.selection = this.initialSelection;
    } else {
      if (this.selection.length < 3) this.selection = [];
      this.snapshot();
    }
    this.start = this.previous = null;
    this.base = this.selected = null;
  }

  crop() {
    if (this.selection.length < 3 || this.dragging) return;
    const x = Math.max(0, Math.floor(Math.min(...this.selection.map(p => p.x))));
    const y = Math.max(0, Math.floor(Math.min(...this.selection.map(p => p.y))));
    const right = Math.min(this.canvas.width, Math.ceil(Math.max(...this.selection.map(p => p.x))));
    const bottom = Math.min(this.canvas.height, Math.ceil(Math.max(...this.selection.map(p => p.y))));
    if (right <= x || bottom <= y) return;
    const pixels = this.context.getImageData(x, y, right - x, bottom - y);
    this.canvas.width = pixels.width;
    this.canvas.height = pixels.height;
    this.context.putImageData(pixels, 0, 0);
    this.selection = [];
    this.snapshot();
  }
}
