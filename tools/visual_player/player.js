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
   *   * ``geometry``——改**形变网格的纵向尺寸**（眼睛整体变薄，露出下面的皮肤）。
   *
   * ``ParamEyeClose`` 不走这里：闭眼改由眼睑补丁（``drawEyelids``）负责，再叠一层
   * 压扁就是"眼睑下来 + 眼睛还没了一半"的双重效果，半闭帧会明显失真。
   */
  function layerParamScale(rig, layer, params) {
    const map = rig.param_layer_map || {};
    for (const param of Object.keys(map)) {
      if (param === 'ParamEyeClose') continue;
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

  // 一次眨眼：快闭 85ms → 短停 70ms → 慢睁 135ms（合计 290ms）。
  // 参考片逐帧测量（pexels 7298096，30fps）：单次眨眼 176~323ms，闭合沿约为睁开沿
  // 的 0.6 倍，全闭只停 1~2 帧。旧版 70/100/60 是"快睁慢闭"（闭 70ms 里还含线性段），
  // 睁得太急，看起来像被掐断；现在闭快、停短、睁慢，总时长仍在 230~300ms 内。
  // 每段都用正弦缓入缓出（两端斜率为 0），不出现线性速度突变的"机械开合"。
  // 间隔 3~5s 随机；参考片里出现过 **0.75s 间隔的连眨**（双眨眼），按 25% 概率复现。
  const BLINK = { closeMs: 85, holdMs: 70, openMs: 135,
                  gapMinMs: 3000, gapMaxMs: 5000, doubleChance: 0.25,
                  doubleMinMs: 300, doubleMaxMs: 800 };

  /** 缓入缓出（正弦）：两端斜率为 0，闭/睁的起止都不"顿"。 */
  function easeInOut(x) {
    const t = Math.min(1, Math.max(0, x));
    return 0.5 - 0.5 * Math.cos(Math.PI * t);
  }

  // ------------------------------------------------------------ 视频录制时间线

  /** 录制规格（?video=1）。全部是常量：帧号 -> 画面，没有任何实时量。
   *
   *  * 画布 1080×1920（模型坐标 900×1600，等比 1.2 倍），30fps，共 300 帧 = 10.00s；
   *  * 0–1.5s 待机 + 眨眼、1.5–4s 挥手、4–6.5s 转头（左→右）、6.5–10s 跳舞；
   *  * 眨眼时刻固定：开头单眨 + 0.42s 后连眨；两次转头回正各补一次（要求"回正眨一次"）。
   */
  const VIDEO = {
    width: 1080,
    height: 1920,
    fps: 30,
    frames: 300,
    segments: { blink: [0, 1.5], wave: [1.5, 4.0], turn: [4.0, 6.5], dance: [6.5, 10.0] },
    blinks: [0.55, 0.97, 3.05, 5.35, 6.60, 8.30, 9.40],
    // 挥手：抬臂 1.50–1.85s、前臂摆 1.85–3.55s、放下 3.55–4.00s。
    // 前臂周期 0.60s × 1.7s = 2.83 个周期（要求 2–3 个），摆动 ±16°。
    wave: { start: 1.5, raiseEnd: 1.85, swingEnd: 3.55, end: 4.0,
            angle: 74, foreAmp: 16, period: 0.60 },
    // 转头：先左后右，各"转 0.55s → 停 0.35s → 回 0.55s"。
    // 偏航 22°（要求 20–25°）。2D 里**不能靠整头平移**表达偏航：平移 22°≈30px 会把
    // 颈缝直接拉开 30px。这里用"绕颈点滚转 0.30°/deg + 眼睛横向偏移 0.45px/deg"：
    // 头部顶端横移约 20px（≈22° 的视觉位移），而下巴/颈接头几乎不动，颈缝才守得住。
    // 颈部反向 35%、胸部跟随 10%；发层滞后 0.10s、眼睛先行 2 帧；回正末尾补一次眨眼。
    turn: {
      yaw: 22, rollPerDeg: 0.30, eyeDxPerDeg: 0.80,
      neckShare: 0.35, chestShare: 0.10, hairLag: 0.10, eyeLead: 2 / 30,
      actions: [
        { dir: 1, start: 4.00, holdStart: 4.55, holdEnd: 4.95, end: 5.45 },
        { dir: -1, start: 5.50, holdStart: 6.00, holdEnd: 6.30, end: 6.72 },
      ],
    },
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
    if (elapsed < BLINK.closeMs) return easeInOut(elapsed / BLINK.closeMs);
    if (elapsed < BLINK.closeMs + BLINK.holdMs) return 1;
    return 1 - easeInOut((elapsed - BLINK.closeMs - BLINK.holdMs) / BLINK.openMs);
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
      if (ms < BLINK.closeMs) value = easeInOut(ms / BLINK.closeMs);
      else if (ms < BLINK.closeMs + BLINK.holdMs) value = 1;
      else value = 1 - easeInOut((ms - BLINK.closeMs - BLINK.holdMs) / BLINK.openMs);
      closure = Math.max(closure, value);
    }
    return closure;
  }

  /** 视频模式的基础姿态：0–1.5s 待机、1.5–4s 待机 + 挥手、4–6.5s 转头、6.5–10s 跳舞。
   *
   * 6.5s 处按容器的 ``switch_fade_s`` 在**参数层**交叉淡入舞蹈；权重只由 t 决定，
   * 不读 performance.now()，所以同一帧号每次渲染都得到同一组参数。
   */
  function videoParams(rig, t) {
    const idle = paramsAt(rig, 'idle', t);
    if (t < 6.5) return idle;
    const dance = paramsAt(rig, 'dance', t);
    const fade = (rig.container && rig.container.switch_fade_s) || 0.5;
    const w = Math.min(1, (t - 6.5) / fade);
    if (w >= 1) return dance;
    const out = Object.create(null);
    const names = new Set([...Object.keys(idle), ...Object.keys(dance)]);
    for (const param of names) {
      out[param] = (idle[param] || 0) * (1 - w) + (dance[param] || 0) * w;
    }
    return out;
  }

  /** 转头偏航角（度，正=向画面右转）在时刻 t 的值；不在动作区间就返回 0。
   *
   * 每段都是"缓入 → 停 → 缓出"（余弦），两端斜率为 0，起停不顿。
   * 左右两次都由 ``VIDEO.turn.actions`` 描述，时间线一改全改。
   */
  function turnYawAt(t) {
    const spec = VIDEO.turn;
    let yaw = 0;
    for (const a of spec.actions) {
      if (t <= a.start || t >= a.end) continue;
      let k;
      if (t < a.holdStart) {
        k = easeInOut((t - a.start) / (a.holdStart - a.start));
      } else if (t <= a.holdEnd) {
        k = 1;
      } else {
        k = 1 - easeInOut((t - a.holdEnd) / (a.end - a.holdEnd));
      }
      yaw += a.dir * spec.yaw * k;
    }
    return yaw;
  }

  /** 偏航 -> 头部滚转角（度）。 */
  function turnRollDeg(yawDeg) {
    return yawDeg * VIDEO.turn.rollPerDeg;
  }

  /** 头发/眼睛的**层内位移**（模型像素）：发层滞后、眼睛先行+横向偏移。
   *
   * 返回的是"该层该多平移多少"：头部骨骼已经按当前时刻转过，这里补差值。
   *  * 眼睛：``eyeDxPerDeg × yaw(t+lead)`` —— 既给出"眼睛先转"，又给出转头后
   *    五官相对脸皮的横向偏移（2D 里这是最有效的偏航线索）；
   *  * 头发：``(yaw(t-lag) - yaw(t)) × roll × 力臂`` —— 发梢比头部晚 0.1s 到位，
   *    到位置后差值为 0，不会留下错位的缝。前后发层用同一滞后量，避免两层互撕。
   */
  function turnLayerDX(layer, t, rig) {
    const spec = VIDEO.turn;
    const name = String(layer.name || '').toLowerCase();
    const isEye = name.includes('eyelid') || name.includes('eyewhite')
      || name.includes('irides') || name.includes('eye_') || name.startsWith('eye');
    if (isEye) return turnYawAt(t + spec.eyeLead) * spec.eyeDxPerDeg;
    if (!name.includes('hair')) return 0;
    const head = (rig.bones || []).find((b) => b.name === 'head');
    if (!head) return 0;
    const pivot = head.rotation_center || head.pivot;
    const cy = (layer.box[1] + layer.box[3]) / 2;
    const lever = cy - pivot[1];          // 发层中心到颈点的纵向力臂
    const dRoll = (turnYawAt(t - spec.hairLag) - turnYawAt(t)) * spec.rollPerDeg;
    return dRoll * (Math.PI / 180) * lever;
  }

  /** 挥手：在骨骼通道上叠加抬臂与前臂摆动。
   *
   * 不动 rig.json 的参数表（``ParamArmL`` 被夹在 ±6°，改它会影响既有动作与 13 项
   * 验收），而是直接给 ``arm_upper_*``/``arm_forearm_*`` 的 ``rot`` 加角度：
   * 上臂绕肩抬到 74°（60–80° 区间），前臂在抬起后绕肘左右摆 ±16°，2.8 个周期，
   * 最后原路放下。手腕没有独立骨骼，跟着前臂层一起摆。
   *
   * 侧别：这版 rig 的 ``arm_upper_L`` 枢轴 x=600 > 中线 447，是**画面右侧**的手臂。
   */
  function videoChannels(rig, params, t) {
    const channels = channelsFrom(params, rig);
    const addRot = (bone, deg) => {
      if (!hasBone(rig, bone) || !deg) return;
      const ch = channels[bone] || (channels[bone] = { rot: 0, tx: 0, ty: 0 });
      ch.rot += deg;
    };
    const addTX = (bone, px) => {
      if (!hasBone(rig, bone) || !px) return;
      const ch = channels[bone] || (channels[bone] = { rot: 0, tx: 0, ty: 0 });
      ch.tx += px;
    };

    // ---- 挥手 ----
    // 只对"袖子独立成层"的素材启用（AI 立绘：capabilities.wave=true）。合成测试
    // 素材的手臂是独立矩形、没有袖子可拆，75° 时肩部开口是真实可见的腋下开口
    // （见 EXECUTION_LOG 2026-12-19），不启用 wave。
    const wave = VIDEO.wave;
    const waveEnabled = !rig.capabilities || rig.capabilities.wave !== false;
    if (waveEnabled && t >= wave.start && t <= wave.end) {
      let up;   // 0 = 静止，1 = 完全抬起；抬/放两段都用余弦缓动
      if (t < wave.raiseEnd) {
        up = 0.5 - 0.5 * Math.cos(Math.PI * (t - wave.start) / (wave.raiseEnd - wave.start));
      } else if (t <= wave.swingEnd) {
        up = 1;
      } else {
        up = 0.5 + 0.5 * Math.cos(Math.PI * (t - wave.swingEnd) / (wave.end - wave.swingEnd));
      }
      addRot('arm_upper_L', -wave.angle * up);
      // 前臂摆动只在完全抬起后开始；端点处 sin=0，与抬/放衔接处没有跳变
      const swing = t > wave.raiseEnd && t <= wave.swingEnd
        ? Math.sin(2 * Math.PI * (t - wave.raiseEnd) / wave.period) : 0;
      addRot('arm_forearm_L', wave.foreAmp * up * swing);
      // 头微微偏向挥手一侧，避免"只有一只手在动"的机械感
      addRot('head', 2.0 * up);
    }

    // ---- 转头 ----
    const yaw = turnYawAt(t);
    if (yaw) {
      const spec = VIDEO.turn;
      const roll = turnRollDeg(yaw);
      const chestRoll = roll * spec.chestShare;      // 胸部跟随 10%
      const neckRoll = -roll * spec.neckShare;       // 颈部反向 35%
      addRot('chest', chestRoll);
      addRot('neck', neckRoll);
      // 头骨补回颈部/胸部带走的量：净滚转仍是 roll，头不会跟着脖子一起歪
      addRot('head', roll - chestRoll - neckRoll);
    }
    return channels;
  }

  /** 渲染视频的一帧（t 为秒）。返回本帧的姿态读数，供录制脚本逐帧核对。
   *
   * ``closureOverride`` 只给验收脚本用：在同一时刻强制指定闭合度，用来把
   * "睁 / 半闭 / 全闭"三帧钉在同一姿态上比像素（默认仍走固定眨眼表）。
   */
  function renderVideoFrame(t, transparent, closureOverride) {
    const rig = state.rig;
    const params = videoParams(rig, t);
    const closure = closureOverride === undefined || closureOverride === null
      ? videoBlink(t) : Math.min(1, Math.max(0, closureOverride));
    state.time = t;
    state.blink.last = closure;
    params.ParamEyeClose = closure;
    const channels = videoChannels(rig, params, t);
    const mats = boneMatrices(rig, channels);
    state.layerTurnDX = (layer) => turnLayerDX(layer, t, rig);
    drawScene(rig, mats, params, closure, transparent);
    state.lastParams = params;
    const round = (v) => Math.round(v * 1000) / 1000;
    return {
      time: round(t),
      closure: round(closure),
      arm_upper_deg: round((channels.arm_upper_L && channels.arm_upper_L.rot) || 0),
      arm_forearm_deg: round((channels.arm_forearm_L && channels.arm_forearm_L.rot) || 0),
      turn_yaw_deg: round(turnYawAt(t)),
      head_roll_deg: round(turnRollDeg(turnYawAt(t))),
      neck_deg: round((channels.neck && channels.neck.rot) || 0),
      chest_deg: round((channels.chest && channels.chest.rot) || 0),
    };
  }

  /** 正向运动学：父先子后，得到每根骨骼的 world 矩阵。 */
  function hasBone(rig, name) {
    return (rig.bones || []).some((b) => b.name === name);
  }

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

  /** 把目标多边形沿**每条边的法向**外扩 grow 个模型像素（斜接外扩）。
   *
   * 之前是按质心做径向放大：顶点离质心越远、外扩方向偏离边法向越多，长边中点
   * 实际只扩到 grow·cosθ。30px 见方的格子在抬臂时是细长梯形，长边中点只扩出
   * 约 0.7 设备像素，盖不住 clip 抗锯齿的 ±0.5px 过渡带，前臂上就出现一条
   * alpha≈244 的浅色竖线（实测 x=747 一列贯穿 100+ 行）。按法向斜接后每条边
   * 都实扩 grow，缝才会真正被相邻格盖住。
   *
   * 斜接长度按 1/cos(半角) 放大，尖角处夹到 4 倍，避免退化三角形拉出长刺。
   */
  function offsetPolygon(pts, grow) {
    const n = pts.length;
    let area = 0;
    for (let i = 0; i < n; i++) {
      const p = pts[i];
      const q = pts[(i + 1) % n];
      area += p[0] * q[1] - q[0] * p[1];
    }
    const sign = area >= 0 ? 1 : -1;
    const norms = [];
    for (let i = 0; i < n; i++) {
      const p = pts[i];
      const q = pts[(i + 1) % n];
      const dx = q[0] - p[0];
      const dy = q[1] - p[1];
      const len = Math.hypot(dx, dy) || 1;
      norms.push([(sign * dy) / len, (-sign * dx) / len]);
    }
    const out = new Array(n);
    for (let i = 0; i < n; i++) {
      const prev = norms[(i - 1 + n) % n];
      const next = norms[i];
      let bx = prev[0] + next[0];
      let by = prev[1] + next[1];
      const bl = Math.hypot(bx, by);
      if (bl < 1e-6) {
        out[i] = [pts[i][0] + next[0] * grow, pts[i][1] + next[1] * grow];
        continue;
      }
      bx /= bl;
      by /= bl;
      const cosHalf = Math.max(0.25, bx * next[0] + by * next[1]);
      const k = grow / cosHalf;
      out[i] = [pts[i][0] + bx * k, pts[i][1] + by * k];
    }
    return out;
  }

  /** 把源图上的四边形 (s00,s10,s11,s01) 贴到目标四边形 (d00,d10,d11,d01)。
   *
   * 同一网格单元的上下两个三角形合成一个四边形：**一次 clip + 一次
   * drawImage**，每格绘制调用从 2 次降到 1 次（整层调用数减半）。四边形在
   * LBS 下一般不是严格平行四边形，仿射矩阵由 (s00,s10,s01)→(d00,d10,d01)
   * 三点定出（与拆分时上三角的取法完全相同），d11 只参与裁剪路径，所以格与
   * 格的边界仍是真实形变后的顶点位置，不会因为合并而错位或撕裂。
   */
  /** 一个单元要画的源矩形，四周各多留 1 个源像素。
   *
   * clip 已经按 ``SEAM`` 外扩，但 ``drawImage`` 只画这个源矩形：只用 floor/ceil
   * 收边时，内容超出格边界最多 1px，而格边界落在设备像素中间（1080/900 缩放后
   * 边界在 783.44 这种位置），该像素两侧各只有约 56% 覆盖，合成后 alpha≈202，
   * 前臂上就是一条 4% 透白的竖线（实测 x=783/819/868 三列贯穿上百行，把 SEAM
   * 从 1 加到 20 都不变——因为多出来的 clip 区域没有内容可画）。
   * 多留 1px 才让外扩真正有内容；源/目标用同一套坐标，1px 余量不会错位。
   */
  function cellSourceRect(img, xs, ys) {
    // 取**全部**角点：四边形 4 个角（s00/s10/s11/s01）逐个参与包围盒；只取前
    // 3 个点在斜交的自定义网格（袖子）上会漏掉第 4 个角，源矩形被截掉一块，
    // 格边露出一条 1~2px 的透明缝/灰线。
    const sx0 = Math.max(0, Math.floor(Math.min(...xs)) - 1);
    const sy0 = Math.max(0, Math.floor(Math.min(...ys)) - 1);
    const sx1 = Math.min(img.width, Math.ceil(Math.max(...xs)) + 1);
    const sy1 = Math.min(img.height, Math.ceil(Math.max(...ys)) + 1);
    return [sx0, sy0, sx1, sy1];
  }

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
    const [q0, q1, q2] = offsetPolygon([d0, d1, d2], seamGrow());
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
    const [sx0, sy0, sx1, sy1] = cellSourceRect(
      img, [s0[0], s1[0], s2[0]], [s0[1], s1[1], s2[1]]);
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

    // 目标四边形沿四条边的法向外扩，避免相邻单元之间出现 1px 透明缝
    const [q0, q1, q2, q3] = offsetPolygon([d00, d10, d11, d01], seamGrow());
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
    const [sx0, sy0, sx1, sy1] = cellSourceRect(
      img, [s00[0], s10[0], s11[0], s01[0]], [s00[1], s10[1], s11[1], s01[1]]);
    if (sx1 > sx0 && sy1 > sy0) {
      ctx.drawImage(img, sx0, sy0, sx1 - sx0, sy1 - sy0, sx0, sy0, sx1 - sx0, sy1 - sy0);
    }
    ctx.restore();
  }

  function drawLayer(layer, mats, params, turnDX) {
    const img = state.images.get(layer.src);
    if (!img || !img.complete) return;
    const pts = deformLayer(layer, mats);
    if (turnDX) {
      // 转头是 2D 近似：偏航表现为横向位移。发层滞后、眼睛先行都只是"同一张网格
      // 再多平移几像素"，所以在蒙皮之后统一加，不污染骨骼矩阵与权重。
      for (let p = 0; p < pts.length; p++) pts[p][0] += turnDX;
    }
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
        const k01 = k00 + cols + 1;
        // 四个角各自的源坐标必须逐顶点取（不是"矩形四角"）：袖子这类自定义
        // 网格的顶点行列是斜交的（沿袖窿切线对齐），用 (u0,v0)-(u1,v1) 矩形
        // 会按错误对应关系贴图，静止姿态就把袖子画歪、露出袖口灰边。规则网格
        // 下 us/vs 在行列方向线性，逐顶点取与旧写法完全等价。
        const s00 = [us[k00], vs[k00]];
        const s10 = [us[k10], vs[k10]];
        const s11 = [us[k11], vs[k11]];
        const s01 = [us[k01], vs[k01]];
        // 只有 4 个角仍是平行四边形时，才能用 (s00,s10,s01) 三点仿射一次画完：
        // 此时 d11 落在仿射映射内，内容覆盖与裁剪路径一致。LBS 跨权重带的格子会
        // 被拉成梯形，第 4 个角跑到仿射映射之外，那块就拿不到纹理，露出背景
        // （实测抬臂 74° 时前臂上一串 1px 白缝、头发上出现楔形缺口）。
        // 这种格子退回两个三角形各画一次：每个三角形都严格仿射，不会漏。
        const skew = Math.hypot(p0[0] + p2[0] - p1[0] - p3[0], p0[1] + p2[1] - p1[1] - p3[1]) / 2;
        if (skew * (state.renderScale || 1) > 0.2) {
          drawTriangle(img, s00, s10, s11, p0, p1, p2);
          drawTriangle(img, s00, s11, s01, p0, p2, p3);
        } else {
          drawQuad(img, s00, s10, s11, s01, p0, p1, p2, p3);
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

  // ------------------------------------------------------------ 眼睑（闭眼）

  /** 左右两只眼的定位框：把 ``ParamEyeClose`` 列出的眼层框按 x 分两簇后取并集。
   *
   * 图层框只用来**定位**，不当"眼睛大小"：这批素材里有几层是 amodal 外扩过的
   * （生成素材的 ``eyewhite_right`` 框是 29×71，实际像素只占中间一条），框比眼睛
   * 大好几倍。真正的眼裂由下面的像素分析定，眼睑几何跟着眼裂走。
   */
  function eyeClusters(rig) {
    const spec = (rig.param_layer_map || {}).ParamEyeClose || {};
    const raw = [];
    for (const name of spec.layers || []) {
      const layer = rig.layers.find((l) => l.name === name);
      if (!layer) continue;
      // 泪层的框往下伸到眼睛下方，混进来会把"最低那段眼白"引到泪阜上（实测闭眼补丁
      // 落到眼睛下面、眼睛仍然睁着）。眼裂只由真正的眼层定位。
      if (/^tear/i.test(name)) continue;
      if (!raw.some((b) => b[0] === layer.box[0] && b[1] === layer.box[1]
                         && b[2] === layer.box[2] && b[3] === layer.box[3])) {
        raw.push(layer.box.slice());
      }
    }
    if (raw.length < 2) return [];
    const centers = raw.map((b) => (b[0] + b[2]) / 2).sort((a, b) => a - b);
    let split = (centers[0] + centers[centers.length - 1]) / 2;
    let gap = -1;
    for (let i = 1; i < centers.length; i += 1) {
      if (centers[i] - centers[i - 1] > gap) {
        gap = centers[i] - centers[i - 1];
        split = (centers[i] + centers[i - 1]) / 2;
      }
    }
    const groups = [[], []];
    for (const b of raw) groups[(b[0] + b[2]) / 2 < split ? 0 : 1].push(b);
    return groups.filter((g) => g.length).map((g) => [
      Math.min(...g.map((b) => b[0])), Math.min(...g.map((b) => b[1])),
      Math.max(...g.map((b) => b[2])), Math.max(...g.map((b) => b[3])),
    ]);
  }

  /** 眼区合成图：face + 眼层（不含泪层、不含刘海层）在眼框内的像素。
   *
   * 这批素材把一只眼睛拆到了两处：face 层带下半只眼，``eyes_*`` 层带上半只眼与
   * 睫毛线，只看任何一层都拼不出完整眼裂，所以先合成一份再看。
   */
  function eyeComposite(rig, spec, faceLayer, pad) {
    const w = pad[2] - pad[0];
    const h = pad[3] - pad[1];
    if (w < 6 || h < 5) return null;
    const cv = document.createElement('canvas');
    cv.width = w;
    cv.height = h;
    const g = cv.getContext('2d', { willReadFrequently: true });
    const hv = document.createElement('canvas');
    hv.width = w;
    hv.height = h;
    const hg = hv.getContext('2d', { willReadFrequently: true });
    for (const layer of rig.layers) {
      const isFace = layer === faceLayer;
      const isEye = (spec.layers || []).includes(layer.name) && !/^tear/i.test(layer.name);
      const isHair = /hair/i.test(layer.name);
      if (!isFace && !isEye && !isHair) continue;
      const img = state.images.get(layer.src);
      if (!img || !img.naturalWidth) continue;
      if (isHair) hg.drawImage(img, layer.box[0] - pad[0], layer.box[1] - pad[1]);
      if (isFace || isEye) g.drawImage(img, layer.box[0] - pad[0], layer.box[1] - pad[1]);
    }
    const hairData = hg.getImageData(0, 0, w, h).data;
    const hair = new Uint8Array(w * h);
    for (let i = 0; i < w * h; i += 1) hair[i] = hairData[i * 4 + 3] > 96 ? 1 : 0;
    return { w, h, data: g.getImageData(0, 0, w, h).data, hair };
  }

  /** 眼裂遮罩：在眼区合成图上**逐列自下而上**找出"眼白/虹膜"那一段，再吃掉紧邻睫毛。
   *
   * 为什么自下而上：眼睛上方紧贴刘海（亮灰或藏蓝），自上而下第一个"非皮肤"像素
   * 经常落在发丝上——旧版正是在这里把刘海发梢刷成了 2~3px 皮肤小斑。眼睛下方一定
   * 是皮肤，从下往上第一段"眼白/虹膜"就是眼睛本身，天然不会碰到眉毛和头发。
   *
   * 遮罩只用于"闭眼补丁盖哪里"，不改 face 图上的任何像素。
   */
  function apertureMask(comp, box, skin, patch) {
    const { w, h, data } = comp;
    const hair = comp.hair;
    const interior = new Uint8Array(w * h);
    const lash = new Uint8Array(w * h);
    const lumOf = new Float32Array(w * h);
    for (let i = 0; i < w * h; i += 1) {
      const o = i * 4;
      const r = data[o];
      const g = data[o + 1];
      const b = data[o + 2];
      const lum = 0.299 * r + 0.587 * g + 0.114 * b;
      const sat = Math.max(r, g, b) - Math.min(r, g, b);
      lumOf[i] = lum;
      if (data[o + 3] < 128) continue;
      // 眼白：亮且偏冷（暖白是发丝高光）；虹膜：暗且偏蓝
      if ((lum > 185 && b >= r - 5 && sat < 48) || (lum < 150 && b > r + 8)) interior[i] = 1;
      // 睫毛：暖暗（红棕）或近黑
      if ((r > b + 10 && lum < 145) || lum < 90) lash[i] = 1;
    }

    const mask = new Uint8Array(w * h);
    const spanTop = new Float32Array(w).fill(-1);
    const spanBot = new Float32Array(w).fill(-1);
    for (let x = 0; x < w; x += 1) {
      const runs = [];
      let start = -1;
      for (let y = 0; y < h; y += 1) {
        const on = interior[y * w + x] === 1;
        if (on && start < 0) start = y;
        else if (!on && start >= 0) {
          if (y - start >= 3) runs.push([start, y - 1]);
          start = -1;
        }
      }
      if (start >= 0 && h - start >= 3) runs.push([start, h - 1]);
      if (!runs.length) continue;
      const [t0, b0] = runs[runs.length - 1];   // 最低的那一段 = 眼睛
      let top = t0;
      let bot = b0;
      while (top > 0 && lash[(top - 1) * w + x]) top -= 1;
      while (bot < h - 1 && lash[(bot + 1) * w + x]) bot += 1;
      spanTop[x] = top;
      spanBot[x] = bot;
    }
    if (!patch) {
      // AI 素材：眼层把刘海也框进来了，颜色分类又不可靠（虹膜是灰蓝、发丝是藏蓝，
      // 两者色距很小，闭运算也拼不回整只眼）。改用最稳的结构先验：**眼睛在眼框的
      // 下半部**——刘海从上方垂下只占上半。补丁只取下半部的非皮肤像素，天然避开
      // 刘海与眉毛；刘海层（hair_front）画在补丁之上，碰到发梢也会被重新盖住。
      const yFrom = Math.round(h * 0.42);
      for (let y = yFrom; y < h; y += 1) {
        for (let x = 0; x < w; x += 1) {
          const idx = y * w + x;
          const o = idx * 4;
          if (data[o + 3] < 128) continue;
          if (Math.abs(data[o] - skin[0]) + Math.abs(data[o + 1] - skin[1])
              + Math.abs(data[o + 2] - skin[2]) <= 45) continue;
          mask[idx] = 1;
        }
      }
    } else {
      // 合成素材：眼白/虹膜与皮肤色差分明，逐列扫描出来最准
      for (let x = 0; x < w; x += 1) {
        if (spanBot[x] < 0) continue;
        for (let y = Math.max(0, Math.floor(spanTop[x])); y <= Math.min(h - 1, Math.ceil(spanBot[x])); y += 1) {
          mask[y * w + x] = 1;
        }
      }
      // 这版素材的眼是"带墨线描边的圆角矩形"：逐列扫描只到描边内侧，闭眼后会剩一圈
      // 眼线与描边（"眼周淡描边"）。从眼睛本体出发，沿**非皮肤**像素做 8 邻域连通扩张，
      // 把描边连同它的抗锯齿一起并进掩膜；扩张遇皮肤即停——眉毛、头发与眼睛之间隔着
      // 皮肤，因此不会被吞进来。
      const notSkin = new Uint8Array(w * h);
      for (let i = 0; i < w * h; i += 1) {
        const o = i * 4;
        if (data[o + 3] < 128) continue;
        if (Math.abs(data[o] - skin[0]) + Math.abs(data[o + 1] - skin[1])
            + Math.abs(data[o + 2] - skin[2]) > 34) notSkin[i] = 1;
      }
      const queue = [];
      for (let i = 0; i < w * h; i += 1) if (mask[i]) queue.push(i);
      for (let head = 0; head < queue.length; head += 1) {
        const p = queue[head];
        const px = p % w;
        const py = (p - px) / w;
        for (let dy = -1; dy <= 1; dy += 1) {
          for (let dx = -1; dx <= 1; dx += 1) {
            if (!dx && !dy) continue;
            const nx = px + dx;
            const ny = py + dy;
            if (nx < 0 || ny < 0 || nx >= w || ny >= h) continue;
            const q = ny * w + nx;
            if (mask[q] || !notSkin[q]) continue;
            mask[q] = 1;
            queue.push(q);
          }
        }
      }
    }

    // 眼白与虹膜之间常被一道 2~3px 的深色（虹膜外圈 / 内睫毛）隔开，两个块各成一体。
    // 先做一次闭运算把这道缝补上，再取最大连通块，否则"眼白那一半"会被当碎块丢掉
    // （实测掩膜只剩虹膜那一块，闭眼时眼睛只闭了三分之二）。
    const morph2 = (srcArr, grow) => {
      const out = new Uint8Array(w * h);
      for (let y = 0; y < h; y += 1) {
        for (let x = 0; x < w; x += 1) {
          if (grow) {
            if (!srcArr[y * w + x]) continue;
            for (let dy = -2; dy <= 2; dy += 1) {
              const ny = y + dy;
              if (ny < 0 || ny >= h) continue;
              for (let dx = -2; dx <= 2; dx += 1) {
                const nx = x + dx;
                if (nx < 0 || nx >= w) continue;
                out[ny * w + nx] = 1;
              }
            }
            continue;
          }
          // 腐蚀：5×5 邻域必须全是前景
          let ok = 1;
          for (let dy = -2; dy <= 2 && ok; dy += 1) {
            const ny = y + dy;
            if (ny < 0 || ny >= h) { ok = 0; break; }
            for (let dx = -2; dx <= 2 && ok; dx += 1) {
              const nx = x + dx;
              if (nx < 0 || nx >= w || !srcArr[ny * w + nx]) ok = 0;
            }
          }
          if (ok) out[y * w + x] = 1;
        }
      }
      return out;
    };
    // 合成素材的掩膜已经是"眼睛本体 + 描边"的单个连通块，5×5 闭运算的腐蚀会把
    // 1~2px 的描边重新削掉，所以只有 AI 素材走闭运算。
    const merged = patch ? mask : morph2(morph2(mask, true), false);

    // 只保留最大连通块：发丝上偶尔也会出现一小段"眼白"，别把它算进眼睛
    const label = new Int32Array(w * h).fill(-1);
    const stack = [];
    let best = -1;
    let bestSize = 0;
    let nextLabel = 0;
    for (let s = 0; s < w * h; s += 1) {
      if (!merged[s] || label[s] >= 0) continue;
      const id = nextLabel;
      nextLabel += 1;
      stack.length = 0;
      stack.push(s);
      label[s] = id;
      let size = 0;
      while (stack.length) {
        const p = stack.pop();
        size += 1;
        const px = p % w;
        const py = (p - px) / w;
        for (let dy = -1; dy <= 1; dy += 1) {
          for (let dx = -1; dx <= 1; dx += 1) {
            if (!dx && !dy) continue;
            const nx = px + dx;
            const ny = py + dy;
            if (nx < 0 || ny < 0 || nx >= w || ny >= h) continue;
            const q = ny * w + nx;
            if (!merged[q] || label[q] >= 0) continue;
            label[q] = id;
            stack.push(q);
          }
        }
      }
      if (size > bestSize) {
        bestSize = size;
        best = id;
      }
    }
    if (best < 0 || bestSize < 24) return null;
    const only = new Uint8Array(w * h);
    for (let i = 0; i < w * h; i += 1) if (label[i] === best) only[i] = 1;


    // 外扩 1px 吃掉边缘抗锯齿；只放 1px 是因为眉毛离眼睛只有 2~3px
    const grown = new Uint8Array(w * h);
    for (let y = 0; y < h; y += 1) {
      for (let x = 0; x < w; x += 1) {
        if (!only[y * w + x]) continue;
        for (let dy = -1; dy <= 1; dy += 1) {
          for (let dx = -1; dx <= 1; dx += 1) {
            const nx = x + dx;
            const ny = y + dy;
            if (nx < 0 || ny < 0 || nx >= w || ny >= h) continue;
            grown[ny * w + nx] = 1;
          }
        }
      }
    }

    // 注意：这里**不做**"偏蓝深色 = 发丝"的排除。虹膜本身就是藏蓝深色，排掉它会在
    // 闭眼帧里留下一个空心眼圈；发丝在逐列扫描时已经被"最低那段眼白/虹膜"挡在外面。
    let bx0 = w;
    let by0 = h;
    let bx1 = -1;
    let by1 = -1;
    let area = 0;
    let inkR = 0;
    let inkG = 0;
    let inkB = 0;
    let inkN = 0;
    for (let y = 0; y < h; y += 1) {
      for (let x = 0; x < w; x += 1) {
        const idx = y * w + x;
        if (!grown[idx]) continue;
        const o = idx * 4;
        area += 1;
        if (x < bx0) bx0 = x;
        if (x > bx1) bx1 = x;
        if (y < by0) by0 = y;
        if (y > by1) by1 = y;
        if (lumOf[idx] < 72) {
          inkR += data[o];
          inkG += data[o + 1];
          inkB += data[o + 2];
          inkN += 1;
        }
      }
    }
    if (area < 24 || bx1 < bx0) return null;

    const ew = bx1 - bx0 + 1;
    const eh = by1 - by0 + 1;
    const mass = new Uint8Array(ew * eh);
    const top = new Float32Array(ew).fill(-1);
    const bottom = new Float32Array(ew).fill(-1);
    for (let x = 0; x < ew; x += 1) {
      for (let y = 0; y < eh; y += 1) {
        if (!grown[(y + by0) * w + (x + bx0)]) continue;
        mass[y * ew + x] = 1;
        if (top[x] < 0) top[x] = y;
        bottom[x] = y;
      }
    }
    // 空列用左右邻居补齐；上下沿各做两遍 3 抽头平滑，眼睑线不能是锯齿
    const fillEmpty = (arr) => {
      let last = -1;
      for (let x = 0; x < ew; x += 1) {
        if (arr[x] >= 0) last = arr[x];
        else if (last >= 0) arr[x] = last;
      }
      last = -1;
      for (let x = ew - 1; x >= 0; x -= 1) {
        if (arr[x] >= 0) last = arr[x];
        else if (last >= 0) arr[x] = last;
      }
    };
    const smooth = (arr) => {
      const out = arr.slice();
      for (let x = 1; x < ew - 1; x += 1) {
        out[x] = (arr[x - 1] + 2 * arr[x] + arr[x + 1]) / 4;
      }
      return out;
    };
    fillEmpty(top);
    fillEmpty(bottom);
    let topS = top;
    let botS = bottom;
    for (let pass = 0; pass < 2; pass += 1) {
      topS = smooth(topS);
      botS = smooth(botS);
    }

    // 皮肤填充色：**逐列上下夹逼插值**。掩膜外的皮肤像素里，取每列最近的"上方皮肤"
    // 和"下方皮肤"，按纵向距离线性插值。
    // 用单一的"脸颊平均色"会在渲染色调有纵向渐变的脸上留下一个可见方块（实测补丁比
    // 周围亮 15 个单位）；最近邻 BFS 也偏一边（整块被上方的浅色皮肤带跑）。上下插值
    // 出来的颜色在上下边界上与周围完全连续。
    const fillAll = new Uint8ClampedArray(w * h * 3);
    const isSrc = new Uint8Array(w * h);
    for (let y = 0; y < h; y += 1) {
      for (let x = 0; x < w; x += 1) {
        const idx = y * w + x;
        if (grown[idx]) continue;
        const o = idx * 4;
        if (data[o + 3] < 200) continue;
        if (Math.abs(data[o] - skin[0]) + Math.abs(data[o + 1] - skin[1])
            + Math.abs(data[o + 2] - skin[2]) > 34) continue;
        isSrc[idx] = 1;
      }
    }
    for (let x = 0; x < w; x += 1) {
      const aboveY = new Int32Array(h).fill(-1);
      const belowY = new Int32Array(h).fill(-1);
      let last = -1;
      for (let y = 0; y < h; y += 1) {
        if (isSrc[y * w + x]) last = y;
        aboveY[y] = last;
      }
      last = -1;
      for (let y = h - 1; y >= 0; y -= 1) {
        if (isSrc[y * w + x]) last = y;
        belowY[y] = last;
      }
      for (let y = 0; y < h; y += 1) {
        const idx = y * w + x;
        if (!grown[idx]) continue;
        const up = aboveY[y];
        const dn = belowY[y];
        const o = idx * 4;
        let r2;
        let g2;
        let b2;
        if (up >= 0 && dn >= 0 && dn > up) {
          const t = (y - up) / (dn - up);
          const a = up * w + x;
          const c = dn * w + x;
          r2 = data[a * 4] * (1 - t) + data[c * 4] * t;
          g2 = data[a * 4 + 1] * (1 - t) + data[c * 4 + 1] * t;
          b2 = data[a * 4 + 2] * (1 - t) + data[c * 4 + 2] * t;
        } else if (up >= 0 || dn >= 0) {
          const src2 = (up >= 0 ? up : dn) * w + x;
          r2 = data[src2 * 4];
          g2 = data[src2 * 4 + 1];
          b2 = data[src2 * 4 + 2];
        } else {
          r2 = skin[0];
          g2 = skin[1];
          b2 = skin[2];
        }
        fillAll[idx * 3] = r2;
        fillAll[idx * 3 + 1] = g2;
        fillAll[idx * 3 + 2] = b2;
      }
    }
    for (let i = 0; i < w * h; i += 1) {
      if (fillAll[i * 3] || fillAll[i * 3 + 1] || fillAll[i * 3 + 2]) continue;
      if (!grown[i]) continue;
      fillAll[i * 3] = skin[0];
      fillAll[i * 3 + 1] = skin[1];
      fillAll[i * 3 + 2] = skin[2];
    }

    const ink = inkN
      ? [Math.round(inkR / inkN), Math.round(inkG / inkN), Math.round(inkB / inkN)]
      : [38, 30, 38];
    const fill = new Uint8ClampedArray(ew * eh * 3);
    for (let y = 0; y < eh; y += 1) {
      for (let x = 0; x < ew; x += 1) {
        const src = ((y + by0) * w + (x + bx0)) * 3;
        const dst = (y * ew + x) * 3;
        fill[dst] = fillAll[src];
        fill[dst + 1] = fillAll[src + 1];
        fill[dst + 2] = fillAll[src + 2];
      }
    }
    return {
      box: [bx0 + box[0], by0 + box[1], bx1 + 1 + box[0], by1 + 1 + box[1]],
      w: ew,
      h: eh,
      mass,
      top: topS,
      bottom: botS,
      ink,
      skin,
      fill,
      area,
      spanTop: Array.from(spanTop),
      spanBot: Array.from(spanBot),
    };
  }

  /** 建一次两只眼的眼裂几何（按 rig 缓存）。全部从现有素材像素派生，不新增素材。 */
  function buildEyelids(rig) {
    if (state.eyelids && state.eyelids.rig === rig) return state.eyelids;
    state.eyelids = null;
    const spec = (rig.param_layer_map || {}).ParamEyeClose || {};
    const faceLayer = rig.layers.find((l) => l.name === (spec.patch_source || 'face'));
    if (!faceLayer) return null;
    const face = faceCanvas(rig, faceLayer);
    if (!face) return null;
    const eyes = [];
    for (const box of eyeClusters(rig)) {
      // 眼框四周留 3px：眼层贴着眼睛，只留 1px 会把补丁裁在框边上
      const pad = [box[0] - 3, box[1] - 3, box[2] + 3, box[3] + 3];
      const skin = skinColorAt(face, faceLayer, pad);
      const comp = eyeComposite(rig, spec, faceLayer, pad);
      if (!comp) continue;
      const eye = apertureMask(comp, pad, skin, !!spec.patch);
      if (!eye) continue;
      eye.comp = comp;
      eye.pad = pad;
      const cv = document.createElement('canvas');
      cv.width = eye.w + 2;
      cv.height = eye.h + 2;
      eye.canvas = cv;
      eye.ctx = cv.getContext('2d', { willReadFrequently: true });
      eye.image = eye.ctx.createImageData(eye.w + 2, eye.h + 2);
      eyes.push(eye);
    }
    if (!eyes.length) return null;
    state.eyelids = { rig, faceLayer, eyes };
    return state.eyelids;
  }

  /** 把一只眼当前闭合度画进它自己的小画布（尺寸 = 眼裂包围盒）。
   *
   * 单列地推：上眼睑沿从眼裂顶下滑到 ``closed``，下眼睑从眼裂底上抬到同一条线，
   * 闭合度 1 时两者汇成一条线（眼裂面积 0）。被盖住的部分填眼周皮肤色，沿眼睑线
   * 补 2.5px 的淡阴影和一条两端收细的睫毛弧线——阴影与睫毛墨色都取自本素材。
   */
  function rasterEyelid(eye, closure) {
    const c = Math.min(1, Math.max(0, closure));
    if (c <= 0.004) return null;
    const { w, h, top, bottom, mass, fill, image, ctx } = eye;
    // 补丁画布四周多留 1px 透明边（OX/OY）：贴图时裁剪quad正好压在画布最外圈，
    // 最外圈若有内容就会被裁掉一半、和下面的眼线混成一条 1px 灰线。
    const OX = 1;
    const OY = 1;
    const cw = w + 2;
    const px = image.data;
    px.fill(0);
    const reach = 3;                       // 阴影宽（px）
    for (let x = 0; x < w; x += 1) {
      const t0 = top[x];
      const b0 = bottom[x];
      if (t0 < 0) continue;
      const span = b0 - t0;
      if (span < 1.5) continue;
      // 闭眼位置：靠眼裂下部（0.70），中间比两端高 0.04——闭眼时睑缘几乎是平的，
      // 只在中段微微上弓；之前 0.12 的下凹弓看起来像"笑眼"，不像自然闭眼。
      const closed = t0 + span * (0.70 - 0.04 * Math.sin(Math.PI * (x + 0.5) / w));
      const lidY = t0 + (closed - t0) * c;
      const botY = b0 - (b0 - closed) * c;
      const yFrom = Math.max(0, Math.floor(t0) - 1);
      const yTo = Math.min(h, Math.ceil(b0) + 2);
      for (let y = yFrom; y < yTo; y += 1) {
        const idx = y * w + x;
        if (!mass[idx]) continue;
        const yc = y + 0.5;
        // 上眼睑覆盖 lidY 以上，下眼睑覆盖 botY 以下；两者并集
        const cover = Math.max(lidY - yc, yc - botY);
        if (cover <= -0.5) continue;
        const alpha = Math.min(1, cover + 0.5);
        // 眼睑线两侧 2px 轻微压暗：上眼睑略重、下眼睑更淡，给出眼睑厚度
        const shade = Math.max(0, 1 - Math.abs(yc - lidY) / 2.2) * 0.24
                    + Math.max(0, 1 - Math.abs(yc - botY) / 2.2) * 0.12;
        const f = 1 - shade;
        const o = ((y + OY) * cw + (x + OX)) * 4;
        px[o] = fill[idx * 3] * f;
        px[o + 1] = fill[idx * 3 + 1] * f;
        px[o + 2] = fill[idx * 3 + 2] * f;
        px[o + 3] = Math.round(alpha * 255);
      }
    }
    ctx.putImageData(image, 0, 0);

    // 睫毛弧线：沿当前眼睑线画一条中间粗、两端细的实心带。
    // 起始就带 30% 不透明度：眼睑一压下来就盖掉了原睫毛，新睫毛必须同时出现，
    // 否则眨眼的第一帧会闪一下"没有睫毛的眼皮"。
    const lashA = Math.min(1, 0.30 + c * 2.5);
    if (lashA > 0.02) {
      const pts = [];
      for (let x = 0; x < w; x += 1) {
        const t0 = top[x];
        if (t0 < 0) continue;
        const span = bottom[x] - t0;
        if (span < 1.5) continue;
        const closed = t0 + span * (0.70 - 0.04 * Math.sin(Math.PI * (x + 0.5) / w));
        const lidY = t0 + (closed - t0) * c;
        const thick = Math.max(1, span * 0.13) * (0.42 + 0.58 * Math.sin(Math.PI * (x + 0.5) / w));
        pts.push([x + 0.5 + OX, lidY + OY, thick]);
      }
      if (pts.length > 1) {
        ctx.save();
        ctx.globalAlpha = lashA;
        ctx.fillStyle = `rgb(${eye.ink[0]},${eye.ink[1]},${eye.ink[2]})`;
        ctx.beginPath();
        ctx.moveTo(pts[0][0], pts[0][1] - pts[0][2] / 2);
        for (const p of pts) ctx.lineTo(p[0], p[1] - p[2] / 2);
        for (let i = pts.length - 1; i >= 0; i -= 1) {
          const p = pts[i];
          ctx.lineTo(p[0], p[1] + p[2] / 2);
        }
        ctx.closePath();
        ctx.fill();
        ctx.restore();
      }
    }
    return eye.canvas;
  }

  /** 图层网格上任意源点 -> 形变后的模型坐标（格内双线性）。 */
  function gridPoint(layer, pts, sx, sy) {
    const b = layer.box;
    const cols = layer.cols;
    const rows = layer.rows;
    const u = Math.min(1, Math.max(0, (sx - b[0]) / Math.max(1e-6, b[2] - b[0])));
    const v = Math.min(1, Math.max(0, (sy - b[1]) / Math.max(1e-6, b[3] - b[1])));
    const fu = u * cols;
    const fv = v * rows;
    const i = Math.min(cols - 1, Math.floor(fu));
    const j = Math.min(rows - 1, Math.floor(fv));
    const tu = fu - i;
    const tv = fv - j;
    const p00 = pts[j * (cols + 1) + i];
    const p10 = pts[j * (cols + 1) + i + 1];
    const p11 = pts[(j + 1) * (cols + 1) + i + 1];
    const p01 = pts[(j + 1) * (cols + 1) + i];
    return [
      (1 - tu) * (1 - tv) * p00[0] + tu * (1 - tv) * p10[0] + tu * tv * p11[0] + (1 - tu) * tv * p01[0],
      (1 - tu) * (1 - tv) * p00[1] + tu * (1 - tv) * p10[1] + tu * tv * p11[1] + (1 - tu) * tv * p01[1],
    ];
  }

  /** 闭眼：把每只眼的眼睑补丁贴到它在 face 层上的位置（跟随头部形变）。 */
  function drawEyelids(rig, mats, closure) {
    const built = buildEyelids(rig);
    if (!built) return;
    const layer = built.faceLayer;
    const pts = deformLayer(layer, mats);
    const rs = state.renderScale || 1;
    const ofs = state.offset || [0, 0];
    const rects = [];
    const quads = [];
    for (const eye of built.eyes) {
      const cv = rasterEyelid(eye, closure);
      if (!cv) continue;
      const [bx0, by0, bx1, by1] = eye.box;
      // 画布比眼裂包围盒大 1px（透明边），所以四边形也外扩 1px
      const q00 = gridPoint(layer, pts, bx0 - 1, by0 - 1);
      const q10 = gridPoint(layer, pts, bx1 + 1, by0 - 1);
      const q11 = gridPoint(layer, pts, bx1 + 1, by1 + 1);
      const q01 = gridPoint(layer, pts, bx0 - 1, by1 + 1);
      drawQuad(cv, [0, 0], [eye.w + 2, 0], [eye.w + 2, eye.h + 2], [0, eye.h + 2],
               q00, q10, q11, q01);
      const xs = [q00[0], q10[0], q11[0], q01[0]].map((x) => x * rs + ofs[0]);
      const ys = [q00[1], q10[1], q11[1], q01[1]].map((y) => y * rs + ofs[1]);
      rects.push([Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)]);
      quads.push({ box: eye.box.slice(), quad: [q00, q10, q11, q01] });
    }
    state.eyeQuads = quads;
    // 验收脚本按这块矩形统计"眼区近白像素/眼裂面积/眼周外像素"
    state.eyeRects = rects;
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
    for (const layer of rig.layers) {
      if (state.visible.get(layer.name) === false) continue;
      drawLayer(layer, mats, params, state.layerTurnDX ? state.layerTurnDX(layer) : 0);
      // 眼睑补丁要盖在**最后一只眼层之后、刘海之前**。眼层本身照常画：补丁的遮罩
      // 就是"眼层画到的像素"，半闭时露出的下半只眼仍然是眼层画的那只眼。
      if (closure > 0.02 && eyeAnchor === layer.name) drawEyelids(rig, mats, closure);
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
        turn: VIDEO.turn,
        capabilities: rig.capabilities || null,
        background: 'linear-gradient(#fbf7f3 → #f0f4fa → #e2eaf5)',
      },
      /** 渲染第 index 帧（0..frames-1），返回该帧姿态读数。 */
      /** transparent=true 时不画渐变背景，用于导出透明 WebM。 */
      /** closure 给了就强制该闭合度（验收脚本钉同一姿态比像素用）。 */
      renderFrame(index, transparent, closure) {
        return renderVideoFrame(index / VIDEO.fps, transparent, closure);
      },
      /** 当前帧两只眼的设备像素矩形，供验收脚本统计眼区像素。 */
      eyeRects() { return state.eyeRects || []; },
      /** 固定姿态渲染（证据条带用）：channels 是 ``{bone: {rot,tx,ty}}``。
       *
       * 只给验收/证据脚本调用：把姿态钉死，画面与 frame 号无关，方便 0/45/75°
       * 三张图逐像素对比。基线 rig（15 骨）与新版 rig（17 骨）都能用同一段代码。
       */
      renderPose(channels, transparent) {
        const rig = state.rig;
        const params = paramsAt(rig, 'idle', 0);
        const closure = 0;
        params.ParamEyeClose = closure;
        const merged = channelsFrom(params, rig);
        for (const bone of Object.keys(channels || {})) {
          const ch = merged[bone] || (merged[bone] = { rot: 0, tx: 0, ty: 0 });
          ch.rot += (channels[bone].rot || 0);
          ch.tx += (channels[bone].tx || 0);
          ch.ty += (channels[bone].ty || 0);
        }
        const mats = boneMatrices(rig, merged);
        state.layerTurnDX = null;
        drawScene(rig, mats, params, closure, transparent);
        return { channels: Object.keys(channels || {}) };
      },
      /** 转头读数：给定偏航角（度）时头/颈/胸的通道与发层、眼层的层内位移。 */
      turnReadout(yawDeg, speedDegPerS) {
        const spec = VIDEO.turn;
        const speed = speedDegPerS === undefined ? 40 : speedDegPerS;
        const roll = turnRollDeg(yawDeg);
        const chestRoll = roll * spec.chestShare;
        const neckRoll = -roll * spec.neckShare;
        return {
          yaw_deg: yawDeg,
          head_roll_deg: Math.round(roll * 1000) / 1000,
          neck_deg: Math.round(neckRoll * 1000) / 1000,
          chest_deg: Math.round(chestRoll * 1000) / 1000,
          head_deg: Math.round((roll - chestRoll - neckRoll) * 1000) / 1000,
          eye_dx_px: Math.round(yawDeg * spec.eyeDxPerDeg * 1000) / 1000,
          hair_lag_deg: Math.round(speed * spec.hairLag * 1000) / 1000,
        };
      },
      /** 直接把画面钉在某个转头姿态（偏航角，度），供条带/验收用。 */
      renderTurn(yawDeg, transparent) {
        const rig = state.rig;
        const params = paramsAt(rig, 'idle', 0);
        params.ParamEyeClose = 0;
        const channels = channelsFrom(params, rig);
        const spec = VIDEO.turn;
        const roll = turnRollDeg(yawDeg);
        const chestRoll = roll * spec.chestShare;
        const neckRoll = -roll * spec.neckShare;
        const ch = (bone) => channels[bone] || (channels[bone] = { rot: 0, tx: 0, ty: 0 });
        ch('chest').rot += chestRoll;
        ch('neck').rot += neckRoll;
        ch('head').rot += roll - chestRoll - neckRoll;
        const mats = boneMatrices(rig, channels);
        // 钉姿态时发层的滞后按"中段角速度"折算（40°/s × 0.1s = 4°），
        // 取滞后的瞬时值，方便逐像素比对接缝。
        const lagDeg = 40 * spec.hairLag;
        state.layerTurnDX = (layer) => {
          const name = String(layer.name || '').toLowerCase();
          if (name.includes('eyelid') || name.includes('eyewhite')
              || name.includes('irides') || name.includes('eye_') || name.startsWith('eye')) {
            return yawDeg * spec.eyeDxPerDeg;
          }
          if (!name.includes('hair')) return 0;
          const head = rig.bones.find((b) => b.name === 'head');
          const pivot = head.rotation_center || head.pivot;
          const lever = (layer.box[1] + layer.box[3]) / 2 - pivot[1];
          return -lagDeg * (Math.PI / 180) * lever;
        };
        drawScene(rig, mats, params, 0, transparent);
        return { yaw_deg: yawDeg, head_roll_deg: Math.round(roll * 1000) / 1000,
                 chest_deg: chestRoll, neck_deg: neckRoll, hair_lag_deg: lagDeg,
                 eye_dx_px: yawDeg * spec.eyeDxPerDeg };
      },
      /** 眼区合成图的分类点阵（验收/调试用：看眼白、虹膜、睫毛、皮肤各在哪）。 */
      eyeCompositeAscii(i) {
        const built = buildEyelids(state.rig);
        if (!built || !built.eyes[i] || !built.eyes[i].comp) return null;
        const c = built.eyes[i].comp;
        const rows = [];
        for (let y = 0; y < c.h; y += 1) {
          let line = '';
          for (let x = 0; x < c.w; x += 1) {
            const o = (y * c.w + x) * 4;
            if (c.data[o + 3] < 128) { line += '_'; continue; }
            const r = c.data[o];
            const g = c.data[o + 1];
            const b = c.data[o + 2];
            const lum = 0.299 * r + 0.587 * g + 0.114 * b;
            const sat = Math.max(r, g, b) - Math.min(r, g, b);
            if ((lum > 185 && b >= r - 5 && sat < 48) || (lum < 150 && b > r + 8)) line += 'E';
            else if ((r > b + 10 && lum < 145) || lum < 90) line += 'L';
            else if (lum > 185) line += 'w';
            else line += '.';
          }
          rows.push(line);
        }
        return rows;
      },
      /** 眼裂几何读数（面积、包围盒），供验收脚本核对遮罩没跑到眼外。 */
      eyeInfo() {        const built = buildEyelids(state.rig);
        if (!built) return null;
        return built.eyes.map((e) => ({
          box: e.box, width: e.w, height: e.h, aperture_px: e.area, ink: e.ink, skin: e.skin,
          pad: e.pad, span_top: e.spanTop, span_bot: e.spanBot,
          // 掩膜点阵（验收脚本用它核对遮罩形状，不用截图）
          mask_ascii: (() => {
            const rows = [];
            for (let y = 0; y < e.h; y += 1) {
              let line = '';
              for (let x = 0; x < e.w; x += 1) line += e.mass[y * e.w + x] ? '#' : '.';
              rows.push(line);
            }
            return rows;
          })(),
        }));
      },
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
