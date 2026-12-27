import { Container, Mesh, MeshMaterial, Program, RenderTexture, Sprite } from 'pixi.js';
import type { Application, MeshGeometry } from 'pixi.js';
import type { BindingsMesh } from './live2d-bindings';

interface MaskSource {
  id: string;
  mesh: Mesh;
  geometry: MeshGeometry;
  positions: Float32Array;
}

interface MaskGroup {
  sources: MaskSource[];
  container: Container;
  copies: Mesh[];
  texture: RenderTexture;
  sprite: Sprite;
}

const vertex = `
attribute vec2 aVertexPosition;
attribute vec2 aTextureCoord;
uniform mat3 projectionMatrix;
uniform mat3 translationMatrix;
uniform mat3 uTextureMatrix;
varying vec2 vTextureCoord;
void main() {
  gl_Position = vec4((projectionMatrix * translationMatrix * vec3(aVertexPosition, 1.0)).xy, 0.0, 1.0);
  vTextureCoord = (uTextureMatrix * vec3(aTextureCoord, 1.0)).xy;
}`;
const fragment = `
varying vec2 vTextureCoord;
uniform sampler2D uSampler;
uniform vec4 uColor;
void main() {
  float a = texture2D(uSampler, vTextureCoord).a * uColor.a;
  gl_FragColor = vec4(a, a, a, a);
}`;

/** Shared, bounded alpha targets follow the evaluated source geometry. */
export class MeshClipping {
  private groups: MaskGroup[] = [];
  private targets: Mesh[] = [];

  constructor(root: Container, meshes: MaskSource[], specs: BindingsMesh[]) {
    const byId = new Map(meshes.map(mesh => [mesh.id, mesh]));
    const groups = new Map<string, MaskGroup>();
    try {
      for (const spec of specs) {
        if (!spec.masks?.length) continue;
        const target = byId.get(spec.id);
        if (!target) throw Error(`裁剪目标不存在 ${spec.id}`);
        const ids = [...new Set(spec.masks)].sort();
        if (ids.includes(spec.id)) throw Error(`裁剪来源包含自身 ${spec.id}`);
        const key = JSON.stringify(ids);
        let group = groups.get(key);
        if (!group) {
          const sources = ids.map(id => {
            const source = byId.get(id);
            if (!source) throw Error(`裁剪来源不存在 ${id}`);
            return source;
          });
          const container = new Container();
          const copies = sources.map(source => {
            const material = new MeshMaterial((source.mesh.material as MeshMaterial).texture,
              { program: Program.from(vertex, fragment) });
            const copy = new Mesh(source.geometry, material);
            container.addChild(copy);
            return copy;
          });
          const texture = RenderTexture.create({ width: 512, height: 512, resolution: 1 });
          const sprite = new Sprite(texture);
          root.addChild(sprite);
          group = { sources, copies, container, texture, sprite };
          groups.set(key, group);
          this.groups.push(group);
        }
        target.mesh.mask = group.sprite;
        this.targets.push(target.mesh);
      }
    } catch (error) {
      this.destroy();
      throw error;
    }
  }

  update(renderer: Application['renderer'], centerX: number, centerY: number, fit: number): void {
    for (const group of this.groups) {
      let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
      for (const source of group.sources) {
        for (let i = 0; i < source.positions.length; i += 2) {
          minX = Math.min(minX, source.positions[i]);
          minY = Math.min(minY, source.positions[i + 1]);
          maxX = Math.max(maxX, source.positions[i]);
          maxY = Math.max(maxY, source.positions[i + 1]);
        }
      }
      if (![minX, minY, maxX, maxY].every(Number.isFinite)) continue;
      const factor = Math.min(2, 508 / Math.max(1, maxX - minX, maxY - minY));
      minX -= 2 / factor;
      minY -= 2 / factor;
      group.copies.forEach((copy, i) => {
        copy.position.set(-minX * factor, -minY * factor);
        copy.scale.set(factor);
        copy.alpha = group.sources[i].mesh.visible ? group.sources[i].mesh.alpha : 0;
      });
      renderer.render(group.container, { renderTexture: group.texture, clear: true });
      group.sprite.position.set(centerX + minX * fit, centerY + minY * fit);
      group.sprite.scale.set(fit / factor);
    }
  }

  get count(): number { return this.groups.length; }

  destroy(): void {
    for (const target of this.targets) if (!target.destroyed) target.mask = null;
    for (const group of this.groups) {
      group.sprite.destroy({ texture: false, baseTexture: false });
      group.container.destroy({ children: true, texture: false, baseTexture: false });
      group.texture.destroy(true);
    }
    this.targets = [];
    this.groups = [];
  }
}
