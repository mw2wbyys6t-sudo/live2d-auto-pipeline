/* 分层 + 骨架 + 运动 测试页
 *
 * 数据全部来自同目录的 rig.json（由 tools/visual_rig.py 导出）：
 *   bones:  [{name, parent, pivot}]            —— root/脊柱/头/上臂/前臂/大腿/小腿
 *   layers: [{src, box, cols, rows, bones, weights}] —— 形变网格 + 逐顶点蒙皮权重
 *   motions / motion_presets                    —— 动作曲线与组合
 *
 * 每帧做的事：
 *   1. 按动作曲线求各骨骼通道值（旋转/平移），用父先子后的顺序做正向运动学；
 *   2. 每个图层把「网格格点」用线性混合蒙皮（LBS）变换到当前姿态；
 *   3. 每个格子用 canvas 的 clip + setTransform 做纹理映射（一个四边形一次
 *      clip + 一次 drawImage，而不是拆两个三角形画两遍）。
 *
 * 权重不自造：Python 侧直接调 live2d_builder.mesh.generator.compute_bone_weights，
 * 与 moc3 参数键形用的是同一套「所属骨骼 + 父骨骼、按枢轴距离倒数加权」。
 */
(() => {
  'use strict';

  const state = {
    rig: null,
    images: new Map(),
    playing: true,
    time: 0,
    speed: 1,
    amp: 1,
    motion: 'all',
    showSkeleton: true,
    showGrid: false,
    bg: 'checker',
    visible: new Map(),
    blend: null,      // {from, start}：动作切换的交叉淡入
    checker: null,    // 离屏棋盘格缓存
    frameTimes: [],   // 真实 rAF 时间戳（毫秒），供验收工具算 p95/卡顿
    fps: 0,
  };

  const canvas = document.getElementById('stage');
  const ctx = canvas.getContext('2d');
  const statusEl = document.getElementById('status');
  const layerList = document.getElementById('layers');
  const boneList = document.getElementById('bones');
  const noteEl = document.getElementById('note');

  // ------------------------------------------------------------ 矩阵工具

  /** 2×3 仿射矩阵 [a,b,c,d,e,f]：x' = a·x + c·y + e，y' = b·x + d·y + f。 */
  function mul(m, n) {
    return [
      m[0] * n[0] + m[2] * n[1],
      m[1] * n[0] + m[3] * n[1],
      m[0] * n[2] + m[2] * n[3],
      m[1] * n[2] + m[3] * n[3],
      m[0] * n[4] + m[2] * n[5] + m[4],
      m[1] * n[4] + m[3] * n[5] + m[5],
    ];
  }

  function apply(m, x, y) {
    return [m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]];
  }

  // ------------------------------------------------------------ 动作求值

  /** 按动作组合 + 容器时间求**参数**值（含范围夹取，左右参数互不合并）。
   *
   * 动作曲线定义在参数空间（ParamArmL/R、ParamLegL/R、ParamMouthOpenY…），
   * 不是直接写骨骼通道：这样幅度表里的上下限（ParamArm ±6°、ParamMouth ±0.15）
   * 才真正生效，`all`/`full` 叠加时也不会把手臂推到 8°。
   */
  function paramsAt(rig, key, t) {
    const preset = rig.motion_presets[key];
    const parts = (preset && preset.parts) || [];
    const raw = Object.create(null);
    for (const part of parts) {
      const def = rig.motions[part] || {};
      for (const param of Object.keys(def)) {
        const cfg = def[param];
        const period = cfg.period || 4;
        const phase = 2 * Math.PI * (t / period + (cfg.phase || 0));
        raw[param] = (raw[param] || 0) + (cfg.amp || 0) * state.amp * Math.sin(phase);
      }
    }
    const out = Object.create(null);
    for (const param of Object.keys(raw)) {
      const spec = (rig.param_table || {})[param] || {};
      const lo = spec.min === undefined ? -1e9 : spec.min;
      const hi = spec.max === undefined ? 1e9 : spec.max;
      out[param] = Math.min(hi, Math.max(lo, raw[param]));
    }
    return out;
  }

  /** 参数 -> 骨骼通道（度 / 像素），与 Python 验收脚本同一套映射。 */
  function channelsFrom(params, rig) {
    const out = Object.create(null);
    for (const param of Object.keys(params)) {
      const targets = (rig.param_map || {})[param] || [];
      for (const target of targets) {
        const acc = out[target.bone] || (out[target.bone] = { rot: 0, tx: 0, ty: 0 });
        acc[target.channel] += params[param] * (target.scale === undefined ? 1 : target.scale);
      }
    }
    return out;
  }

  /** 切换动作时按容器的 ``switch_fade_s``（0.5s）在参数层交叉淡入，避免瞬跳。 */
  function paramsBlended(rig, t) {
    const cur = paramsAt(rig, state.motion, t);
    if (!state.blend) return cur;
    const fade = (rig.container && rig.container.switch_fade_s) || 0.5;
    const w = Math.min(1, (performance.now() - state.blend.start) / (fade * 1000));
    if (w >= 1) {
      state.blend = null;
      return cur;
    }
    const prev = paramsAt(rig, state.blend.from, t);
    const out = Object.create(null);
    const names = new Set([...Object.keys(prev), ...Object.keys(cur)]);
    for (const param of names) {
      out[param] = (prev[param] || 0) * (1 - w) + (cur[param] || 0) * w;
    }
    return out;
  }

  /** 嘴这类没有骨骼的参数：按参数做图层缩放（ParamMouthOpenY ±0.15）。 */
  function layerParamScale(rig, layer, params) {
    const map = rig.param_layer_map || {};
    for (const param of Object.keys(map)) {
      const spec = map[param] || {};
      if (!(spec.layers || []).includes(layer.name)) continue;
      return { axis: spec.axis || 'y', k: 1 + (spec.scale || 0) * (params[param] || 0) };
    }
    return null;
  }

  /** 正向运动学：父先子后，得到每根骨骼的 world 矩阵。 */
  function boneMatrices(rig, channels) {
    const mats = Object.create(null);
    for (const bone of rig.bones) {
      const ch = channels[bone.name] || { rot: 0, tx: 0, ty: 0 };
      const [px, py] = bone.pivot;
      const rad = (ch.rot || 0) * Math.PI / 180;
      let local;
      if (rad) {
        const c = Math.cos(rad);
        const s = Math.sin(rad);
        // 绕自身枢轴旋转，再叠加平移（平移是骨骼局部的位移，用于呼吸起伏）
        local = [c, s, -s, c, px - c * px + s * py + (ch.tx || 0), py - s * px - c * py + (ch.ty || 0)];
      } else {
        local = [1, 0, 0, 1, ch.tx || 0, ch.ty || 0];
      }
      mats[bone.name] = bone.parent ? mul(mats[bone.parent], local) : local;
    }
    return mats;
  }

  // ------------------------------------------------------------ 蒙皮

  /** 线性混合蒙皮：把一层网格的格点按权重摊到所属/父骨骼上。 */
  function deformLayer(layer, mats) {
    const box = layer.box;
    const x0 = box[0];
    const y0 = box[1];
    const x1 = box[2];
    const y1 = box[3];
    const cols = layer.cols;
    const rows = layer.rows;
    const names = layer.bones;
    const weights = layer.weights;
    const pts = new Array((cols + 1) * (rows + 1));
    let vi = 0;
    for (let j = 0; j <= rows; j++) {
      const ry = y0 + (y1 - y0) * (j / rows);
      for (let i = 0; i <= cols; i++) {
        const rx = x0 + (x1 - x0) * (i / cols);
        const w = weights[vi] || [1];
        let x = 0;
        let y = 0;
        for (let k = 0; k < names.length; k++) {
          const wk = w[k] || 0;
          if (!wk) continue;
          const m = mats[names[k]];
          if (!m) continue;
          x += wk * (m[0] * rx + m[2] * ry + m[4]);
          y += wk * (m[1] * rx + m[3] * ry + m[5]);
        }
        pts[vi] = [x, y];
        vi++;
      }
    }
    return pts;
  }

  // ------------------------------------------------------------ 绘制

  const SEAM = 0.6;   // 四边形外扩像素：抵消 clip 的抗锯齿缝

  /** 把源图上的四边形 (s00,s10,s11,s01) 贴到目标四边形 (d00,d10,d11,d01)。
   *
   * 同一网格单元的上下两个三角形合成一个四边形：**一次 clip + 一次
   * drawImage**，每格绘制调用从 2 次降到 1 次（整层调用数减半）。四边形在
   * LBS 下一般不是严格平行四边形，仿射矩阵由 (s00,s10,s01)→(d00,d10,d01)
   * 三点定出（与拆分时上三角的取法完全相同），d11 只参与裁剪路径，所以格与
   * 格的边界仍是真实形变后的顶点位置，不会因为合并而错位或撕裂。
   */
  function drawQuad(img, s00, s10, s11, s01, d00, d10, d11, d01) {
    const den = (s10[0] - s00[0]) * (s01[1] - s00[1]) - (s01[0] - s00[0]) * (s10[1] - s00[1]);
    if (Math.abs(den) < 1e-9) return;
    const a = ((d10[0] - d00[0]) * (s01[1] - s00[1]) - (d01[0] - d00[0]) * (s10[1] - s00[1])) / den;
    const b = ((d10[1] - d00[1]) * (s01[1] - s00[1]) - (d01[1] - d00[1]) * (s10[1] - s00[1])) / den;
    const c = ((d01[0] - d00[0]) * (s10[0] - s00[0]) - (d10[0] - d00[0]) * (s01[0] - s00[0])) / den;
    const d = ((d01[1] - d00[1]) * (s10[0] - s00[0]) - (d10[1] - d00[1]) * (s01[0] - s00[0])) / den;
    const e = d00[0] - a * s00[0] - c * s00[1];
    const f = d00[1] - b * s00[0] - d * s00[1];

    // 目标四边形沿质心外扩，避免相邻单元之间出现 1px 透明缝
    const cx = (d00[0] + d10[0] + d11[0] + d01[0]) / 4;
    const cy = (d00[1] + d10[1] + d11[1] + d01[1]) / 4;
    const grow = (p) => {
      const vx = p[0] - cx;
      const vy = p[1] - cy;
      const len = Math.hypot(vx, vy) || 1;
      const k = (len + SEAM) / len;
      return [cx + vx * k, cy + vy * k];
    };
    const q0 = grow(d00);
    const q1 = grow(d10);
    const q2 = grow(d11);
    const q3 = grow(d01);
    const rs = state.renderScale || 1;

    ctx.save();
    ctx.beginPath();
    ctx.moveTo(q0[0], q0[1]);
    ctx.lineTo(q1[0], q1[1]);
    ctx.lineTo(q2[0], q2[1]);
    ctx.lineTo(q3[0], q3[1]);
    ctx.closePath();
    ctx.clip();
    // 模型坐标 -> 设备像素：把渲染缩放乘进仿射矩阵（setTransform 会覆盖基础
    // 缩放，所以必须自己乘上 renderScale）
    ctx.setTransform(a * rs, b * rs, c * rs, d * rs, e * rs, f * rs);
    // 只画该单元对应的源矩形：整幅 drawImage 再裁剪会让每帧对 900×1600 的
    // 图做上百次全图采样（实测 AI 素材因此掉到 34fps）。
    const sx0 = Math.max(0, Math.floor(Math.min(s00[0], s10[0], s11[0], s01[0])));
    const sy0 = Math.max(0, Math.floor(Math.min(s00[1], s10[1], s11[1], s01[1])));
    const sx1 = Math.min(img.width, Math.ceil(Math.max(s00[0], s10[0], s11[0], s01[0])));
    const sy1 = Math.min(img.height, Math.ceil(Math.max(s00[1], s10[1], s11[1], s01[1])));
    if (sx1 > sx0 && sy1 > sy0) {
      ctx.drawImage(img, sx0, sy0, sx1 - sx0, sy1 - sy0, sx0, sy0, sx1 - sx0, sy1 - sy0);
    }
    ctx.restore();
  }

  function drawLayer(layer, mats, params) {
    const img = state.images.get(layer.src);
    if (!img || !img.complete) return;
    const pts = deformLayer(layer, mats);
    const cols = layer.cols;
    const rows = layer.rows;
    const bx = layer.box[0];
    const by = layer.box[1];
    const bw = layer.box[2] - layer.box[0];
    const bh = layer.box[3] - layer.box[1];
    // 参数驱动的图层缩放（嘴）：只改源坐标采样，不改网格
    const scale = layerParamScale(state.rig, layer, params);
    const cy = by + bh / 2;
    const cx = bx + bw / 2;
    const sx = (i) => {
      const v = bx + (bw * i) / cols;
      return scale && scale.axis === 'x' ? cx + (v - cx) * scale.k - bx : v - bx;
    };
    const sy = (j) => {
      const v = by + (bh * j) / rows;
      return scale && scale.axis !== 'x' ? cy + (v - cy) * scale.k - by : v - by;
    };

    for (let j = 0; j < rows; j++) {
      for (let i = 0; i < cols; i++) {
        const i0 = j * (cols + 1) + i;
        const i1 = i0 + 1;
        const i2 = i0 + cols + 2;
        const i3 = i0 + cols + 1;
        const p0 = pts[i0];
        const p1 = pts[i1];
        const p2 = pts[i2];
        const p3 = pts[i3];
        const u0 = sx(i);
        const u1 = sx(i + 1);
        const v0 = sy(j);
        const v1 = sy(j + 1);
        drawQuad(img, [u0, v0], [u1, v0], [u1, v1], [u0, v1], p0, p1, p2, p3);

        if (state.showGrid) {
          ctx.save();
          ctx.strokeStyle = 'rgba(110,168,255,.35)';
          ctx.lineWidth = 0.6;
          ctx.beginPath();
          ctx.moveTo(p0[0], p0[1]);
          ctx.lineTo(p1[0], p1[1]);
          ctx.lineTo(p2[0], p2[1]);
          ctx.lineTo(p3[0], p3[1]);
          ctx.closePath();
          ctx.stroke();
          ctx.restore();
        }
      }
    }
  }

  function drawSkeleton(rig, mats) {
    const rs = state.renderScale || 1;
    ctx.save();
    ctx.lineWidth = 2 / rs;
    for (const bone of rig.bones) {
      const m = mats[bone.name];
      if (!m) continue;
      const self = apply(m, bone.pivot[0], bone.pivot[1]);
      if (bone.parent) {
        const pm = mats[bone.parent];
        const parentBone = rig.bones.find((b) => b.name === bone.parent);
        if (pm && parentBone) {
          const from = apply(pm, parentBone.pivot[0], parentBone.pivot[1]);
          ctx.strokeStyle = 'rgba(110,168,255,.85)';
          ctx.beginPath();
          ctx.moveTo(from[0], from[1]);
          ctx.lineTo(self[0], self[1]);
          ctx.stroke();
        }
      }
      ctx.fillStyle = bone.parent ? '#ffd166' : '#ff6b6b';
      ctx.beginPath();
      ctx.arc(self[0], self[1], (bone.parent ? 4 : 5) / rs, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = 'rgba(232,235,242,.9)';
      ctx.font = `${11 / rs}px system-ui, sans-serif`;
      ctx.fillText(bone.name, self[0] + 6 / rs, self[1] - 5 / rs);
    }
    ctx.restore();
  }

  function paintBackground() {
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    const w = canvas.width;
    const h = canvas.height;
    if (state.bg === 'checker') {
      // 棋盘格必须真的画出来：只 clearRect 时画布是透明的，"棋盘"和"透明"看起来
      // 一样，也就分不清"角色没画上去"和"背景是透明的"。
      // 逐帧画上千个格子会吃掉 20fps 以上，所以离屏画一次复用。
      if (!state.checker) {
        const off = document.createElement('canvas');
        off.width = w;
        off.height = h;
        const g = off.getContext('2d');
        const s = Math.max(8, Math.round(16 * (state.renderScale || 1)));
        g.fillStyle = '#3a4150';
        g.fillRect(0, 0, w, h);
        g.fillStyle = '#2b303a';
        for (let y = 0; y < h; y += s) {
          for (let x = ((y / s) % 2) * s; x < w; x += s * 2) {
            g.fillRect(x, y, s, s);
          }
        }
        state.checker = off;
      }
      ctx.drawImage(state.checker, 0, 0);
    } else if (state.bg === 'white') {
      ctx.fillStyle = '#ffffff';
      ctx.fillRect(0, 0, w, h);
    } else if (state.bg === 'dark') {
      ctx.fillStyle = '#141821';
      ctx.fillRect(0, 0, w, h);
    } else if (state.bg === 'original') {
      const img = state.images.get('original.png');
      if (img && img.complete) ctx.drawImage(img, 0, 0, w, h);
    }
  }

  // ------------------------------------------------------------ 主循环

  function frame(now) {
    const rig = state.rig;
    if (!rig) return;
    try {
      frameOnce(rig, now);
    } catch (err) {
      // 一帧画挂掉不能让整个循环静默死掉：之前动作下拉被塞进一个不存在的预设时，
      // 状态行读 label 抛异常，rAF 从此不再排队，画面定格、时间不走、速度/幅度
      // 滑杆全"失灵"（实测：切到 leg_sway 后 time 冻在 2.45，画布再也不更新）。
      state.pausedByError = String(err && err.message ? err.message : err);
      statusEl.textContent = `渲染出错：${state.pausedByError}`;
      return;
    }
    requestAnimationFrame(frame);
  }

  function frameOnce(rig, now) {
    const dt = frame.last ? Math.min(0.05, (now - frame.last) / 1000) : 0;
    frame.last = now;
    // 帧时间日志：验收工具按 p95 帧时间/卡顿帧比例判 FPS，靠外部估算是猜的，
    // 这里直接记真实的 rAF 时间戳（毫秒，上限 2000 帧，够 30s@60fps）。
    if (state.frameTimes.length < 2000) state.frameTimes.push(Math.round(now * 100) / 100);
    if (state.playing) state.time += dt * state.speed;

    // 容器：12s / 30fps。循环按容器时长回绕，动作时间按 1/fps 量化——30fps 的
    // 曲线喂给 60Hz 的屏幕只会多画同样的帧，量化后播放器里看到的才是规范定的
    // 那 360 帧，验收脚本算的抖动也是这 360 帧上的。
    const dur = (rig.container && rig.container.duration_s) || 12;
    const animFps = (rig.container && rig.container.fps) || 30;
    if (state.time >= dur) state.time -= dur * Math.floor(state.time / dur);
    const tq = Math.min(dur - 1 / animFps, Math.floor(state.time * animFps) / animFps);

    const params = paramsBlended(rig, tq);
    const mats = boneMatrices(rig, channelsFrom(params, rig));

    paintBackground();
    // 模型坐标 -> 设备像素：后面的图层/骨架/网格都按模型坐标画，缩放由这里统一给
    const rs = state.renderScale || 1;
    ctx.setTransform(rs, 0, 0, rs, 0, 0);
    for (const layer of rig.layers) {
      if (state.visible.get(layer.name) === false) continue;
      drawLayer(layer, mats, params);
    }
    if (state.showSkeleton) drawSkeleton(rig, mats);

    const fps = dt > 0 ? 1 / dt : 0;
    state.fps = state.fps ? state.fps * 0.9 + fps * 0.1 : fps;
    state.lastParams = params;
    const preset = rig.motion_presets[state.motion];
    const arm = params.ParamArmL || 0;
    const leg = params.ParamLegL || 0;
    const mouth = params.ParamMouthOpenY || 0;
    statusEl.textContent =
      `${state.playing ? '播放中' : '已暂停'}  渲染 ${state.fps.toFixed(0)}fps / 动作 ${animFps}fps\n` +
      `动作 ${preset ? preset.label : state.motion} · 容器 ${tq.toFixed(2)}s / ${dur}s\n` +
      `臂 ${arm.toFixed(2)}° 腿 ${leg.toFixed(2)}° 嘴 ${mouth.toFixed(3)}\n` +
      `层 ${rig.layers.length} · 骨 ${rig.bones.length}`;
  }

  // ------------------------------------------------------------ UI

  function togglePlay() {
    state.playing = !state.playing;
    document.getElementById('play').textContent = state.playing ? '暂停' : '播放';
  }

  function buildLayerList(rig) {
    layerList.innerHTML = '';
    for (const layer of rig.layers) {
      const li = document.createElement('li');
      const cb = document.createElement('input');
      cb.type = 'checkbox';
      cb.checked = true;
      cb.addEventListener('change', () => state.visible.set(layer.name, cb.checked));
      const name = document.createElement('span');
      name.className = 'name';
      name.textContent = layer.name;
      const bone = document.createElement('span');
      bone.className = 'bone';
      bone.textContent = layer.bones.join('+');
      li.append(cb, name, bone);
      layerList.appendChild(li);
      state.visible.set(layer.name, true);
    }
    document.getElementById('layer-count').textContent = rig.layers.length;

    document.querySelectorAll('[data-layers]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const show = btn.dataset.layers === 'all';
        layerList.querySelectorAll('input[type="checkbox"]').forEach((cb, i) => {
          cb.checked = show;
          state.visible.set(rig.layers[i].name, show);
        });
      });
    });
  }

  function buildBoneList(rig) {
    boneList.innerHTML = '';
    for (const bone of rig.bones) {
      const li = document.createElement('li');
      li.innerHTML = `<b>${bone.name}</b> · 父 ${bone.parent || '—'} · 枢轴 ${bone.pivot[0].toFixed(0)},${bone.pivot[1].toFixed(0)}`;
      boneList.appendChild(li);
    }
  }

  function bindControls(rig) {
    const motionSel = document.getElementById('motion');
    for (const [key, preset] of Object.entries(rig.motion_presets)) {
      const opt = document.createElement('option');
      opt.value = key;
      opt.textContent = preset.label;
      motionSel.appendChild(opt);
    }
    state.motion = rig.motion_presets[state.motion] ? state.motion : Object.keys(rig.motion_presets)[0];
    motionSel.value = state.motion;
    motionSel.addEventListener('change', () => {
      state.blend = { from: state.motion, start: performance.now() };
      state.motion = motionSel.value;
    });

    document.getElementById('play').addEventListener('click', togglePlay);
    document.getElementById('skeleton').addEventListener('change', (e) => {
      state.showSkeleton = e.target.checked;
    });
    document.getElementById('grid').addEventListener('change', (e) => {
      state.showGrid = e.target.checked;
    });
    const speed = document.getElementById('speed');
    const speedOut = document.getElementById('speed-out');
    speed.value = String(rig.params.speed.default);
    state.speed = rig.params.speed.default;
    speedOut.textContent = `${state.speed.toFixed(2)}×`;
    speed.addEventListener('input', () => {
      state.speed = parseFloat(speed.value);
      speedOut.textContent = `${state.speed.toFixed(2)}×`;
    });

    const amp = document.getElementById('amp');
    const ampOut = document.getElementById('amp-out');
    amp.value = String(rig.params.amplitude.default);
    state.amp = rig.params.amplitude.default;
    ampOut.textContent = `${state.amp.toFixed(2)}×`;
    amp.addEventListener('input', () => {
      state.amp = parseFloat(amp.value);
      ampOut.textContent = `${state.amp.toFixed(2)}×`;
    });

    document.getElementById('bg').addEventListener('change', (e) => {
      state.bg = e.target.value;
    });
    document.getElementById('reset').addEventListener('click', () => {
      speed.value = '1';
      amp.value = '1';
      state.speed = 1;
      state.amp = 1;
      state.time = 0;
      speedOut.textContent = '1.00×';
      ampOut.textContent = '1.00×';
      state.motion = 'all';
      state.blend = null;
      motionSel.value = 'all';
      state.showSkeleton = true;
      state.showGrid = false;
      document.getElementById('skeleton').checked = true;
      document.getElementById('grid').checked = false;
      state.playing = true;
      document.getElementById('play').textContent = '暂停';
      layerList.querySelectorAll('input[type="checkbox"]').forEach((cb) => { cb.checked = true; });
      rig.layers.forEach((l) => state.visible.set(l.name, true));
    });
  }

  function loadImage(src) {
    return new Promise((resolve) => {
      const img = new Image();
      img.onload = () => resolve(img);
      img.onerror = () => resolve(null);
      img.src = src;
    });
  }

  async function boot() {
    let rig;
    try {
      rig = await fetch('rig.json', { cache: 'no-store' }).then((r) => r.json());
    } catch (err) {
      statusEl.textContent = `rig.json 加载失败：${err}`;
      return;
    }
    state.rig = rig;
    canvas.width = rig.canvas[0];
    canvas.height = rig.canvas[1];

    // 渲染分辨率贴合显示尺寸。900×1600 的画布在 413px 宽的位置上是 4.7 倍
    // 超采样（每帧 144 万像素），实测只有 34fps；按显示尺寸渲染后像素量降到
    // 约 1/5，同时画面仍然是 1:1，不会发虚。
    const applyRenderScale = () => {
      const cssW = canvas.clientWidth || rig.canvas[0];
      const k = Math.min(1, Math.max(0.25, cssW / rig.canvas[0]));
      state.renderScale = k;
      canvas.width = Math.max(1, Math.round(rig.canvas[0] * k));
      canvas.height = Math.max(1, Math.round(rig.canvas[1] * k));
      state.checker = null;   // 画布尺寸变了，离屏棋盘作废
    };
    applyRenderScale();
    window.addEventListener('resize', applyRenderScale);

    const srcs = new Set(rig.layers.map((l) => l.src));
    srcs.add('original.png');
    await Promise.all([...srcs].map(async (src) => {
      const img = await loadImage(src);
      if (img) state.images.set(src, img);
    }));

    buildLayerList(rig);
    buildBoneList(rig);
    bindControls(rig);
    noteEl.textContent =
      `骨骼 ${rig.bones.length} 根（root/spine/chest/neck/head/上臂/前臂/大腿/小腿）、` +
      `形变层 ${rig.layers.length} 个；容器 ` +
      `${(rig.container && rig.container.duration_s) || 12}s / ` +
      `${(rig.container && rig.container.fps) || 30}fps，` +
      `切换淡入 ${(rig.container && rig.container.switch_fade_s) || 0.5}s；` +
      `权重由 compute_bone_weights 生成并做接缝跨层平滑。来源后端：${rig.source_prefix}。`;
    document.getElementById('play').textContent = state.playing ? '暂停' : '播放';
    // 自动化测试探针：让 CDP 能直接读到时间/骨骼关节点，而不是只靠"看截图"。
    state.jointProbe = () => {
      const params = paramsBlended(rig, state.time);
      const mats = boneMatrices(rig, channelsFrom(params, rig));
      const out = {};
      for (const b of rig.bones) out[b.name] = apply(mats[b.name], b.pivot[0], b.pivot[1]);
      return out;
    };
    state.paramsProbe = () => paramsBlended(rig, state.time);
    window.__player = state;
    requestAnimationFrame(frame);
  }

  boot();
})();
