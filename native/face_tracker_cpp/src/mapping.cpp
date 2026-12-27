#include "mapping.h"

#include <algorithm>
#include <cmath>

// ─────────────────── 基础工具 ───────────────────

static const char* ARKIT_NAMES[] = {
    "browDownLeft", "browDownRight", "browInnerUp",
    "browOuterUpLeft", "browOuterUpRight",
    "cheekPuff", "cheekSquintLeft", "cheekSquintRight",
    "eyeBlinkLeft", "eyeBlinkRight", "eyeLookDownLeft", "eyeLookDownRight",
    "eyeLookInLeft", "eyeLookInRight", "eyeLookOutLeft", "eyeLookOutRight",
    "eyeLookUpLeft", "eyeLookUpRight",
    "eyeSquintLeft", "eyeSquintRight", "eyeWideLeft", "eyeWideRight",
    "jawForward", "jawLeft", "jawRight", "jawOpen",
    "mouthClose", "mouthDimpleLeft", "mouthDimpleRight",
    "mouthFrownLeft", "mouthFrownRight", "mouthFunnel",
    "mouthLeft", "mouthRight",
    "mouthLowerDownLeft", "mouthLowerDownRight",
    "mouthPressLeft", "mouthPressRight",
    "mouthPucker", "mouthRollLower", "mouthRollUpper",
    "mouthShrugLower", "mouthShrugUpper",
    "mouthSmileLeft", "mouthSmileRight",
    "mouthStretchLeft", "mouthStretchRight",
    "mouthUpperUpLeft", "mouthUpperUpRight",
    "noseSneerLeft", "noseSneerRight",
    "tongueOut",
};

static inline float clampf(float v, float lo, float hi) {
    return std::max(lo, std::min(hi, v));
}
static inline float clamp01(float v) { return clampf(v, 0.0f, 1.0f); }

static inline float dist2d(Point3 a, Point3 b) {
    float dx = a.x - b.x, dy = a.y - b.y;
    return std::sqrt(dx * dx + dy * dy);
}

static inline float normalize(float val, float ref) {
    return ref < 1e-9f ? 0.0f : clamp01(val / ref);
}

static inline float degrees(float r) { return r * 180.0f / 3.14159265358979323846f; }

Params zero_blendshapes() {
    Params bs;
    for (const char* n : ARKIT_NAMES) bs[n] = 0.0f;
    return bs;
}

static inline float get(const Params& bs, const char* k) {
    auto it = bs.find(k);
    return it == bs.end() ? 0.0f : it->second;
}

// ─────────────────── 468/478 点 BlendShape ───────────────────

Params compute_blendshapes_468(const std::vector<Point3>& points) {
    Params bs = zero_blendshapes();
    if (points.size() < 468) return bs;
    // Use a roll-aligned, square-pixel frame. A tilted head otherwise looks
    // like an asymmetric smile and drives the irises vertically.
    const Point3 a = points[33], b = points[263];
    const float span = dist2d(a, b);
    if (span < 1e-6f) return bs;
    const float cosine = (b.x - a.x) / span, sine = (b.y - a.y) / span;
    auto pt = [&](size_t i) {
        const auto& p = points[i];
        float dx = p.x - a.x, dy = p.y - a.y;
        return Point3{dx * cosine + dy * sine, dy * cosine - dx * sine, p.z};
    };

    // 参考尺度：外眼角间距 (33 ↔ 263)
    float ref_scale = dist2d(pt(33), pt(263));
    if (ref_scale < 1e-6f) return bs;

    // MediaPipe's anatomical left is on the right of an unmirrored frame.
    const float left_open = dist2d(pt(386), pt(374));
    const float right_open = dist2d(pt(159), pt(145));
    const float left_width = std::max(dist2d(pt(362), pt(263)), 1e-6f);
    const float right_width = std::max(dist2d(pt(33), pt(133)), 1e-6f);
    auto blink = [](float ratio) { return clamp01((0.245f - ratio) / 0.21f); };
    bs["eyeBlinkLeft"] = blink(left_open / left_width);
    bs["eyeBlinkRight"] = blink(right_open / right_width);

    if (points.size() >= 478) {
        // Iris centre relative to BOTH corners and the local eyelids. Suppress
        // gaze while the lids are closed, when iris landmarks are unreliable.
        float sx = 0, sy = 0, total = 0;
        auto eye = [&](int iris, int outer, int inner, int top, int bottom,
                       float width, float blink_amount) {
            const float weight = clamp01((0.85f - blink_amount) * 2.0f);
            const float cx = (pt(outer).x + pt(inner).x) * 0.5f;
            const float cy = (pt(top).y + pt(bottom).y) * 0.5f;
            sx += weight * (pt(iris).x - cx) / width;
            sy += weight * (cy - pt(iris).y) / width;
            total += weight;
        };
        eye(468, 33, 133, 159, 145, right_width, bs["eyeBlinkRight"]);
        eye(473, 263, 362, 386, 374, left_width, bs["eyeBlinkLeft"]);
        const float gaze_x = sx / std::max(total, 0.5f) * 5.0f;
        const float gaze_y = sy / std::max(total, 0.5f) * 8.0f;
        bs["eyeLookOutLeft"] = bs["eyeLookInRight"] = clamp01(gaze_x);
        bs["eyeLookInLeft"] = bs["eyeLookOutRight"] = clamp01(-gaze_x);
        bs["eyeLookUpLeft"] = bs["eyeLookUpRight"] = clamp01(gaze_y);
        bs["eyeLookDownLeft"] = bs["eyeLookDownRight"] = clamp01(-gaze_y);
    }

    // 张嘴 (13 上唇, 14 下唇)
    float mouth_open = dist2d(pt(13), pt(14));
    bs["jawOpen"] = normalize(mouth_open, ref_scale * 0.35f);

    // 微笑 (61 左嘴角, 291 右嘴角)
    Point3 mouth_center = pt(13);
    mouth_center.y = (pt(13).y + pt(14).y) * 0.5f;
    Point3 left_corner = pt(291), right_corner = pt(61);
    bs["mouthSmileLeft"] = clamp01((mouth_center.y - left_corner.y) / (ref_scale * 0.15f));
    bs["mouthSmileRight"] = clamp01((mouth_center.y - right_corner.y) / (ref_scale * 0.15f));

    // 嘴宽拉伸
    float mouth_width = dist2d(left_corner, right_corner);
    float width_ref = ref_scale * 0.55f;
    float stretch = clamp01((mouth_width - width_ref * 0.8f) / (width_ref * 0.5f));
    bs["mouthStretchLeft"] = stretch;
    bs["mouthStretchRight"] = stretch;

    // 缩拢/噘嘴
    if (mouth_open > ref_scale * 0.05f) {
        if (mouth_width < width_ref * 0.9f)
            bs["mouthFunnel"] = clamp01(1.0f - mouth_width / width_ref);
        else
            bs["mouthPucker"] = clamp01(1.0f - mouth_width / width_ref) * 0.5f;
    }

    // Vertical separation from the corners, not distance to the upper lid.
    // Blinks should not lift the brows. Values straddle a neutral position.
    auto brow = [&](int outer, int inner, int arch) {
        const float gap = (pt(outer).y + pt(inner).y) * 0.5f - pt(arch).y;
        return clampf((gap / ref_scale - 0.208f) / 0.135f, -1.0f, 1.0f);
    };
    const float bl = brow(263, 362, 334), br = brow(33, 133, 105);
    bs["browInnerUp"] = clamp01((bl + br) * 0.5f);
    bs["browOuterUpLeft"] = clamp01(bl);
    bs["browOuterUpRight"] = clamp01(br);
    bs["browDownLeft"] = clamp01(-bl);
    bs["browDownRight"] = clamp01(-br);

    // 下巴左右 (152 ↔ 1)
    Point3 chin = pt(152), nose_tip = pt(1);
    float jaw_offset = (chin.x - nose_tip.x) / ref_scale;
    if (jaw_offset > 0.0f)
        bs["jawRight"] = clamp01(jaw_offset * 3.0f);
    else
        bs["jawLeft"] = clamp01(-jaw_offset * 3.0f);

    // A static cheek span cannot identify an air puff reliably. Leave
    // unsupported controls at neutral instead of constantly inflating cheeks.
    bs["eyeSquintLeft"] = bs["eyeBlinkLeft"] * (1 - bs["eyeBlinkLeft"]);
    bs["eyeSquintRight"] = bs["eyeBlinkRight"] * (1 - bs["eyeBlinkRight"]);
    bs["eyeWideLeft"] = clamp01((left_open / left_width - 0.30f) * 6.0f);
    bs["eyeWideRight"] = clamp01((right_open / right_width - 0.30f) * 6.0f);

    // 鼻子皱缩 (97/326)
    float nose_ref = ref_scale * 0.15f;
    bs["noseSneerLeft"] = normalize(dist2d(pt(97), pt(165)), nose_ref) * 0.5f;
    bs["noseSneerRight"] = normalize(dist2d(pt(326), pt(391)), nose_ref) * 0.5f;

    // 嘴角下垂 / 酒窝
    float left_frown = clamp01((left_corner.y - mouth_center.y) / (ref_scale * 0.1f));
    float right_frown = clamp01((right_corner.y - mouth_center.y) / (ref_scale * 0.1f));
    bs["mouthFrownLeft"] = left_frown;
    bs["mouthFrownRight"] = right_frown;
    bs["mouthDimpleLeft"] = left_frown * 0.5f;
    bs["mouthDimpleRight"] = right_frown * 0.5f;

    // 抿嘴
    if (dist2d(pt(13), pt(14)) < ref_scale * 0.02f) {
        bs["mouthPressLeft"] = 0.5f;
        bs["mouthPressRight"] = 0.5f;
        bs["mouthClose"] = 0.5f;
    }

    // 嘴部左右偏移
    float mouth_mid_x = (left_corner.x + right_corner.x) * 0.5f;
    float asymmetry = (mouth_mid_x - nose_tip.x) / ref_scale;
    if (asymmetry > 0.0f)
        bs["mouthRight"] = clamp01(asymmetry * 5.0f);
    else
        bs["mouthLeft"] = clamp01(-asymmetry * 5.0f);

    // No tongue, jaw protrusion or lip-roll estimate from a static face mesh.
    return bs;
}

// ─────────────────── 5 点 BlendShape（回退） ───────────────────

Params compute_blendshapes_5pt(Point3 left_eye, Point3 right_eye, Point3 nose_tip,
                               Point3 left_mouth, Point3 right_mouth) {
    Params bs = zero_blendshapes();
    float eye_dist = dist2d(left_eye, right_eye);
    if (eye_dist < 1e-6f) return bs;

    float mouth_width = dist2d(left_mouth, right_mouth);
    Point3 mouth_center{(left_mouth.x + right_mouth.x) * 0.5f,
                        (left_mouth.y + right_mouth.y) * 0.5f, 0.0f};
    float nose_to_mouth = dist2d(nose_tip, mouth_center);
    bs["jawOpen"] = clamp01((nose_to_mouth / eye_dist - 0.5f) * 4.0f);

    float mouth_mid_y = (left_mouth.y + right_mouth.y) * 0.5f;
    bs["mouthSmileLeft"] = clamp01((mouth_mid_y - left_mouth.y) / (eye_dist * 0.08f));
    bs["mouthSmileRight"] = clamp01((mouth_mid_y - right_mouth.y) / (eye_dist * 0.08f));

    // 5 点无法检测眨眼，显式置 0（与 Rust 版一致）
    bs["eyeBlinkLeft"] = 0.0f;
    bs["eyeBlinkRight"] = 0.0f;
    (void)mouth_width;
    return bs;
}

// ─────────────────── 头部姿态 ───────────────────

float pitch_from_ratio(float ratio, float neutral) {
    if (neutral < 1e-6f) neutral = kPitchRatioNeutral;
    // 比值偏离中性 100% 对应 60°，再夹到 ±30°（Live2D 参数范围）。
    return clampf((ratio / neutral - 1.0f) * 60.0f, -30.0f, 30.0f);
}

bool estimate_head_rotation_468(const std::vector<Point3>& points, HeadRotation& out,
                                float pitch_neutral) {
    if (points.size() < 468) return false;
    auto pt = [&](size_t i) { return points[i]; };

    Point3 nose_tip = pt(1), chin = pt(152), forehead = pt(10);
    Point3 left_eye = pt(33), right_eye = pt(263);
    Point3 left_face = pt(234), right_face = pt(454);

    float face_width = std::abs(right_face.x - left_face.x);
    if (face_width < 1e-6f) return false;

    // Roll: 双眼连线倾斜
    out.roll = degrees(std::atan2(right_eye.y - left_eye.y, right_eye.x - left_eye.x));

    // Yaw: 鼻尖偏离面部中线
    float face_center_x = (left_face.x + right_face.x) * 0.5f;
    float nose_offset = (nose_tip.x - face_center_x) / face_width;
    out.yaw_offset = nose_offset;
    out.yaw = clampf(nose_offset * 60.0f, -30.0f, 30.0f);

    // Pitch: 鼻-下巴 vs 额头-鼻 距离比例（2D 投影会随俯仰整体缩放，用比值消掉）
    float dcx = chin.x - nose_tip.x, dcy = chin.y - nose_tip.y;
    float dfx = nose_tip.x - forehead.x, dfy = nose_tip.y - forehead.y;
    float nose_to_chin = std::sqrt(dcx * dcx + dcy * dcy);
    float forehead_to_nose = std::sqrt(dfx * dfx + dfy * dfy);
    float total_height = nose_to_chin + forehead_to_nose;
    if (total_height < 1e-6f) return false;
    float ratio = nose_to_chin / std::max(forehead_to_nose, 1e-6f);
    out.pitch_ratio = ratio;
    out.pitch = pitch_from_ratio(ratio, pitch_neutral);
    return true;
}

HeadRotation estimate_head_rotation_5pt(Point3 left_eye, Point3 right_eye, Point3 nose_tip,
                                        Point3 left_mouth, Point3 right_mouth) {
    HeadRotation out;
    float eye_dy = right_eye.y - left_eye.y;
    float eye_dx = right_eye.x - left_eye.x;
    if (eye_dx < 0) { eye_dx = -eye_dx; eye_dy = -eye_dy; }
    out.roll = degrees(std::atan2(eye_dy, eye_dx));

    float eye_mid_x = (left_eye.x + right_eye.x) * 0.5f;
    float eye_dist = std::sqrt(eye_dx * eye_dx + eye_dy * eye_dy);
    float nose_offset = (nose_tip.x - eye_mid_x) / std::max(eye_dist, 1e-6f);
    out.yaw = clampf(nose_offset * 60.0f, -30.0f, 30.0f);

    float eye_mid_y = (left_eye.y + right_eye.y) * 0.5f;
    float mouth_mid_y = (left_mouth.y + right_mouth.y) * 0.5f;
    float eye_to_mouth = std::abs(mouth_mid_y - eye_mid_y);
    float nose_offset_y = (nose_tip.y - eye_mid_y) / std::max(eye_to_mouth, 1e-6f);
    out.pitch = clampf((nose_offset_y - 0.4f) * 60.0f, -30.0f, 30.0f);
    return out;
}

// ─────────────────── Live2D 映射 ───────────────────

// (min, max, default) —— 与 live2d_mapping.rs PARAM_RANGES 一致
struct ParamRange { const char* name; float lo, hi, def; };
static const ParamRange PARAM_RANGES[] = {
    {"ParamAngleX",      -30.0f, 30.0f, 0.0f},
    {"ParamAngleY",      -30.0f, 30.0f, 0.0f},
    {"ParamAngleZ",      -30.0f, 30.0f, 0.0f},
    {"ParamBodyAngleX",  -10.0f, 10.0f, 0.0f},
    {"ParamBodyAngleY",  -10.0f, 10.0f, 0.0f},
    {"ParamEyeLOpen",      0.0f,  1.0f, 1.0f},
    {"ParamEyeROpen",      0.0f,  1.0f, 1.0f},
    {"ParamEyeBallX",     -1.0f,  1.0f, 0.0f},
    {"ParamEyeBallY",     -1.0f,  1.0f, 0.0f},
    {"ParamMouthOpenY",    0.0f,  1.0f, 0.0f},
    {"ParamMouthForm",    -1.0f,  1.0f, 0.0f},
    {"ParamBrowLY",       -1.0f,  1.0f, 0.0f},
    {"ParamBrowRY",       -1.0f,  1.0f, 0.0f},
    {"ParamBreath",        0.0f,  1.0f, 0.5f},
    {"ParamCheek",         0.0f,  1.0f, 0.0f},
};

Params blendshapes_to_live2d(const Params& bs, const HeadRotation* head) {
    Params p;
    auto g = [&](const char* k) { return get(bs, k); };

    p["ParamEyeLOpen"] = clamp01(1.0f - g("eyeBlinkLeft"));
    p["ParamEyeROpen"] = clamp01(1.0f - g("eyeBlinkRight"));

    p["ParamMouthOpenY"] = clamp01(g("jawOpen"));
    float smile = (g("mouthSmileLeft") + g("mouthSmileRight")) * 0.5f;
    float frown = (g("mouthFrownLeft") + g("mouthFrownRight")) * 0.5f;
    p["ParamMouthForm"] = clampf(smile - frown, -1.0f, 1.0f);

    float brow_up_l = g("browInnerUp") * 0.5f + g("browOuterUpLeft") * 0.5f;
    float brow_up_r = g("browInnerUp") * 0.5f + g("browOuterUpRight") * 0.5f;
    p["ParamBrowLY"] = clampf(brow_up_l - g("browDownLeft"), -1.0f, 1.0f);
    p["ParamBrowRY"] = clampf(brow_up_r - g("browDownRight"), -1.0f, 1.0f);

    p["ParamCheek"] = clamp01(g("cheekPuff"));

    float eye_x = (g("eyeLookOutLeft") - g("eyeLookInLeft")
                 + g("eyeLookInRight") - g("eyeLookOutRight")) * 0.5f;
    float eye_y = (g("eyeLookUpLeft") + g("eyeLookUpRight")
                 - g("eyeLookDownLeft") - g("eyeLookDownRight")) * 0.5f;
    p["ParamEyeBallX"] = clampf(eye_x, -1.0f, 1.0f);
    p["ParamEyeBallY"] = clampf(eye_y, -1.0f, 1.0f);

    if (head) {
        // Live2D 约定：AngleX=左右转(yaw)、AngleY=上下抬(-pitch)、AngleZ=歪头(roll)。
        // 与 api_server.py 主链路一致；此前 X/Y 互换会让转头变成点头。
        p["ParamAngleX"] = clampf(head->yaw, -30.0f, 30.0f);
        p["ParamAngleY"] = clampf(-head->pitch, -30.0f, 30.0f);
        p["ParamAngleZ"] = clampf(head->roll, -30.0f, 30.0f);
    } else {
        p["ParamAngleX"] = 0.0f;
        p["ParamAngleY"] = 0.0f;
        p["ParamAngleZ"] = 0.0f;
    }

    p["ParamBodyAngleX"] = p["ParamAngleX"] * 0.3f;
    p["ParamBodyAngleY"] = p["ParamAngleY"] * 0.2f;
    p["ParamBreath"] = 0.5f;
    return p;
}

Params smooth(const Params& current, const Params& previous, float alpha) {
    alpha = clamp01(alpha);
    Params result;
    for (const auto& kv : current) {
        auto it = previous.find(kv.first);
        result[kv.first] = it == previous.end()
            ? kv.second
            : it->second * alpha + kv.second * (1.0f - alpha);
    }
    for (const auto& kv : previous) {
        if (current.find(kv.first) == current.end())
            result[kv.first] = kv.second;
    }
    return result;
}

void apply_deadzone(Params& params, float threshold) {
    for (const auto& r : PARAM_RANGES) {
        auto it = params.find(r.name);
        if (it == params.end()) continue;
        float span = r.hi != r.lo ? r.hi - r.lo : 1.0f;
        float norm = (it->second - r.def) / span * 2.0f;
        if (std::abs(norm) < threshold) it->second = r.def;
    }
}
