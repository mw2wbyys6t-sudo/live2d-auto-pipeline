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
    blink: { start: null, nextAt: 0, count: 0, last: 0 },  // 眨眼状态机
    offset: null,     // [x,y] 设备像素：录制模式下给画面留安全边
  };

  const canvas = document.getElementById('stage');
  const ctx = canvas.getContext('2d');
  const statusEl = document.getElementById('status');
  const layerList = document.getElementById('layers');
  const boneList = document.getElementById('bones');
  const noteEl = document.getElementById('note');

  // ?video=1：固定 10s / 1080×1920 的录制模式。隐藏 UI、画布尺寸不跟随窗口、
  // 时间线按帧号求值（不读 performance.now、不用随机数），同一帧号每次渲染一致。
  const VIDEO_MODE = new URLSearchParams(location.search).get('video') === '1';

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

  /** 嘴这类没有骨骼的参数：按参数做图层缩放（ParamMouthOpenY ±0.15）。
   *
   * ``mode`` 决定缩放作用在哪一侧：
   *   * 缺省（source）——只改**采样区域**，把嘴的上下沿拉开/压紧，观感是"张嘴"；
   *   * ``geometry``——改**形变网格的纵向尺寸**（眼睛整体变薄，露出下面的皮肤），
   *     这是"闭眼"要的效果：采样压缩只会把眼睛放大，看着并不闭。
   */
  function layerParamScale(rig, layer, params) {
    const map = rig.param_layer_map || {};
    for (const param of Object.keys(map)) {
      const spec = map[param] || {};
      if (!(spec.layers || []).includes(layer.name)) continue;
      return {
        axis: spec.axis || 'y',
        mode: spec.mode || 'source',
        k: 1 + (spec.scale || 0) * (params[param] || 0),
      };
    }
    return null;
  }

  // ------------------------------------------------------------ 眨眼

  // 一次眨眼：闭合 70ms → 全闭保持 100ms → 睁开 60ms（合计 230ms）。
  // 数值来自参考片逐帧测量（pexels 7298096，30fps）：单次眨眼总时长 176~323ms、
  // 全闭 100~233ms，且闭合沿明显慢于睁开沿；两段式遮罩/压层用这个比例才像人。
  // 间隔 3~5s 随机；参考片里出现过 **0.75s 间隔的连眨**（双眨眼），按 25% 概率复现。
  const BLINK = { closeMs: 70, holdMs: 100, openMs: 60,
                  gapMinMs: 3000, gapMaxMs: 5000, doubleChance: 0.25,
                  doubleMinMs: 300, doubleMaxMs: 800 };

  // ------------------------------------------------------------ 视频录制时间线

  /** 录制规格（?video=1）。全部是常量：帧号 -> 画面，没有任何实时量。
   *
   *  * 画布 1080×1920（模型坐标 900×1600，等比 1.2 倍），30fps，共 300 帧 = 10.00s；
   *  * 0–2s 待机、2–4s 挥手、4–10s 跳舞；
   *  * 眨眼时刻固定，含一次 0.48s 间隔的连眨（2.30s / 2.78s）。
   */
  const VIDEO = {
    width: 1080,
    height: 1920,
    fps: 30,
    frames: 300,
    segments: { idle: [0, 2], wave: [2, 4], dance: [4, 10] },
    blinks: [0.55, 2.30, 2.78, 5.10, 7.20, 9.15],
    // 挥手：抬臂 2.00–2.35s、前臂摆 2.35–3.55s、放下 3.55–3.95s。
    // 前臂周期 0.48s × 1.2s = 2.5 个周期（要求 2–3 个），摆动 ±16°。
    wave: { start: 2.0, raiseEnd: 2.35, swingEnd: 3.55, end: 3.95,
            angle: 74, foreAmp: 16, period: 0.48 },
  };

  function scheduleBlink(now) {
    const blink = state.blink;
    blink.start = null;
    blink.nextAt = now + BLINK.gapMinMs + Math.random() * (BLINK.gapMaxMs - BLINK.gapMinMs);
  }

  /** 立即眨一次（手动按钮用；自动节拍不动，眨完按原节奏继续）。 */
  function triggerBlink() {
    if (state.blink.start === null) state.blink.nextAt = 0;
  }

  /** 当前眼睛闭合度 0（睁）~1（全闭）；到点就推进状态机并计数。 */
  function blinkClosure(now) {
    const blink = state.blink;
    if (blink.start === null) {
      if (now < blink.nextAt) return 0;
      blink.start = now;
      blink.count += 1;
    }
    const total = BLINK.closeMs + BLINK.holdMs + BLINK.openMs;
    const elapsed = now - blink.start;
    if (elapsed >= total) {
      // 按"本次开始时间"排下一次；参考片里眨眼常成对出现（间隔 0.3~0.8s），
      // 25% 概率补一次连眨，其余按 3–5s 的正常节拍。
      const double = Math.random() < BLINK.doubleChance;
      const gap = double
        ? BLINK.doubleMinMs + Math.random() * (BLINK.doubleMaxMs - BLINK.doubleMinMs)
        : BLINK.gapMinMs + Math.random() * (BLINK.gapMaxMs - BLINK.gapMinMs);
      blink.start = null;
      blink.nextAt = now - total + gap;
      return 0;
    }
    if (elapsed < BLINK.closeMs) return elapsed / BLINK.closeMs;
    if (elapsed < BLINK.closeMs + BLINK.holdMs) return 1;
    return 1 - (elapsed - BLINK.closeMs - BLINK.holdMs) / BLINK.openMs;
  }

  /** 视频模式眨眼：与 ``blinkClosure`` 同一条闭合曲线，但开始时刻来自固定表。 */
  function videoBlink(t) {
    const total = (BLINK.closeMs + BLINK.holdMs + BLINK.openMs) / 1000;
    let closure = 0;
    for (const start of VIDEO.blinks) {
      const elapsed = t - start;
      if (elapsed < 0 || elapsed >= total) continue;
      const ms = elapsed * 1000;
      let value;
      if (ms < BLINK.closeMs) value = ms / BLINK.closeMs;
      else if (ms < BLINK.closeMs + BLINK.holdMs) value = 1;
      else value = 1 - (ms - BLINK.closeMs - BLINK.holdMs) / BLINK.openMs;
      closure = Math.max(closure, value);
    }
    return closure;
  }

  /** 视频模式的基础姿态：0–2s 待机、2–4s 待机 + 挥手叠加、4–10s 跳舞。
   *
   * 4s 处按容器的 ``switch_fade_s`` 在**参数层**交叉淡入舞蹈；权重只由 t 决定，
   * 不读 performance.now()，所以同一帧号每次渲染都得到同一组参数。
   */
  function videoParams(rig, t) {
    const idle = paramsAt(rig, 'idle', t);
    if (t < 4) return idle;
    const dance = paramsAt(rig, 'dance', t);
    const fade = (rig.container && rig.container.switch_fade_s) || 0.5;
    const w = Math.min(1, (t - 4) / fade);
    if (w >= 1) return dance;
    const out = Object.create(null);
    const names = new Set([...Object.keys(idle), ...Object.keys(dance)]);
    for (const param of names) {
      out[param] = (idle[param] || 0) * (1 - w) + (dance[param] || 0) * w;
    }
    return out;
  }

  /** 挥手：在骨骼通道上叠加抬臂与前臂摆动。
   *
   * 不动 rig.json 的参数表（``ParamArmL`` 被夹在 ±6°，改它会影响既有动作与 13 项
   * 验收），而是直接给 ``arm_upper_*``/``arm_forearm_*`` 的 ``rot`` 加角度：
   * 上臂绕肩抬到 74°（60–80° 区间），前臂在抬起后绕肘左右摆 ±16°，2.5 个周期，
   * 最后原路放下。手腕没有独立骨骼，跟着前臂层一起摆。
   *
   * 侧别：这版 rig 的 ``arm_upper_L`` 枢轴 x=533 > 中线 447，是**画面右侧**的手臂。
   */
  function videoChannels(rig, params, t) {
    const channels = channelsFrom(params, rig);
    const wave = VIDEO.wave;
    if (t < wave.start || t > wave.end) return channels;
    let up;   // 0 = 静止，1 = 完全抬起；抬/放两段都用余弦缓动
    if (t < wave.raiseEnd) {
      up = 0.5 - 0.5 * Math.cos(Math.PI * (t - wave.start) / (wave.raiseEnd - wave.start));
    } else if (t <= wave.swingEnd) {
      up = 1;
    } else {
      up = 0.5 + 0.5 * Math.cos(Math.PI * (t - wave.swingEnd) / (wave.end - wave.swingEnd));
    }
    const addRot = (bone, deg) => {
      const ch = channels[bone] || (channels[bone] = { rot: 0, tx: 0, ty: 0 });
      ch.rot += deg;
    };
    addRot('arm_upper_L', -wave.angle * up);
    // 前臂摆动只在完全抬起后开始；端点处 sin=0，与抬/放衔接处没有跳变
    const swing = t > wave.raiseEnd && t <= wave.swingEnd
      ? Math.sin(2 * Math.PI * (t - wave.raiseEnd) / wave.period) : 0;
    addRot('arm_forearm_L', wave.foreAmp * up * swing);
    // 头微微偏向挥手一侧，避免"只有一只手在动"的机械感
    addRot('head', 2.0 * up);
    return channels;
  }

  /** 渲染视频的一帧（t 为秒）。返回本帧的姿态读数，供录制脚本逐帧核对。 */
  function renderVideoFrame(t, transparent) {
    const rig = state.rig;
    const params = videoParams(rig, t);
    const closure = videoBlink(t);
    state.time = t;
    state.blink.last = closure;
    params.ParamEyeClose = closure;
    const channels = videoChannels(rig, params, t);
    const mats = boneMatrices(rig, channels);
    drawScene(rig, mats, params, closure, transparent);
    state.lastParams = params;
    const round = (v) => Math.round(v * 1000) / 1000;
    return {
      time: round(t),
      closure: round(closure),
      arm_upper_deg: round((channels.arm_upper_L && channels.arm_upper_L.rot) || 0),
      arm_forearm_deg: round((channels.arm_forearm_L && channels.arm_forearm_L.rot) || 0),
    };
  }

  /** 正向运动学：父先子后，得到每根骨骼的 world 矩阵。 */
  function boneMatrices(rig, channels) {
    const mats = Object.create(null);
    for (const bone of rig.bones) {
      const ch = channels[bone.name] || { rot: 0, tx: 0, ty: 0 };
      // 转轴优先用 rig 给的 rotation_center（已被夹到自己的网格内）；
      // 没有该字段时退回枢轴，行为与旧版一致。
      const [px, py] = bone.rotation_center || bone.pivot;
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
    const verts = layer.vertices;   // 薄层按轮廓排的顶点（没有则退回规则网格）
    let vi = 0;
    for (let j = 0; j <= rows; j++) {
      const ry = y0 + (y1 - y0) * (j / rows);
      for (let i = 0; i <= cols; i++) {
        const rx = x0 + (x1 - x0) * (i / cols);
        const vx = verts ? verts[vi][0] : rx;
        const vy = verts ? verts[vi][1] : ry;
        const w = weights[vi] || [1];
        let x = 0;
        let y = 0;
        for (let k = 0; k < names.length; k++) {
          const wk = w[k] || 0;
          if (!wk) continue;
          const m = mats[names[k]];
          if (!m) continue;
          x += wk * (m[0] * vx + m[2] * vy + m[4]);
          y += wk * (m[1] * vx + m[3] * vy + m[5]);
        }
        pts[vi] = [x, y];
        vi++;
      }
    }
    return pts;
  }

  // ------------------------------------------------------------ 绘制

  // 四边形/三角形外扩**设备像素**（不是模型像素）：clip 的抗锯齿过渡带约 ±0.5 设备
  // 像素，相邻单元互相盖住这条带才不会露出背景。之前按模型像素外扩，在 1080×1920
  // 录制（renderScale=1.2）时缝宽放大成可见的浅色细线，头发和转动的手臂上最明显。
  const SEAM = 1.0;
  const seamGrow = () => SEAM / (state.renderScale || 1);

  /** 把源图上的四边形 (s00,s10,s11,s01) 贴到目标四边形 (d00,d10,d11,d01)。
   *
   * 同一网格单元的上下两个三角形合成一个四边形：**一次 clip + 一次
   * drawImage**，每格绘制调用从 2 次降到 1 次（整层调用数减半）。四边形在
   * LBS 下一般不是严格平行四边形，仿射矩阵由 (s00,s10,s01)→(d00,d10,d01)
   * 三点定出（与拆分时上三角的取法完全相同），d11 只参与裁剪路径，所以格与
   * 格的边界仍是真实形变后的顶点位置，不会因为合并而错位或撕裂。
   */
  /** 显式三角形贴图（ribbon 网格用）：源三角形 → 目标三角形，一次 clip + 一次 drawImage。 */
  function drawTriangle(img, s0, s1, s2, d0, d1, d2) {
    const den = (s1[0] - s0[0]) * (s2[1] - s0[1]) - (s2[0] - s0[0]) * (s1[1] - s0[1]);
    if (Math.abs(den) < 1e-9) return;
    const a = ((d1[0] - d0[0]) * (s2[1] - s0[1]) - (d2[0] - d0[0]) * (s1[1] - s0[1])) / den;
    const b = ((d1[1] - d0[1]) * (s2[1] - s0[1]) - (d2[1] - d0[1]) * (s1[1] - s0[1])) / den;
    const c = ((d2[0] - d0[0]) * (s1[0] - s0[0]) - (d1[0] - d0[0]) * (s2[0] - s0[0])) / den;
    const d = ((d2[1] - d0[1]) * (s1[0] - s0[0]) - (d1[1] - d0[1]) * (s2[0] - s0[0])) / den;
    const e = d0[0] - a * s0[0] - c * s0[1];
    const f = d0[1] - b * s0[0] - d * s0[1];
    const cx = (d0[0] + d1[0] + d2[0]) / 3;
    const cy = (d0[1] + d1[1] + d2[1]) / 3;
    const grow = (px, py) => {
      const vx = px - cx;
      const vy = py - cy;
      const len = Math.hypot(vx, vy) || 1;
      const k = (len + seamGrow()) / len;
      return [cx + vx * k, cy + vy * k];
    };
    const q0 = grow(d0[0], d0[1]);
    const q1 = grow(d1[0], d1[1]);
    const q2 = grow(d2[0], d2[1]);
    const rs = state.renderScale || 1;
    ctx.save();
    ctx.beginPath();
    ctx.moveTo(q0[0], q0[1]);
    ctx.lineTo(q1[0], q1[1]);
    ctx.lineTo(q2[0], q2[1]);
    ctx.closePath();
    ctx.clip();
    const ofs = state.offset || [0, 0];
    ctx.setTransform(a * rs, b * rs, c * rs, d * rs, e * rs + ofs[0], f * rs + ofs[1]);
    const sx0 = Math.max(0, Math.floor(Math.min(s0[0], s1[0], s2[0])));
    const sy0 = Math.max(0, Math.floor(Math.min(s0[1], s1[1], s2[1])));
    const sx1 = Math.min(img.width, Math.ceil(Math.max(s0[0], s1[0], s2[0])));
    const sy1 = Math.min(img.height, Math.ceil(Math.max(s0[1], s1[1], s2[1])));
    if (sx1 > sx0 && sy1 > sy0) {
      ctx.drawImage(img, sx0, sy0, sx1 - sx0, sy1 - sy0, sx0, sy0, sx1 - sx0, sy1 - sy0);
    }
    ctx.restore();
  }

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
      const k = (len + seamGrow()) / len;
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
    const ofs = state.offset || [0, 0];
    ctx.setTransform(a * rs, b * rs, c * rs, d * rs, e * rs + ofs[0], f * rs + ofs[1]);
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
    // 参数驱动的图层缩放：嘴（source 模式）只改源坐标采样；眼睛（geometry 模式）
    // 直接把形变后的网格绕图层中心压薄——眼睛整体变薄、露出下面的皮肤才是闭眼。
    const scale = layerParamScale(state.rig, layer, params);
    const cy = by + bh / 2;
    const cx = bx + bw / 2;
    if (scale && scale.mode === 'geometry') {
      for (let p = 0; p < pts.length; p++) {
        pts[p][1] = cy + (pts[p][1] - cy) * scale.k;
      }
    }
    const source = scale && scale.mode === 'source' ? scale : null;
    // 源坐标逐顶点算：薄层顶点是轮廓点，UV 必须跟着顶点走（不能用等分网格的 i/j）
    const vts = layer.vertices;
    const us = new Array((cols + 1) * (rows + 1));
    const vs = new Array((cols + 1) * (rows + 1));
    for (let j = 0; j <= rows; j++) {
      for (let i = 0; i <= cols; i++) {
        const k = j * (cols + 1) + i;
        let vx = vts ? vts[k][0] : bx + (bw * i) / cols;
        let vy = vts ? vts[k][1] : by + (bh * j) / rows;
        if (source && source.axis === 'x') vx = cx + (vx - cx) * source.k;
        else if (source) vy = cy + (vy - cy) * source.k;
        us[k] = vx - bx;
        vs[k] = vy - by;
      }
    }

    if (layer.triangles && layer.triangles.length) {
      // ribbon 网格：逐三角形贴图（顶点顺序与 vertices 一致，UV = 顶点 - box 原点）
      for (const tri of layer.triangles) {
        const k0 = tri[0], k1 = tri[1], k2 = tri[2];
        drawTriangle(img, [us[k0], vs[k0]], [us[k1], vs[k1]], [us[k2], vs[k2]],
                     pts[k0], pts[k1], pts[k2]);
      }
      return;
    }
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
        const k00 = j * (cols + 1) + i;
        const k10 = k00 + 1;
        const k11 = k10 + cols + 1;
        const u0 = us[k00];
        const u1 = us[k10];
        const v0 = vs[k00];
        const v1 = vs[k11];
        // 只有 4 个角仍是平行四边形时，才能用 (s00,s10,s01) 三点仿射一次画完：
        // 此时 d11 落在仿射映射内，内容覆盖与裁剪路径一致。LBS 跨权重带的格子会
        // 被拉成梯形，第 4 个角跑到仿射映射之外，那块就拿不到纹理，露出背景
        // （实测抬臂 74° 时前臂上一串 1px 白缝、头发上出现楔形缺口）。
        // 这种格子退回两个三角形各画一次：每个三角形都严格仿射，不会漏。
        const skew = Math.hypot(p0[0] + p2[0] - p1[0] - p3[0], p0[1] + p2[1] - p1[1] - p3[1]) / 2;
        if (skew * (state.renderScale || 1) > 0.2) {
          drawTriangle(img, [u0, v0], [u1, v0], [u1, v1], p0, p1, p2);
          drawTriangle(img, [u0, v0], [u1, v1], [u0, v1], p0, p2, p3);
        } else {
          drawQuad(img, [u0, v0], [u1, v0], [u1, v1], [u0, v1], p0, p1, p2, p3);
        }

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

  /** 眨眼遮罩依附的图层名：**绘制顺序里最后一只眼层**（盖在眼睛之上、刘海之下）。
   *
   * 与 ``patch`` 开关无关：有的素材把眼白烘焙在脸层（patch=false），照样需要
   * 一个"画在最后一只眼层之后"的位置来盖住眼睛。
   */
  function eyePatchAnchor(rig) {
    const spec = (rig.param_layer_map || {}).ParamEyeClose;
    if (!spec) return '';
    let anchor = '';
    for (const layer of rig.layers) {
      if ((spec.layers || []).includes(layer.name)) anchor = layer.name;
    }
    return anchor;
  }

  /** 脸层原始像素的离屏副本（眨眼遮罩与压眼都要用它取像素）。 */
  function faceCanvas(rig, faceLayer) {
    if (state.faceCanvas && state.faceCanvas.rig === rig) return state.faceCanvas.canvas;
    const img = state.images.get(faceLayer.src);
    if (!img || !img.naturalWidth) return null;
    const off = document.createElement('canvas');
    off.width = img.naturalWidth;
    off.height = img.naturalHeight;
    off.getContext('2d').drawImage(img, 0, 0);
    state.faceCanvas = { rig, canvas: off };
    return off;
  }

  /** 眼框下方 4~6px 的平均色（脸颊），取脸层自己的像素当眼窝的皮肤色。 */
  function skinColorAt(face, faceLayer, box) {
    const g = face.getContext('2d');
    const cx = Math.round((box[0] + box[2]) / 2 - faceLayer.box[0]);
    const cy = Math.max(0, Math.round(box[3] - faceLayer.box[1] + 4));
    let r = 0, gr = 0, b = 0, n = 0;
    const d = g.getImageData(cx - 5, cy, 11, 3).data;
    for (let i = 0; i < d.length; i += 4) {
      if (d[i + 3] < 200) continue;
      r += d[i];
      gr += d[i + 1];
      b += d[i + 2];
      n += 1;
    }
    return n ? [Math.round(r / n), Math.round(gr / n), Math.round(b / n)] : [246, 214, 196];
  }

  /** 建一次"闭眼脸层"：眼框里除了"和刘海相连的暗像素"以外，其余全部擦成皮肤色。
   *
   * 这套 AI 素材把睫毛线、眼白、虹膜一股脑烘焙在 face 层里，没有独立眼层可用。
   * 这里从眼框顶部一排暗像素做 4 连通：刘海的发丝和贴在它下面的睫毛线连成一片，
   * 会被保留；孤立的虹膜/瞳孔/眼白不连通，全部擦成皮肤——闭眼就是"原来的睫毛线
   * + 皮肤"，不用凭空画眼线，也不会像矩形补丁那样把刘海切出一条直边。
   */
  function closedEyeLayers(rig, faceLayer) {
    if (state.closedEye && state.closedEye.rig === rig) return state.closedEye;
    const face = faceCanvas(rig, faceLayer);
    if (!face) return null;
    const spec = (rig.param_layer_map || {}).ParamEyeClose || {};
    const boxes = [];
    for (const name of spec.layers || []) {
      const layer = rig.layers.find((l) => l.name === name);
      if (layer && !boxes.some((b) => b.join(',') === layer.box.join(','))) boxes.push(layer.box);
    }
    const off = document.createElement('canvas');
    off.width = face.width;
    off.height = face.height;
    const g = off.getContext('2d');
    g.drawImage(face, 0, 0);
    const img = g.getImageData(0, 0, off.width, off.height);
    const px = img.data;
    const bx = faceLayer.box[0];
    const by = faceLayer.box[1];
    const lash = [];
    for (const box of boxes) {
      const x0 = Math.max(0, box[0] - bx);
      const y0 = Math.max(0, box[1] - by);
      const x1 = Math.min(off.width, box[2] - bx);
      const y1 = Math.min(off.height, box[3] - by);
      const w = x1 - x0;
      const h = y1 - y0;
      if (w < 8 || h < 8) continue;
      // 每列从上往下找第一个"非暗"像素：它上面的刘海/发丝（暗）一律保留，
      // 它下面的眼白/虹膜/眼睑全部擦成皮肤。刘海因此不会被齐平切掉。
      const skin = skinColorAt(face, faceLayer, box);
      const ink = (() => {
        let ir = 0, ig = 0, ib = 0, n = 0;
        for (let y = y0; y < y1; y += 1) {
          for (let x = x0; x < x1; x += 1) {
            const i = (y * off.width + x) * 4;
            if (px[i + 3] < 200) continue;
            if ((px[i] + px[i + 1] + px[i + 2]) / 3 >= 45) continue;
            ir += px[i]; ig += px[i + 1]; ib += px[i + 2]; n += 1;
          }
        }
        return n ? `rgb(${Math.round(ir / n)},${Math.round(ig / n)},${Math.round(ib / n)})`
                 : 'rgb(40,30,40)';
      })();
      let firstErase = y1;
      for (let x = x0; x < x1; x += 1) {
        let start = -1;
        for (let y = y0; y < y1; y += 1) {
          const i = (y * off.width + x) * 4;
          if (px[i + 3] < 100) continue;
          if ((px[i] + px[i + 1] + px[i + 2]) / 3 < 65) continue;
          if (px[i + 2] - px[i] > 8) continue;   // 偏蓝 = 发丝/高光，不当成"眼睛开头"
          start = y;
          break;
        }
        if (start < 0) continue;   // 整列都是头发，一点不碰
        // 起点不低于眼框 30%：刘海发梢常在画面上半部，避免把发丝当成眼睛开头
        start = Math.max(start, y0 + Math.round(h * 0.30));
        const upper = y0 + h * 0.62;
        for (let y = start; y < y1; y += 1) {
          const i = (y * off.width + x) * 4;
          if (px[i + 3] < 30) continue;
          // 眼框上半部的偏蓝暗像素是刘海发丝，保留（虹膜在中下部，照常擦掉）
          if (y < upper && px[i + 2] - px[i] > 12
              && (px[i] + px[i + 1] + px[i + 2]) / 3 < 150) continue;
          px[i] = skin[0];
          px[i + 1] = skin[1];
          px[i + 2] = skin[2];
          px[i + 3] = 255;
        }
        if (start < firstErase) firstErase = start;
      }
      if (firstErase >= y1) continue;
      lash.push({ box, lashY: firstErase, eyeBottom: y1 - 1, ink });   // 脸层图像坐标
    }
    g.putImageData(img, 0, 0);
    state.closedEye = { rig, canvas: off, lash };
    return state.closedEye;
  }

  /** 眨眼（素材把眼睛整只烘焙在脸层、没有独立眼层可压缩时用）。
   *
   * 用"闭眼脸层"按闭合度从眼睛上沿往下盖：闭合度 0.5 时下半只眼还露着（半闭），
   * 闭合度 1 时眼白/虹膜全变成皮肤；眼睑边沿用眼框里采到的墨色画一条弧线当睫毛。
   * 之前只压缩 ``eyes_*`` 层，但眼白/虹膜/睫毛都在 face 层里，压了也不闭。
   */
  function drawEyeClose(rig, mats, closure) {
    const spec = (rig.param_layer_map || {}).ParamEyeClose;
    const faceLayer = rig.layers.find((l) => l.name === (spec.patch_source || 'face'));
    if (!spec || !faceLayer) return;
    const built = closedEyeLayers(rig, faceLayer);
    if (!built) return;
    const seen = new Set();
    for (const name of spec.layers || []) {
      const layer = rig.layers.find((l) => l.name === name);
      if (!layer) continue;
      const key = layer.box.join(',');
      if (seen.has(key)) continue;
      seen.add(key);
      const entry = built.lash.find((e) => e.box.join(',') === key);
      if (!entry) continue;
      const pts = deformLayer(layer, mats);
      const cols = layer.cols;
      const rows = layer.rows;
      const p00 = pts[0];
      const p10 = pts[cols];
      const p11 = pts[(rows + 1) * (cols + 1) - 1];
      const p01 = pts[rows * (cols + 1)];
      const sx0 = Math.max(0, layer.box[0] - faceLayer.box[0]);
      const sy0 = Math.max(0, layer.box[1] - faceLayer.box[1]);
      const sx1 = Math.min(built.canvas.width, layer.box[2] - faceLayer.box[0]);
      const sy1 = Math.min(built.canvas.height, layer.box[3] - faceLayer.box[1]);
      if (sx1 <= sx0 || sy1 <= sy0) continue;
      const top = entry.lashY;
      const bottom = entry.eyeBottom;
      const cut = top + (bottom - top) * Math.min(1, closure);
      // 眼皮沿：从眼睛上沿往下盖，闭合度 1 时盖到眼框底
      ctx.save();
      ctx.beginPath();
      ctx.rect(sx0 + faceLayer.box[0], top + faceLayer.box[1], sx1 - sx0, cut - top);
      ctx.clip();
      drawQuad(built.canvas, [sx0, sy0], [sx1, sy0], [sx1, sy1], [sx0, sy1],
               p00, p10, p11, p01);
      ctx.restore();

      // 眼睑边沿的睫毛弧线：贴着"眼皮下降线"，最下停在 0.78 高度（闭眼时在眼中部）
      const at = (u, v) => [
        (1 - u) * (1 - v) * p00[0] + u * (1 - v) * p10[0] + u * v * p11[0] + (1 - u) * v * p01[0],
        (1 - u) * (1 - v) * p00[1] + u * (1 - v) * p10[1] + u * v * p11[1] + (1 - u) * v * p01[1],
      ];
      // 弧线用归一化坐标（0=眼框顶，1=眼框底）画，和四边形的参数空间一致
      const boxTop = layer.box[1] - faceLayer.box[1];
      const boxH = sy1 - sy0;
      const topN = (top - boxTop) / boxH;
      const lidN = Math.min(topN + (1 - topN) * 0.68,
                            topN + (1 - topN) * Math.min(1, closure));
      const bow = (1 - topN) * 0.11;
      const ink = entry.ink || 'rgb(40,30,40)';
      ctx.save();
      ctx.globalAlpha = Math.min(1, Math.max(0, (closure - 0.18) * 3));
      ctx.strokeStyle = ink;
      ctx.lineWidth = Math.max(1.8, boxH * 0.075);
      ctx.lineCap = 'round';
      ctx.beginPath();
      for (let k = 0; k <= 12; k += 1) {
        const t = k / 12;
        const u = 0.10 + 0.80 * t;
        const v = lidN + bow * Math.sin(Math.PI * t) - (1 - topN) * 0.03;
        const p = at(u, v);
        if (k === 0) ctx.moveTo(p[0], p[1]);
        else ctx.lineTo(p[0], p[1]);
      }
      ctx.stroke();
      ctx.restore();
    }
  }

  /** 遮罩用的"去眼白"脸层副本：把脸层里近白的像素换成皮肤色，其余原样。
   *
   * 眼白是烘焙在 face 层里的，直接贴一块皮肤会看出矩形；这里改的是**脸层自己的
   * 像素**，所以除眼白外每一点都不变，边缘自然无缝。只在需要遮罩的素材上构建一次。
   */
  function eyeMaskImage(rig) {
    if (state.eyeMask && state.eyeMask.rig === rig) return state.eyeMask.canvas;
    const spec = (rig.param_layer_map || {}).ParamEyeClose;
    if (!spec || !spec.patch) return null;
    const faceLayer = rig.layers.find((l) => l.name === spec.patch_source);
    const img = faceLayer && state.images.get(faceLayer.src);
    if (!img || !img.complete || !img.naturalWidth) return null;
    const off = document.createElement('canvas');
    off.width = img.naturalWidth;
    off.height = img.naturalHeight;
    const g = off.getContext('2d');
    g.drawImage(img, 0, 0);
    const data = g.getImageData(0, 0, off.width, off.height);
    const px = data.data;
    const color = spec.patch_color || [246, 214, 196];
    for (let i = 0; i < px.length; i += 4) {
      if (px[i] > 215 && px[i + 1] > 215 && px[i + 2] > 215 && px[i + 3] > 0) {
        px[i] = color[0];
        px[i + 1] = color[1];
        px[i + 2] = color[2];
      }
    }
    g.putImageData(data, 0, 0);
    state.eyeMask = { rig, canvas: off };
    return off;
  }

  /** 眨眼遮罩：把"去眼白"的脸层贴在眼睛位置上，透明度跟随闭合度。
   *
   * 有的素材把眼白**烘焙在 face 层里**（合成素材），只压缩眼睛层闭不上——脸层原有的
   * 白色眼球会露出来。这里把"去眼白"的脸层副本贴回眼睛位置，透明度跟随闭合度。
   * 纹理来自已有图层，没有新增素材。
   */
  function drawEyePatch(rig, mats, closure) {
    const spec = (rig.param_layer_map || {}).ParamEyeClose;
    if (!spec || !spec.patch) return;
    const mask = eyeMaskImage(rig);
    const faceLayer = rig.layers.find((l) => l.name === spec.patch_source);
    if (!mask || !faceLayer) return;
    const seen = new Set();
    ctx.save();
    ctx.globalAlpha = Math.min(1, closure * 1.25);
    for (const name of spec.layers || []) {
      const layer = rig.layers.find((l) => l.name === name);
      if (!layer) continue;
      // 同一个包围盒上的眼层（eyelid/eyewhite/irides）只盖一次
      const key = layer.box.join(',');
      if (seen.has(key)) continue;
      seen.add(key);
      const pts = deformLayer(layer, mats);
      const cols = layer.cols;
      const rows = layer.rows;
      const d00 = pts[0];
      const d10 = pts[cols];
      const d11 = pts[(rows + 1) * (cols + 1) - 1];
      const d01 = pts[rows * (cols + 1)];
      // 源矩形 = 该眼层包围盒在脸层图里的位置（脸层自己的像素坐标）
      const sx0 = Math.max(0, layer.box[0] - faceLayer.box[0]);
      const sy0 = Math.max(0, layer.box[1] - faceLayer.box[1]);
      const sx1 = Math.min(mask.width, layer.box[2] - faceLayer.box[0]);
      const sy1 = Math.min(mask.height, layer.box[3] - faceLayer.box[1]);
      if (sx1 <= sx0 || sy1 <= sy0) continue;
      drawQuad(mask, [sx0, sy0], [sx1, sy0], [sx1, sy1], [sx0, sy1], d00, d10, d11, d01);
    }
    ctx.restore();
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
    if (state.bg === 'video') {
      // 录制背景：上暖下冷的浅色渐变，人物和分层边缘保持干净、不抢对比
      const g = ctx.createLinearGradient(0, 0, 0, h);
      g.addColorStop(0, '#fbf7f3');
      g.addColorStop(0.55, '#f0f4fa');
      g.addColorStop(1, '#e2eaf5');
      ctx.fillStyle = g;
      ctx.fillRect(0, 0, w, h);
    } else if (state.bg === 'checker') {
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

  /** 画一帧场景（背景 + 全部图层 + 眨眼遮罩 + 可选骨架）。
   *
   * 实时循环与 ``?video=1`` 录制共用这一段：录制只换"时间/参数从哪来"，
   * 绘制路径完全一致，录出来的画面就是页面上看到的画面。
   */
  function drawScene(rig, mats, params, closure, transparent) {
    if (transparent) {
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.clearRect(0, 0, canvas.width, canvas.height);
    } else {
      paintBackground();
    }
    // 模型坐标 -> 设备像素：后面的图层/骨架/网格都按模型坐标画，缩放由这里统一给
    const rs = state.renderScale || 1;
    const ofs = state.offset || [0, 0];
    ctx.setTransform(rs, 0, 0, rs, ofs[0], ofs[1]);
    const eyeAnchor = eyePatchAnchor(rig);
    const eyeSpec = (rig.param_layer_map || {}).ParamEyeClose || {};
    const squashBlink = !eyeSpec.patch && closure > 0.02;
    for (const layer of rig.layers) {
      if (state.visible.get(layer.name) === false) continue;
      // 眼睛整只烘焙在脸层的素材：眨眼时跳过眼层（只剩虹膜碎块和高光，压扁后会在
      // 闭眼弧线下面多出一道细线），眼睛的像素由下面的"闭眼脸层"统一接管。
      // 注意这里不能 continue：眼层同时也是取消眨眼遮罩的锚点层。
      const hideEye = squashBlink && eyeSpec.layers && eyeSpec.layers.includes(layer.name);
      if (!hideEye) drawLayer(layer, mats, params);
      // 眨眼要盖在**最后一只眼层之后、刘海之前**。两条路：
      //   * 眼白烘焙在脸层（patch=true）→ 贴"去眼白的脸层"遮罩；
      //   * 眼睛整体烘焙在脸层、没有独立眼层（这批 AI 素材）→ 闭眼脸层 + 眼睑弧线。
      if (closure > 0.02 && eyeAnchor === layer.name) {
        if (eyeSpec.patch) drawEyePatch(rig, mats, closure);
        else drawEyeClose(rig, mats, closure);
      }
    }
    if (state.showSkeleton) drawSkeleton(rig, mats);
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
    // 眨眼：眼层纵向压缩，值由状态机写进参数（动作曲线里 ParamEyeClose 恒为 0，
    // 这样切换动作不会把眼睛带成半闭）。暂停时也走这条路径——暂停仍逐帧重画。
    const closure = blinkClosure(now);
    state.blink.last = closure;
    params.ParamEyeClose = closure;
    const mats = boneMatrices(rig, channelsFrom(params, rig));

    drawScene(rig, mats, params, closure);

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
    // 手动眨眼：不管自动节拍在哪，点一下立刻眨一次
    document.getElementById('blink').addEventListener('click', triggerBlink);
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

  /** ?video=1 的初始化：隐藏 UI、固定画布、暴露逐帧渲染接口，不启动 rAF。
   *
   * 录制脚本按帧号调用 ``window.__video.renderFrame(i)`` 后直接读画布像素，
   * 不依赖窗口是否可见、也不依赖显示器的刷新节奏——同一帧号重跑结果一致。
   */
  function setupVideoMode(rig) {
    document.body.classList.add('video-mode');
    state.bg = 'video';
    state.playing = false;
    state.showSkeleton = false;
    state.showGrid = false;
    state.motion = 'idle';
    state.speed = 1;
    state.amp = 1;
    // 人物素材本身左右几乎顶边（手到画布边只剩 8px），成片再缩 4% 并居中，
    // 四周留约 29px 安全边，手机上圆角/安全区不会切到手。
    const fit = 0.96;
    state.renderScale = (VIDEO.width / rig.canvas[0]) * fit;
    state.offset = [
      Math.round((VIDEO.width - rig.canvas[0] * state.renderScale) / 2),
      Math.round((VIDEO.height - rig.canvas[1] * state.renderScale) / 2),
    ];
    canvas.width = VIDEO.width;
    canvas.height = VIDEO.height;
    canvas.style.width = `${VIDEO.width}px`;
    canvas.style.height = `${VIDEO.height}px`;
    for (const layer of rig.layers) state.visible.set(layer.name, true);
    window.__player = state;
    window.__video = {
      spec: {
        width: VIDEO.width,
        height: VIDEO.height,
        fps: VIDEO.fps,
        frames: VIDEO.frames,
        duration_s: VIDEO.frames / VIDEO.fps,
        segments: VIDEO.segments,
        blinks: VIDEO.blinks,
        wave: VIDEO.wave,
        background: 'linear-gradient(#fbf7f3 → #f0f4fa → #e2eaf5)',
      },
      /** 渲染第 index 帧（0..frames-1），返回该帧姿态读数。 */
      /** transparent=true 时不画渐变背景，用于导出透明 WebM。 */
      renderFrame(index, transparent) { return renderVideoFrame(index / VIDEO.fps, transparent); },
    };
    // 先渲染首帧：抓帧脚本连上来时画布已经是完整画面
    renderVideoFrame(0);
    document.title = `Pygmalion Studio · video ${VIDEO.width}×${VIDEO.height} @${VIDEO.fps}fps`;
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
      if (VIDEO_MODE) return;   // 录制模式画布固定 1080×1920，不跟随窗口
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

    if (VIDEO_MODE) {
      setupVideoMode(rig);
      return;
    }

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
    // 眨眼探针：次数 / 当前闭合度 / 距离下次自动眨眼的时间（毫秒）
    state.blinkInfo = () => ({
      count: state.blink.count,
      closure: Math.round(state.blink.last * 1000) / 1000,
      next_in_ms: Math.max(0, Math.round(state.blink.nextAt - performance.now())),
    });
    window.__player = state;
    scheduleBlink(performance.now());
    requestAnimationFrame(frame);
  }

  boot();
})();
