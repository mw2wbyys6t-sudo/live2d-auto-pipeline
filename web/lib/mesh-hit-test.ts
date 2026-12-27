export interface HitGeometry {
  positions: ArrayLike<number>;
  indices: ArrayLike<number>;
  uvs: ArrayLike<number>;
  alpha: Uint8Array | null;
  width: number;
  height: number;
  opacity: number;
}

/** Test the deformed triangles and interpolate the original texture alpha. */
export function hitGeometry(mesh: HitGeometry, x: number, y: number): boolean {
  if (!Number.isFinite(x) || !Number.isFinite(y) || mesh.opacity <= 0.04) return false;
  const { positions: p, indices: indices, uvs } = mesh;
  for (let n = indices.length - 3; n >= 0; n -= 3) {
    const a = indices[n] * 2, b = indices[n + 1] * 2, c = indices[n + 2] * 2;
    if (x < Math.min(p[a], p[b], p[c]) || x > Math.max(p[a], p[b], p[c]) ||
        y < Math.min(p[a + 1], p[b + 1], p[c + 1]) || y > Math.max(p[a + 1], p[b + 1], p[c + 1])) continue;
    const denominator = (p[b + 1] - p[c + 1]) * (p[a] - p[c]) + (p[c] - p[b]) * (p[a + 1] - p[c + 1]);
    if (Math.abs(denominator) < 1e-10) continue;
    const wa = ((p[b + 1] - p[c + 1]) * (x - p[c]) + (p[c] - p[b]) * (y - p[c + 1])) / denominator;
    const wb = ((p[c + 1] - p[a + 1]) * (x - p[c]) + (p[a] - p[c]) * (y - p[c + 1])) / denominator;
    const wc = 1 - wa - wb;
    if (wa < -1e-6 || wb < -1e-6 || wc < -1e-6) continue;
    // A missing readable texture is treated conservatively so users can
    // always regain interaction with the window.
    if (!mesh.alpha) return true;
    const u = wa * uvs[a] + wb * uvs[b] + wc * uvs[c];
    const v = wa * uvs[a + 1] + wb * uvs[b + 1] + wc * uvs[c + 1];
    if (u < 0 || u > 1 || v < 0 || v > 1) continue;
    const tx = Math.min(mesh.width - 1, Math.max(0, Math.floor(u * mesh.width)));
    const ty = Math.min(mesh.height - 1, Math.max(0, Math.floor(v * mesh.height)));
    if (mesh.alpha[ty * mesh.width + tx] * mesh.opacity > 12) return true;
  }
  return false;
}
