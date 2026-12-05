"""motion3.json 生成器的结构不变量。

「能不能被内核播放」由 tests/integration/test_moc3_motion_acceptance.py 用真实
运行时判定；这里只钉住文件自身的算术：段布局与 Meta 自洽、行程与幅度落在键形
区间内、可无缝循环，以及官方样例实测出来的那条写法约束（带缩进，不能压单行）。

这里的段解码是测试自己写的一份，故意不复用产物代码 —— 否则「编码错 + 解码
跟着错」会在测试里互相掩护。
"""
import json
import re

import pytest

from live2d_builder.motion.motion3 import Motion3Builder, dumps_motion

# 段类型 -> 点数（官方 Haru 六个动作文件与 Meta 计数 6/6 对账实测）
SEGMENT_POINTS = {0: 1, 1: 3, 2: 1, 3: 1}


def decode(segments):
    """[t0, v0] + (类型 + 点) -> [(类型, [(t, v), ...]), ...]。"""
    result = []
    i = 2
    while i < len(segments):
        seg_type = segments[i]
        assert seg_type in SEGMENT_POINTS, f"未知段类型 {seg_type!r}"
        count = SEGMENT_POINTS[seg_type]
        flat = segments[i + 1: i + 1 + 2 * count]
        assert len(flat) == 2 * count, "段被截断"
        result.append((seg_type, [(flat[k], flat[k + 1])
                                  for k in range(0, 2 * count, 2)]))
        i += 1 + 2 * count
    return result


def points_of(curve):
    """曲线的 (时间, 值) 端点序列：初始点 + 每段终点。"""
    segments = curve["Segments"]
    return [(segments[0], segments[1])] + [p[-1] for _t, p in decode(segments)]


WAVE_TRACK_IDS = (
    "ParamArmRA", "ParamArmRB", "ParamShoulderR",
    "ParamAngleZ", "ParamAngleX", "ParamBodyAngleX",
)


def _wave_document(include_elbow=True, fps=120.0):
    """所有键形都用 0..1，便于直接把采样值当归一化位置断言。"""
    parameter_ids = WAVE_TRACK_IDS if include_elbow else tuple(
        pid for pid in WAVE_TRACK_IDS if pid != "ParamArmRB")
    drivable = {pid: [0.0, 1.0] for pid in parameter_ids}
    document = Motion3Builder(fps=fps).build_action_set(drivable)["wave"]
    return document


def _wave_points(document, parameter_id):
    curve = next(c for c in document["Curves"] if c["Id"] == parameter_id)
    return points_of(curve)


def _local_peaks(points, minimum=0.55):
    """线性采样曲线的局部极大值；忽略回位后 0.5 的平台。"""
    peaks = []
    for i in range(1, len(points) - 1):
        value = points[i][1]
        if (value >= minimum and value > points[i - 1][1]
                and value >= points[i + 1][1]):
            peaks.append(points[i])
    return peaks


def test_segments_are_type_prefixed_linear_triples():
    """每段以类型 0（线性）开头，段长 3 浮点 —— 官方布局。"""
    doc = Motion3Builder(duration=6.0, fps=30.0).build_idle(
        {"ParamA": [-30.0, 0.0, 30.0]})
    segments = doc["Curves"][0]["Segments"]
    assert len(segments) == 2 + 3 * 180
    assert all(entry[0] == 0 for entry in decode(segments))
    times = [t for t, _v in points_of(doc["Curves"][0])]
    assert times[0] == 0.0
    assert times[1] == pytest.approx(1 / 30, abs=1e-6)
    assert times[2] == pytest.approx(2 / 30, abs=1e-6)


def test_full_range_sweeps_the_keyed_range_exactly():
    """扫掠诊断模式（内核验收用）：曲线必须打到键形两端。"""
    doc = Motion3Builder(duration=6.0, full_range=True).build_idle(
        {"ParamA": [-30.0, 0.0, 30.0]})
    values = [v for _t, v in points_of(doc["Curves"][0])]
    assert max(values) == pytest.approx(30.0)
    assert min(values) == pytest.approx(-30.0)


def test_default_idle_moves_but_stays_well_inside_the_keyed_range():
    """出厂 idle 要动，但只走一小段 —— 全行程播放实测像抽搐。"""
    keys = {"ParamAngleZ": [-30.0, 0.0, 30.0], "ParamMouthOpenY": [0.0, 0.5, 1.0]}
    doc = Motion3Builder(duration=6.0).build_idle(keys)
    for curve in doc["Curves"]:
        values = [v for _t, v in points_of(curve)]
        low, high = min(keys[curve["Id"]]), max(keys[curve["Id"]])
        assert max(values) - min(values) > 1e-2, f"{curve['Id']} 一动不动"
        assert low - 1e-9 <= min(values) and max(values) <= high + 1e-9
    angle = next(c for c in doc["Curves"] if c["Id"] == "ParamAngleZ")
    values = [v for _t, v in points_of(angle)]
    # 转头幅度按语义收窄：±30° 的行程只走其中一小部分
    assert max(abs(v) for v in values) <= 30.0 * 0.30


def test_symmetric_pairs_share_one_waveform():
    """左右眼睑必须同步：两条相位不同的曲线看起来就是在抽动。"""
    keys = {"ParamEyeLOpen": [0.0, 1.0], "ParamEyeROpen": [0.0, 1.0]}
    defaults = {"ParamEyeLOpen": 1.0, "ParamEyeROpen": 1.0}
    doc = Motion3Builder().build_idle(keys, defaults=defaults)
    segments = {c["Id"]: c["Segments"] for c in doc["Curves"]}
    assert segments["ParamEyeLOpen"] == segments["ParamEyeROpen"]


def test_different_axes_of_the_same_part_get_distinct_waveforms():
    """同部件的不同轴向必须各走一条曲线。

    实测（2026-11-01，工作台预览 singer）：按「前缀分组」时 ``ParamAngleX`` /
    ``Y`` / ``Z`` 三条曲线的 min/max/首值/末值逐位相同 —— 头只是在同一个平面里
    来回摆，读起来像抽搐而不是待机。左右对称件共用波形，轴向不能共用。
    """
    keys = {"ParamAngleX": [-30.0, 30.0], "ParamAngleY": [-30.0, 30.0],
            "ParamAngleZ": [-30.0, 30.0]}
    doc = Motion3Builder().build_idle(keys)
    segments = {c["Id"]: c["Segments"] for c in doc["Curves"]}
    assert len({tuple(v) for v in segments.values()}) == 3


def test_gaze_axes_and_mouth_axes_are_not_locked_together():
    """眼球 X/Y 与嘴的开合/形状也不能走同一条曲线（同键形时最容易撞）。"""
    keys = {"ParamEyeBallX": [-1.0, 1.0], "ParamEyeBallY": [-1.0, 1.0]}
    doc = Motion3Builder().build_idle(keys)
    segments = {c["Id"]: c["Segments"] for c in doc["Curves"]}
    assert segments["ParamEyeBallX"] != segments["ParamEyeBallY"]

    keys = {"ParamMouthOpenY": [0.0, 1.0], "ParamMouthForm": [0.0, 1.0]}
    doc = Motion3Builder().build_idle(keys)
    segments = {c["Id"]: c["Segments"] for c in doc["Curves"]}
    assert segments["ParamMouthOpenY"] != segments["ParamMouthForm"]


def test_parameters_with_same_key_range_get_distinct_waveforms():
    """回归：ParamBreath 与 ParamMouthOpenY 曾生成逐值相同的曲线，读起来像喘气。

    两者键形都是 [0, 0.5, 1]、排序索引同余 4，所以除了相位还要有幅度差异，
    否则任何一组「同键形 + 同索引」的参数都会同步摆动。
    """
    doc = Motion3Builder().build_idle({
        "ParamBreath": [0.0, 0.5, 1.0],
        "ParamMouthOpenY": [0.0, 0.5, 1.0],
    })
    by_id = {c["Id"]: c["Segments"] for c in doc["Curves"]}
    assert by_id["ParamBreath"] != by_id["ParamMouthOpenY"]


def test_curve_is_seamlessly_loopable():
    doc = Motion3Builder(duration=6.0).build_idle({"ParamA": [-30.0, 0.0, 30.0]})
    points = points_of(doc["Curves"][0])
    assert points[0][1] == pytest.approx(points[-1][1])
    assert points[0][0] == 0.0 and points[-1][0] == pytest.approx(6.0)


def test_asymmetric_range_never_leaves_the_keyed_interval():
    """嘴部开合这类 0..1 参数不能被打到负值。"""
    doc = Motion3Builder().build_idle({"ParamMouthOpenY": [0.0, 1.0]})
    values = [v for _t, v in points_of(doc["Curves"][0])]
    assert min(values) >= -1e-9 and max(values) <= 1.0 + 1e-9


def test_rest_pose_comes_from_the_parameter_declaration():
    """眼睑的静止值是 1.0（睁开）；按「离 0 最近的键」会取到 0.0，待机一直闭眼。"""
    doc = Motion3Builder().build_idle(
        {"ParamEyeLOpen": [0.0, 1.0]}, defaults={"ParamEyeLOpen": 1.0})
    values = [v for _t, v in points_of(doc["Curves"][0])]
    # 多数时间停在睁眼姿态，闭眼只是眨眼（下方 test_eye_idle_blinks... 判形状）
    assert values[0] == pytest.approx(1.0)
    assert sum(1 for v in values if v >= 0.99) >= len(values) * 0.8
    # 没有声明默认值时，眼睑按「睁」为静止姿态：闭着待机是旧缺陷，不能回归
    fallback = Motion3Builder().build_idle({"ParamEyeLOpen": [0.0, 1.0]})
    values = [v for _t, v in points_of(fallback["Curves"][0])]
    assert values[0] == pytest.approx(1.0)
    assert max(values) == pytest.approx(1.0)


def test_eye_idle_blinks_instead_of_squinting():
    """眼睑要「睁开待着、偶尔眨一下」，不是 0.8~1.0 的持续眯眼。

    实测（2026-11-01，工作台预览 singer）：按正弦收窄到 0.8 时，180 帧里每帧
    眼睛都在微微开合，没有一次真正闭上 —— 读起来是眯眼抽动，不是眨眼。
    """
    doc = Motion3Builder(duration=6.0).build_idle(
        {"ParamEyeLOpen": [0.0, 1.0], "ParamEyeROpen": [0.0, 1.0]},
        defaults={"ParamEyeLOpen": 1.0, "ParamEyeROpen": 1.0})
    by_id = {c["Id"]: c["Segments"] for c in doc["Curves"]}
    assert by_id["ParamEyeLOpen"] == by_id["ParamEyeROpen"]
    points = points_of(doc["Curves"][0])
    values = [v for _t, v in points]
    # 必须真的闭到底（键形另一端），否则不是眨眼
    assert min(values) == pytest.approx(0.0)
    # 首尾都停在睁眼，循环不跳变
    assert values[0] == pytest.approx(1.0) and values[-1] == pytest.approx(1.0)
    # 闭眼是离散事件：一闭一开算一次，6 秒里 1~3 次
    episodes = sum(1 for prev, cur in zip(values, values[1:])
                   if prev >= 0.5 > cur)
    assert 1 <= episodes <= 3
    # 大部分时间睁着：这才是「待机」，不是持续眯眼
    assert sum(1 for v in values if v >= 0.99) >= len(values) * 0.85


def test_body_side_sway_keeps_the_feet_planted():
    """躯干侧摆必须收得比其他身体轴更紧，否则整个人在原地打滑。

    实测（2026-11-01，工作台预览 singer @825×2220）：``ParamBodyAngleZ`` 绕 Body
    枢轴转，枢轴到鞋 600px 力臂。按通用 0.20 幅度走 ±2° 时，12 帧里鞋的质心
    左右摆 41.1px（占身高 1.9%），而脸的质心只动 6.6px —— 观感是脚在滑，不是
    站着呼吸。收窄到 ±0.5° 后同一测量落到 10px 量级。
    """
    keys = {"ParamBodyAngleX": [-10.0, 0.0, 10.0],
            "ParamBodyAngleY": [-10.0, 0.0, 10.0],
            "ParamBodyAngleZ": [-10.0, 0.0, 10.0]}
    doc = Motion3Builder(duration=6.0).build_idle(keys)
    by_id = {c["Id"]: [v for _t, v in points_of(c)] for c in doc["Curves"]}
    assert max(abs(v) for v in by_id["ParamBodyAngleZ"]) <= 0.6
    assert (max(abs(v) for v in by_id["ParamBodyAngleZ"])
            < max(abs(v) for v in by_id["ParamBodyAngleX"]))


def test_rest_value_is_the_key_closest_to_zero():
    assert Motion3Builder.rest_value([-30.0, 0.0, 30.0]) == 0.0
    assert Motion3Builder.rest_value([0.2, 0.8]) == 0.2


@pytest.mark.parametrize("duration", [4.01, 4.02])
def test_keyframed_curve_ends_exactly_at_declared_duration(duration):
    doc = Motion3Builder(fps=24.0).build_keyframed(
        {"ParamA": [0.0, 1.0]},
        defaults=None,
        tracks={"ParamA": [(0.0, 0.0), (1.0, 1.0)]},
        loop=False,
        duration=duration,
    )

    assert doc["Meta"]["Duration"] == duration
    assert points_of(doc["Curves"][0])[-1][0] == duration


@pytest.mark.parametrize("duration", [4.01, 4.02])
def test_idle_curve_ends_exactly_at_declared_duration(duration):
    doc = Motion3Builder(fps=24.0, duration=duration).build_idle(
        {"ParamA": [0.0, 1.0]})

    assert doc["Meta"]["Duration"] == duration
    assert points_of(doc["Curves"][0])[-1][0] == duration


def test_meta_counts_are_self_consistent_with_curves():
    """Meta 的 P/S 必须与解码结果一致：内核按这两个数分配缓冲，错了就是崩。"""
    doc = Motion3Builder(duration=4.0).build_idle(
        {"ParamA": [-10.0, 0.0, 10.0], "ParamB": [0.0, 1.0]})
    segments = points = 0
    for curve in doc["Curves"]:
        decoded = decode(curve["Segments"])
        segments += len(decoded)
        points += 1 + sum(len(p) for _t, p in decoded)
    assert doc["Meta"]["CurveCount"] == 2
    assert doc["Meta"]["TotalPointCount"] == points
    assert doc["Meta"]["TotalSegmentCount"] == segments
    assert doc["Meta"]["Duration"] == 4.0
    assert doc["Meta"]["Loop"] is True
    # floats = 2P + S 是官方 6 个文件逐项对账成立的恒等式
    total_floats = sum(len(c["Segments"]) for c in doc["Curves"])
    assert total_floats == (2 * doc["Meta"]["TotalPointCount"]
                            + doc["Meta"]["TotalSegmentCount"])


def test_no_drivable_parameter_produces_no_document():
    """没有可动参数就不该产出动画文件（否则会造出「有文件但一动不动」的假产物）。"""
    assert Motion3Builder().build_idle({}) is None
    assert Motion3Builder().build_idle({"ParamA": [0.0]}) is None
    assert Motion3Builder().build_idle({"ParamA": [5.0, 5.0]}) is None


def test_tiny_values_never_serialize_with_exponent_notation():
    """官方内核的 JSON 解析器不认 ``5.3e-05`` —— 实测整份 motion 被拒。

    待机幅度收窄后曲线必然出现 <1e-4 的值；``json.dumps`` 会对它们输出指数
    写法，内核随即 ``Json parse error``，参数一动不动。序列化层必须展开。
    """
    document = {"a": [5.3e-05, -2.0e-06, 0.0, 1.0]}
    text = dumps_motion(document)
    assert json.loads(text) == document
    assert re.search(r"\d[eE][+-]\d", text) is None, text
    assert "0.000053" in text and "-0.000002" in text


def test_exported_file_is_indented_like_the_editor(tmp_path):
    """必须像 Cubism Editor 那样带缩进写：紧凑单行会被加载路径直接拒绝。

    证据见 tools/bisect_motion_encoding.py 与 tools/diag_extra_motion.py ——
    同一份内容 tab/2 空格缩进能加载并真的驱动参数，紧凑单行（含「逗号后换行
    但无缩进」）一律 Load extra motion failed。官方文件本身就是 tab 缩进。
    """
    doc = Motion3Builder().build_idle({"ParamA": [-30.0, 0.0, 30.0]})
    manifest = Motion3Builder().export_to_directory(
        str(tmp_path), "char", {"idle": doc})
    entry = manifest["idle"][0]
    path = tmp_path / entry["File"]
    text = path.read_text(encoding="utf-8")
    assert "\n\t" in text, "motion 文件必须带缩进换行，不能压成单行"
    assert json.loads(text)["Meta"]["CurveCount"] == 1
    # 出厂 idle 的采样值里有大量接近 0 的小数，一个指数写法就足以让内核拒收
    assert re.search(r"\d[eE][+-]\d", text) is None
    # 淡入淡出走 Editor 默认值，与官方 Haru 的 model3.json 写法一致
    assert entry["FadeInTime"] == 0.5 and entry["FadeOutTime"] == 0.5


def test_wave_shoulder_has_anticipation_first_peak_and_overshoot():
    """肩臂不是直接抬到最高点：0.10s 预备，0.45s 首峰，0.53s 回落。"""
    document = _wave_document()
    assert document["Meta"]["Duration"] == pytest.approx(4.2)
    assert document["Meta"]["Loop"] is False
    shoulder = _wave_points(document, "ParamArmRA")

    prep_time, prep_value = min(shoulder, key=lambda point: abs(point[0] - 0.10))
    assert prep_time == pytest.approx(0.10, abs=1 / 120)
    assert prep_value == pytest.approx(0.42, abs=0.005)

    peaks = _local_peaks(shoulder, minimum=0.85)
    assert peaks, "肩臂没有形成抬起峰值"
    first_peak_time, first_peak_value = peaks[0]
    assert first_peak_time == pytest.approx(0.45, abs=1 / 120)
    assert first_peak_value == pytest.approx(0.95, abs=0.005)

    dip_time, dip_value = min(shoulder, key=lambda point: abs(point[0] - 0.53))
    assert dip_time == pytest.approx(0.53, abs=1 / 120)
    assert dip_value == pytest.approx(0.89, abs=0.005)
    # 回落后再轻抬一次，随后进入 0.90..0.94 的保持段，而不是机械地反复挥动。
    assert any(0.60 <= t <= 0.75 and 0.93 <= v <= 0.95 for t, v in shoulder)
    hold = [v for t, v in shoulder if 1.8 <= t <= 2.5]
    assert hold and all(0.895 <= v <= 0.945 for v in hold)
    release = min(shoulder, key=lambda point: abs(point[0] - 3.55))
    assert release[0] == pytest.approx(3.55, abs=1 / 120)
    assert release[1] == pytest.approx(0.50, abs=0.005)


def test_wave_elbow_lags_shoulder_and_three_swings_decay():
    document = _wave_document()
    shoulder_peaks = _local_peaks(
        _wave_points(document, "ParamArmRA"), minimum=0.85)
    elbow_peaks = _local_peaks(
        _wave_points(document, "ParamArmRB"), minimum=0.55)

    assert len(elbow_peaks) == 3, elbow_peaks
    elbow_peak_values = [v for _t, v in elbow_peaks]
    # 峰值关键帧可能不在采样网格上，线性采样后的极大值会略低于 0.82。
    assert elbow_peak_values == pytest.approx(
        [0.82, 0.72, 0.62], abs=0.015)
    assert elbow_peak_values[0] > elbow_peak_values[1] > elbow_peak_values[2]
    assert elbow_peaks[0][0] - shoulder_peaks[0][0] == pytest.approx(
        0.12, abs=0.015)
    assert elbow_peaks[0][0] == pytest.approx(0.57, abs=1 / 120)
    assert elbow_peaks[1][0] > elbow_peaks[0][0]
    assert elbow_peaks[2][0] > elbow_peaks[1][0]

    # 肘部先结束摆动；肩部保持抬起，直到约 3.55s 才最后回位。
    elbow = _wave_points(document, "ParamArmRB")
    elbow_settled = [v for t, v in elbow if 1.8 <= t <= 3.5]
    assert elbow_settled and all(v == pytest.approx(0.5, abs=0.005)
                                 for v in elbow_settled)
    shoulder_hold = [v for t, v in _wave_points(document, "ParamArmRA")
                     if 1.8 <= t <= 2.5]
    assert shoulder_hold and all(v > 0.89 for v in shoulder_hold)


def test_wave_counterweight_is_small_and_every_track_returns_to_half():
    document = _wave_document()
    curves = {c["Id"]: points_of(c) for c in document["Curves"]}
    for parameter_id in ("ParamAngleZ", "ParamAngleX", "ParamBodyAngleX"):
        values = [v for _t, v in curves[parameter_id]]
        displacement = max(abs(v - 0.5) for v in values)
        assert 0.01 < displacement <= 0.08, (
            f"{parameter_id} 的反向配重幅度过小或喧宾夺主: {displacement}")

    for parameter_id, points in curves.items():
        assert points[-1][0] == pytest.approx(4.2)
        assert points[-1][1] == pytest.approx(0.5, abs=1e-6), parameter_id
        assert points[0] == pytest.approx((0.0, 0.5), abs=1e-6), parameter_id


def test_wave_without_elbow_parameter_keeps_shoulder_only_track():
    document = _wave_document(include_elbow=False)
    curve_ids = {c["Id"] for c in document["Curves"]}
    assert "ParamArmRA" in curve_ids
    assert "ParamArmRB" not in curve_ids
    assert all(c["Segments"] for c in document["Curves"])
    assert document["Meta"]["CurveCount"] == len(document["Curves"])

    shoulder = _wave_points(document, "ParamArmRA")
    assert max(v for _t, v in shoulder) == pytest.approx(0.95, abs=0.005)
    assert shoulder[-1][1] == pytest.approx(0.5)


def test_invalid_builder_parameters_are_rejected():
    with pytest.raises(ValueError):
        Motion3Builder(fps=0)
    with pytest.raises(ValueError):
        Motion3Builder(duration=-1)
