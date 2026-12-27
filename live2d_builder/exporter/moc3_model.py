"""任意规模绑定数据 -> moc3 section 图（静态 + 参数形变键型编译路径）。

与 moc3_builder 的最小模型共用容器与校验层，区别在于本模块处理真实规模：
任意数量部件 / 网格 / 参数，顶点与 UV 由调用方给出。

已按官方内核实测确定的结构规则：
  * **顶点位置以单位坐标存储**（= 画布像素 / pixels_per_unit，相对原点）；
    RigSpec 的输入契约仍是画布像素，换算只发生在写出时。canvasInfo 各字段
    仍是像素（与官方 Haru 一致）。
  * 对象引用的带索引必须真实存在，**-1 会被判为 Data section invalid**；
    不被参数驱动的对象统一引用 band 0（空带）。
  * art_mesh.position_index_counts = 唯一顶点数（uv 段占 2x 个浮点数），
    art_mesh.vertex_counts = 索引条目数（position_index 段占该值个索引）。
  * **嵌套 warp（有 `parent_deformer_id`）的控制网格存父级的归一 (s,t) 空间**，
    因为内核把每一级的输出原样当作父级点阵的 (s,t)，不会按父级静止矩形再归一一次
    （规则 I，10 帧官方 Core 实测；子级若仍存模型像素，静止帧被线性放大 2×）。
    根级不受影响：`S_root` 是恒等，单位就是模型像素、以 0 为中心。
    见 `deformer_space_map`。

参数形变键型（对官方 Haru 全量 84 网格核实，见 tools/probe_haru_keyforms.py）：
  * binding i 与参数 i 一一对应；parameter.keyform_binding_{begin,counts}
    划出属于该参数的 binding 编号。
  * 对象的 keyform 数 == 其带内各 binding 键数之积（单参数即键数）。
  * keyform_position_begin_indices 全部为 16 浮点数（64 字节）的倍数，
    每个关键形占 2x唯一顶点数 个浮点数并补齐到 16 的倍数。
  * 一个带可引用多个 binding（官方存在 2-3 个的带），但多参数带的
    keyform 轴序尚未核实 —— 本模块只编译单参数带，多参数即报错。
  * 同一参数可以持有多个 binding：键值布局不同的网格各自成组，
    parameter.keyform_binding_{begin,counts} 划出该参数名下的连续 binding。

变形器：warp 已在真实产物里长期使用（静止网格 + 逐键点阵，成员顶点写 (s,t)），
rotation 的写出路径也已实现（角度/枢轴/缩放按实测的 ``p' = R·p + offset`` 落表），
rotation 直接驱动美术网格时已通过官方 Core 逐像素验收。rotation 与 warp **可以互相
嵌套**，两条边的坐标口径不同，均已用官方 Core 逐字节验收（2026-11-10）：

  * ``warp`` 父=`rotation`：控制网格仍按模型单位写，成员网格按 (s,t)，与根级一致；
  * ``rotation`` 父=`warp`：内核把整棵子树平移了父 warp 静止格的 min，且 origin 用
    父 warp 的归一 (s,t) 表达 —— 前者由 ``deformer_origin_offsets`` 预先扣掉，后者
    在 ``_write_deformers`` 里按父级类型分支。

其余不支持的形态出现即报错、不静默丢弃：父链成环、父级既非 warp 也非 rotation。
变形器表在写出前按父链做拓扑规范化（``parent_first_deformer_order``），所以
``deformer.parent_deformer_indices`` 引用的槽位与作者的书写顺序无关。
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Callable, Dict, List, Optional, Sequence, Union

from core.logger import get_logger
from live2d_builder.exporter import moc3_sections as ms
from live2d_builder.exporter.moc3_container import CanvasInfo, Moc3Container

log = get_logger("exporter.moc3_model")

# position_index 是有符号 16 位索引，且按网格局部编号
_MAX_MESH_VERTICES = 32767

# 官方导出器对每个关键形的顶点位置按 64 字节（16 个 f32）对齐
_KEYFORM_POS_ALIGN = 16

# 画布像素 -> moc3 单位坐标的换算基准，也是 moc3 画布段与 model3.json
# ``Layout.PixelsPerUnit`` 的唯一来源：两处必须同值，否则运行时按 Layout 算出的
# 模型尺寸会和实际几何对不上（画布像素 / 本值 = 单位坐标跨度）。
DEFAULT_PIXELS_PER_UNIT = 100.0


def resolve_pixels_per_unit(canvas_width: float) -> float:
    """真实模型该用的换算基准：让单位坐标跨度恒为「1.0 × 高/宽」。

    为什么不能用固定 100：VTube Studio / Cubism 运行时**不会**替模型做自适应
    缩放，单位跨度直接决定模型占屏比例。1024×1536 的画布配 ppu=100 会得到
    10.24 × 15.36 单位（官方 Haru 是 2400×4500 @ ppu 2400，只有 1.0 × 1.875），
    实测在 VTS 里首屏被放大 5~7 倍，只能靠滚轮缩回来。
    以画布宽度为基准后，1024 与 4K（2731）得到同一量级的跨度。
    """
    width = float(canvas_width)
    if width <= 0.0:
        return DEFAULT_PIXELS_PER_UNIT
    return width


class UnsupportedRig(Exception):
    """绑定数据包含本模块尚未支持的形态。"""


@dataclass(frozen=True)
class MeshSpec:
    """一个画布网格：自带部件、自带一份顶点/UV/三角化。"""
    mesh_id: str
    vertices: Sequence[Sequence[float]]        # 画布像素坐标（相对画布原点）
    triangles: Sequence[Sequence[int]]         # 指向本网格 vertices 的三元组
    uvs: Sequence[Sequence[float]]             # 与 vertices 等长的 (u, v)
    draw_order: float = 0.0
    opacity: float = 1.0
    texture_index: int = 0
    part_id: str = ""
    deformer_id: str = ""                      # 挂在该 warp 变形器下（空=不挂）
    keyform_parameter_id: str = ""             # 单参数驱动（须在 parameters 声明）
    keyform_shapes: Sequence["KeyformShape"] = ()   # 逐键形状；非空则启用参数形变
    # 多参数带：((参数 id, 键值...), ...)，**第一个轴步长为 1**（F-06 实测定论，
    # 见 tools/probe_multiband_axis_order.py）。给出时 keyform_shapes 必须按展平序
    # index = Σ_j i_j·Π_{m<j}k_m 排列，且 keyform_parameter_id 可留空。
    keyform_axes: Sequence[Sequence] = ()
    skinning: Optional[dict] = None
    masks: Sequence[str] = ()

    @property
    def effective_part_id(self) -> str:
        return self.part_id or f"Part_{self.mesh_id}"


@dataclass(frozen=True)
class KeyformShape:
    """参数取 key_value 时本网格的形状（顶点数须与网格一致）。"""
    key_value: float
    vertices: Sequence[Sequence[float]]
    opacity: Optional[float] = None            # 未指定则沿用网格 opacity
    draw_order: Optional[float] = None         # 未指定则沿用网格 draw_order


@dataclass(frozen=True)
class DeformerGrid:
    """参数取 key_value 时变形器控制网格的点阵。"""
    key_value: float
    points: Sequence[Sequence[float]]          # (rows+1)*(cols+1) 个画布像素坐标


@dataclass(frozen=True)
class WarpDeformerSpec:
    """warp 变形器：(rows+1)x(cols+1) 控制点网格，驱动挂在它下面的网格。

    rows/cols 是**格子数**，顶点数是 (rows+1)*(cols+1) —— 对官方 Haru 实测确认。
    单个 grid 表示不随参数变化的静态网格；多个 grid 必须给出驱动参数。

    多参数带：``axes`` 给出 ``((参数 id, 键值元组), ...)`` 时，``grids`` 按展平序
    排列（``index = i0 + n0*i1 + n0*n1*i2 + ...``，**第一个轴步长为 1**，与网格键形
    同一定论）。一个部件往往同时被多个官方参数驱动（嘴：开合 × 口型 × 大小；
    眉：上下 × 角度 × 形状），而内核里**一个变形器只能挂一个带**，所以只能把
    多个参数合成一条多轴带，不能挂多个单轴带。
    """
    deformer_id: str
    rows: int
    cols: int
    grids: Sequence[DeformerGrid]
    parameter_id: str = ""
    parent_part_id: str = ""                   # 空字符串挂到第一个部件
    parent_deformer_id: str = ""               # 空字符串表示根变形器
    opacity: float = 1.0
    axes: Sequence[Sequence] = ()               # ((参数 id, 键值...), ...)；空 = 单轴

    @property
    def vertex_count(self) -> int:
        return (self.rows + 1) * (self.cols + 1)

    @property
    def key_values(self) -> tuple:
        return tuple(float(g.key_value) for g in self.grids)

    @property
    def axes_spec(self) -> tuple:
        """驱动轴 ``((参数 id, 键值元组), ...)``；单轴由 ``parameter_id`` 推出。"""
        if self.axes:
            return tuple((str(pid), tuple(float(v) for v in keys))
                         for pid, keys in self.axes)
        return ((self.parameter_id, self.key_values),)

    @property
    def is_keyformed(self) -> bool:
        return len(self.grids) > 1

    @property
    def deformer_type(self) -> int:
        return 0                                   # 官方 Haru: 0 = warp


@dataclass(frozen=True)
class RotationKeyform:
    """参数取 key_value 时 rotation 变形器的姿态。

    ``angle`` 是**角度制、正值 = 模型空间逆时针**（官方 Haru 的 253 个 rotation
    键形取值 −205.4..205.4，常见 179.1/180/181 这类整数，弧度制不可能长这样；
    朝向由 ``tools/probe_rotation_pixels.py`` 实测：+90° 把 x∈[0,2],y∈[0,1.5]
    的三角形转成 x∈[−1.5,0],y∈[0,2]）。

    ``origin`` 是**想绕的枢轴**，与网格顶点同一空间（**画布像素、原点居中、y 向上**）；
    编译器按实测的 ``p' = R·p + offset`` 关系换算成 ``(I − R)·origin`` 写入
    （``tools/probe_rotation_offset.py`` 在 0°/30°/60°/−45° 四个角度上逐像素验证）。
    ``scale`` 1.0 = 不放缩（2.0 实测两轴各翻倍，0 会把子树压没，负值等价于再转 180°）。
    ``reflect_*`` 实测在中性值下置 1 会让整棵子树不画，官方 Haru 也全为 0，
    所以产物侧必须保持 0（语义未定，不做臆测）。
    """
    key_value: float
    angle: float = 0.0
    origin: Sequence[float] = (0.0, 0.0)
    scale: float = 1.0
    reflect_x: int = 0
    reflect_y: int = 0
    opacity: float = 1.0


@dataclass(frozen=True)
class RotationDeformerSpec:
    """rotation 变形器：整棵子树绕 origin 刚体转 angle 度。

    与 warp 不同，挂在它下面的网格顶点**照旧存模型空间坐标**（官方 Haru：
    rotation 下 4 个网格顶点在像素模型空间，而 warp 下 80 个在 (s,t)）。
    单个 keyform = 不随参数变化；多个 keyform 必须给出驱动参数。
    """
    deformer_id: str
    keyforms: Sequence[RotationKeyform]
    base_angle: float = 0.0
    parameter_id: str = ""
    parent_part_id: str = ""
    parent_deformer_id: str = ""
    opacity: float = 1.0

    @property
    def key_values(self) -> tuple:
        return tuple(float(k.key_value) for k in self.keyforms)

    @property
    def axes_spec(self) -> tuple:
        """rotation 只有单轴（一条参数带），与 warp 的接口对齐。"""
        return ((self.parameter_id, self.key_values),)

    @property
    def is_keyformed(self) -> bool:
        return len(self.keyforms) > 1

    @property
    def deformer_type(self) -> int:
        return 1                                   # 官方 Haru: 1 = rotation


@dataclass(frozen=True)
class ParameterSpec:
    """参数声明；被网格引用时可携带逐键形状。"""
    parameter_id: str
    minimum: float = -30.0
    maximum: float = 30.0
    default: float = 0.0
    decimal_places: int = 2


@dataclass(frozen=True)
class RigSpec:
    """一次编译的完整输入。"""
    meshes: Sequence[MeshSpec]
    parameters: Sequence[ParameterSpec] = ()
    canvas_width: float = 512.0
    canvas_height: float = 512.0
    pixels_per_unit: float = DEFAULT_PIXELS_PER_UNIT
    deformers: Sequence[Union[WarpDeformerSpec, "RotationDeformerSpec"]] = ()
    deformer_count: int = 0
    uncompiled_deformers: Sequence[str] = ()   # 未能表达进 moc3 的变形器说明
    # 已编译但只是静态姿态的变形器（条目里没有参数绑定）。单列出来是为了
    # 不让「变形器已编译」被误读成「它会跟着参数动」。
    static_deformers: Sequence[str] = ()

    def validate(self) -> None:
        if self.deformer_count:
            raise UnsupportedRig(
                f"变形器数量与规格不符（{self.deformer_count} 个未给出规格），"
                f"编译结果会丢失绑定信息")
        if not self.meshes:
            raise UnsupportedRig("至少需要一个网格")
        param_by_id = {p.parameter_id: p for p in self.parameters}
        part_ids = {m.effective_part_id for m in self.meshes}
        deformer_ids = {d.deformer_id for d in self.deformers}
        seen = set()
        for mesh in self.meshes:
            if mesh.mesh_id in seen:
                raise UnsupportedRig(f"网格 id 重复: {mesh.mesh_id}")
            seen.add(mesh.mesh_id)
            _validate_mesh(mesh)
            if mesh.keyform_shapes:
                _validate_keyforms(mesh, param_by_id)
            if mesh.deformer_id and mesh.deformer_id not in deformer_ids:
                raise UnsupportedRig(
                    f"{mesh.mesh_id}: 引用了不存在的变形器 {mesh.deformer_id}")
        mesh_ids = {mesh.mesh_id for mesh in self.meshes}
        mask_graph = {mesh.mesh_id: tuple(mesh.masks) for mesh in self.meshes}
        for mesh in self.meshes:
            if len(set(mesh.masks)) != len(mesh.masks):
                raise UnsupportedRig(f"{mesh.mesh_id}: 裁剪来源重复")
            if any(mask not in mesh_ids for mask in mesh.masks):
                raise UnsupportedRig(f"{mesh.mesh_id}: 裁剪来源不存在")
        visiting, done = set(), set()

        def visit_mask(name):
            if name in visiting:
                raise UnsupportedRig(f"{name}: 裁剪来源存在循环")
            if name in done:
                return
            visiting.add(name)
            for source in mask_graph[name]:
                visit_mask(source)
            visiting.remove(name)
            done.add(name)

        for name in mesh_ids:
            visit_mask(name)
        self._validate_deformers(param_by_id, part_ids)
        _validate_parameters(self.parameters)

    def _validate_deformers(self, param_by_id: Dict[str, ParameterSpec],
                            part_ids: set) -> None:
        seen: set = set()
        ids = []
        by_id = {d.deformer_id: d for d in self.deformers}
        for deformer in self.deformers:
            if deformer.deformer_id in seen:
                raise UnsupportedRig(f"变形器 id 重复: {deformer.deformer_id}")
            seen.add(deformer.deformer_id)
            ids.append(deformer.deformer_id)
        for deformer in self.deformers:
            if isinstance(deformer, WarpDeformerSpec):
                self._validate_warp(deformer)
            else:
                self._validate_rotation(deformer)
            parent_part = deformer.parent_part_id or (
                self.meshes[0].effective_part_id if self.meshes else "")
            if parent_part not in part_ids:
                raise UnsupportedRig(
                    f"{deformer.deformer_id}: 父部件 {parent_part} 不存在")
            if deformer.parent_deformer_id:
                # 这里只管「父级存不存在 / 是不是自己」。表里**父级排在子级之后**
                # 不是错误：写出前 compile_static_rig 会用
                # parent_first_deformer_order 把整张表拓扑规范化，槽位引用一起搬走。
                if deformer.parent_deformer_id not in ids:
                    raise UnsupportedRig(
                        f"{deformer.deformer_id}: 父变形器 "
                        f"{deformer.parent_deformer_id} 不存在")
                if deformer.parent_deformer_id == deformer.deformer_id:
                    raise UnsupportedRig(
                        f"{deformer.deformer_id}: 父变形器不能是自身")
                parent_type = by_id[deformer.parent_deformer_id]
                # rotation 与 warp 互为父子的两条边都**受支持**，但各自的坐标口径不同：
                #   * warp 父=rotation：控制网格按模型单位存，成员网格按 (s,t)，
                #     与根级 warp 相同（官方 Core 逐像素验收，2026-11-10）；
                #   * rotation 父=warp：内核把整棵子树平移了父 warp 静止格的 min，
                #     且 origin 用父 warp 的归一 (s,t) 表达 —— 两条都由
                #     ``deformer_origin_offsets`` / ``_write_deformers`` 落地。
                if isinstance(deformer, RotationDeformerSpec) and isinstance(
                        parent_type, WarpDeformerSpec):
                    reference_rect(parent_type, param_by_id)   # 退化网格要早点报
                elif isinstance(deformer, WarpDeformerSpec) and isinstance(
                        parent_type, RotationDeformerSpec):
                    pass    # 两类边都不再拒绝
            if deformer.is_keyformed:
                if not getattr(deformer, "axes", ()) and not deformer.parameter_id:
                    raise UnsupportedRig(
                        f"{deformer.deformer_id}: 多个键形必须给出驱动参数")
                _validate_deformer_keys(deformer, param_by_id)

    @staticmethod
    def _validate_warp(deformer: WarpDeformerSpec) -> None:
        if deformer.rows < 1 or deformer.cols < 1:
            raise UnsupportedRig(f"{deformer.deformer_id}: rows/cols 必须 >= 1")
        if not deformer.grids:
            raise UnsupportedRig(f"{deformer.deformer_id}: 至少要一个控制网格")
        for grid in deformer.grids:
            if len(grid.points) != deformer.vertex_count:
                raise UnsupportedRig(
                    f"{deformer.deformer_id}: 网格点数 {len(grid.points)} "
                    f"!= (rows+1)x(cols+1) = {deformer.vertex_count}")
            for x, y in grid.points:
                if not (math.isfinite(x) and math.isfinite(y)):
                    raise UnsupportedRig(
                        f"{deformer.deformer_id}: 控制点坐标非有限值")

    @staticmethod
    def _validate_rotation(deformer: RotationDeformerSpec) -> None:
        if not deformer.keyforms:
            raise UnsupportedRig(
                f"{deformer.deformer_id}: 至少要一个键形，否则画面没有可插值姿态")
        for keyform in deformer.keyforms:
            ox, oy = keyform.origin
            if not all(math.isfinite(v) for v in
                       (keyform.angle, keyform.scale, ox, oy,
                        keyform.key_value)):
                raise UnsupportedRig(
                    f"{deformer.deformer_id}: 键形字段必须为有限值")


def _validate_deformer_keys(deformer,
                            param_by_id: Dict[str, ParameterSpec]) -> None:
    """逐轴校验键值，并核对键形数 = 各轴键数之积。

    多轴时每一条都单独成立：内核按参数值在键之间插值，参数跑到键区间之外时**不做
    钳制**而是越界读取（实测 Cubism Core 5.0.0：键值 (0,1) 的参数在 ±30 上渲染即
    段错误），所以每个轴的首/末键都必须等于该参数的 min/max。

    数量核对只对 warp 有意义：warp 的键值写在 ``axes`` 里、控制网格写在 ``grids``
    里，两者必须对得上；rotation 的键值本来就是从 ``keyforms`` 逐条取出来的，
    数量天然相等。
    """
    axes = deformer.axes_spec
    for pid, values in axes:
        param = param_by_id.get(pid)
        if param is None:
            raise UnsupportedRig(
                f"{deformer.deformer_id}: 参数 {pid} 未声明")
        if len(values) < 2:
            raise UnsupportedRig(
                f"{deformer.deformer_id}: 参数 {pid} 至少需要 2 个键值")
        if not all(a < b for a, b in zip(values, values[1:])):
            raise UnsupportedRig(
                f"{deformer.deformer_id}: 参数 {pid} 的键值必须严格递增"
                f"（{list(values)}）")
        for v in values:
            if not param.minimum <= v <= param.maximum:
                raise UnsupportedRig(
                    f"{deformer.deformer_id}: 键值 {v} 超出参数 "
                    f"{param.parameter_id} 的区间")
        if not math.isclose(values[0], param.minimum, abs_tol=1e-9) or \
                not math.isclose(values[-1], param.maximum, abs_tol=1e-9):
            raise UnsupportedRig(
                f"{deformer.deformer_id}: 参数 {param.parameter_id} 的键值 "
                f"{list(values)} 必须覆盖完整区间 "
                f"[{param.minimum}, {param.maximum}]，否则内核在区间外的取值上越界")
    if isinstance(deformer, WarpDeformerSpec):
        expected = keyform_grid_size(axes)
        if len(deformer.grids) != expected:
            raise UnsupportedRig(
                f"{deformer.deformer_id}: 控制网格数 {len(deformer.grids)} "
                f"与各轴键数之积 {expected} 不符（展平序 = 第一个轴步长为 1）")


def _validate_mesh(mesh: MeshSpec) -> None:
    count = len(mesh.vertices)
    if count < 3:
        raise UnsupportedRig(f"{mesh.mesh_id}: 顶点数 {count} 少于 3")
    if count > _MAX_MESH_VERTICES:
        raise UnsupportedRig(
            f"{mesh.mesh_id}: 顶点数 {count} 超过有符号 16 位索引上限 "
            f"{_MAX_MESH_VERTICES}")
    if len(mesh.uvs) != count:
        raise UnsupportedRig(
            f"{mesh.mesh_id}: UV 数 {len(mesh.uvs)} 与顶点数 {count} 不符")
    for x, y in mesh.vertices:
        if not (math.isfinite(x) and math.isfinite(y)):
            raise UnsupportedRig(f"{mesh.mesh_id}: 顶点坐标非有限值")
    for u, v in mesh.uvs:
        if not (math.isfinite(u) and math.isfinite(v)):
            raise UnsupportedRig(f"{mesh.mesh_id}: UV 坐标非有限值")
    for tri in mesh.triangles:
        if len(tri) != 3:
            raise UnsupportedRig(f"{mesh.mesh_id}: 三角形不是三元组")
        for index in tri:
            if not 0 <= index < count:
                raise UnsupportedRig(
                    f"{mesh.mesh_id}: 三角形索引 {index} 越界（顶点数 {count}）")


def _validate_parameters(parameters: Sequence[ParameterSpec]) -> None:
    seen = set()
    for param in parameters:
        if param.parameter_id in seen:
            raise UnsupportedRig(f"参数 id 重复: {param.parameter_id}")
        seen.add(param.parameter_id)
        if not param.minimum < param.maximum:
            raise UnsupportedRig(
                f"{param.parameter_id}: min 必须小于 max")
        if not param.minimum <= param.default <= param.maximum:
            raise UnsupportedRig(
                f"{param.parameter_id}: default 超出 min/max 区间")


def _mesh_axes(mesh: MeshSpec) -> tuple:
    """网格的驱动轴：``((参数 id, 键值元组), ...)``，**第一个轴步长为 1**。

    多轴必须显式给出 ``keyform_axes``（轴序由实测定论钉住，不猜）；单轴沿用
    ``keyform_parameter_id``，键值取自逐键形状。
    """
    if mesh.keyform_axes:
        return tuple((str(pid), tuple(float(v) for v in keys))
                     for pid, keys in mesh.keyform_axes)
    return ((mesh.keyform_parameter_id,
             tuple(float(k.key_value) for k in mesh.keyform_shapes)),)


def keyform_grid_size(axes) -> int:
    """展平后的关键形数 = 各轴键数之积。"""
    size = 1
    for _, keys in axes:
        size *= len(keys)
    return size


def _validate_keyforms(mesh: MeshSpec,
                       param_by_id: Dict[str, ParameterSpec]) -> None:
    axes = _mesh_axes(mesh)
    # 先查「至少两个键形」——顺序与文案都保持与旧行为一致。
    if len(mesh.keyform_shapes) < 2:
        raise UnsupportedRig(
            f"{mesh.mesh_id}: 参数形变至少需要 2 个键形（当前 "
            f"{len(mesh.keyform_shapes)}），无参数形变请走静态路径")
    for pid, keys in axes:
        if not pid:
            raise UnsupportedRig(
                f"{mesh.mesh_id}: 给了 keyform_shapes 但缺少 keyform_parameter_id")
        param = param_by_id.get(pid)
        if param is None:
            raise UnsupportedRig(
                f"{mesh.mesh_id}: 参数 {pid} 未在 RigSpec.parameters 声明")
        if len(keys) < 2:
            raise UnsupportedRig(
                f"{mesh.mesh_id}: 参数 {pid} 至少需要 2 个键值")
        if any(not math.isfinite(v) for v in keys):
            raise UnsupportedRig(f"{mesh.mesh_id}: 参数 {pid} 的键值非有限值")
        if not all(a < b for a, b in zip(keys, keys[1:])):
            raise UnsupportedRig(
                f"{mesh.mesh_id}: 参数 {pid} 的键值必须严格递增（{list(keys)}）")
        for v in keys:
            if not param.minimum <= v <= param.maximum:
                raise UnsupportedRig(
                    f"{mesh.mesh_id}: 键值 {v} 超出参数 {pid} 的 "
                    f"[{param.minimum}, {param.maximum}] 区间")
        # 键值必须**覆盖参数的完整区间**。内核按参数值在键之间插值，参数跑到键区间
        # 之外时不做钳制而是越界读取（实测 Cubism Core 5.0.0：键值 (0, 1) 的参数在
        # -30 / 30 / ±5 上渲染即段错误，而 0 / 1 正常）。官方导出器的键永远落在参数的
        # min / default / max 上，因此这里不接受「只覆盖一段」的键。
        if not math.isclose(keys[0], param.minimum, abs_tol=1e-9):
            raise UnsupportedRig(
                f"{mesh.mesh_id}: 参数 {pid} 的首个键值 {keys[0]} 必须等于参数下限 "
                f"{param.minimum}（键值须覆盖 [min, max]，否则内核在区间外的取值上越界）")
        if not math.isclose(keys[-1], param.maximum, abs_tol=1e-9):
            raise UnsupportedRig(
                f"{mesh.mesh_id}: 参数 {pid} 的末个键值 {keys[-1]} 必须等于参数上限 "
                f"{param.maximum}（键值须覆盖 [min, max]，否则内核在区间外的取值上越界）")
    expected = keyform_grid_size(axes)
    if len(mesh.keyform_shapes) != expected:
        raise UnsupportedRig(
            f"{mesh.mesh_id}: 键形数 {len(mesh.keyform_shapes)} 与各轴键数之积 "
            f"{expected} 不符（展平序 = 第一个轴步长为 1）")
    vertex_count = len(mesh.vertices)
    for shape in mesh.keyform_shapes:
        if len(shape.vertices) != vertex_count:
            raise UnsupportedRig(
                f"{mesh.mesh_id}: 键值为 {shape.key_value} 的键形顶点数 "
                f"{len(shape.vertices)} 与网格顶点数 {vertex_count} 不符")
        for x, y in shape.vertices:
            if not (math.isfinite(x) and math.isfinite(y)):
                raise UnsupportedRig(f"{mesh.mesh_id}: 键形顶点坐标非有限值")


def keyform_groups(spec: RigSpec) -> tuple:
    """返回 ``(bindings, bands)``。

    * ``binding`` = ``(参数 id, 键值元组)``，**按参数声明顺序去重排列** —— 这样同名
      参数名下的 binding 编号连续，``parameter.keyform_binding_begin/counts`` 才是
      合法区间（同一参数可有多个 binding，不同键布局）。
    * ``band`` = ``binding`` 的有序元组；**带内顺序即 keyform 展平轴序**，第一个
      binding 步长为 1（实测定论：F-06 / tools/probe_multiband_axis_order.py）。
      单参数带就是只含一个 binding 的带。

    来源两类：带逐键形状的网格，以及带多个控制网格的变形器。
    """
    order = [p.parameter_id for p in spec.parameters]
    position = {pid: i for i, pid in enumerate(order)}
    bindings: List[tuple] = []
    seen: Dict[tuple, int] = {}

    def register(pid: str, values: tuple) -> tuple:
        key = (pid, tuple(values))
        if key not in seen:
            seen[key] = len(bindings)
            bindings.append(key)
        return key

    bands: List[tuple] = []
    for mesh in spec.meshes:
        if mesh.keyform_shapes:
            bands.append(tuple(register(pid, values)
                               for pid, values in _mesh_axes(mesh)))
    for deformer in spec.deformers:
        if deformer.is_keyformed:
            bands.append(tuple(register(pid, values)
                               for pid, values in deformer.axes_spec))

    bindings.sort(key=lambda b: position.get(b[0], len(order)))
    # 同一个键值布局（含多轴组合）只占一个带：多个网格/变形器共用同一带。
    unique: List[tuple] = []
    seen_bands: set = set()
    for band in bands:
        if band not in seen_bands:
            seen_bands.add(band)
            unique.append(band)
    return bindings, unique


def parent_first_deformer_order(
    deformers: Sequence[Union[WarpDeformerSpec, RotationDeformerSpec]],
) -> List[Union[WarpDeformerSpec, RotationDeformerSpec]]:
    """把变形器表排成「父级一定在子级之前」；表里有环时**原样返回**。

    为什么由写出层负责：moc3 的父链按**槽位下标**引用
    （``deformer.parent_deformer_indices`` = ``ids.index(...)``，
    ``art_mesh.parent_deformer_indices`` 同理），而官方 Core 只被实测过「父级在前」
    这一种表（Task 1 的父子链门、Task 1.5 的嵌套空间基准全部建立在这上面）。
    ``under`` 接通后表序由 ``DEFAULT_WARP_DEFORMERS`` 的书写顺序决定，没人保证
    父在前，所以在这里把它钉住，而不是留给作者的手感。

    稳定性与中性是这条函数的契约，两条都有测试盯着：

      * **没有父级时输出与输入同一批对象、同一个顺序**（Kahn 第一轮就按原始下标
        把全部条目取出）。今天的产物 13/13 都是根级，写出层因此不可能被这次规范化
        改动一个字节 —— 由黄金夹具
        ``tests/unit/test_moc3_deformers.py::test_root_level_warp_bytes_are_unchanged_by_the_space_map``
        与 ``test_parent_first_ordering_is_a_no_op_without_parents`` 两头钉住。
      * **成环时不猜顺序**：拓扑无解就原样交回，让 ``deformer_space_map`` 用它那条
        点名整条链的「父链成环」报错收尾（既有契约
        ``tests/unit/test_moc3_deformers.py::test_warp_parent_cycle_is_refused``）。
        规范化要是把环吞掉，报错会退化成「某个槽位找不到」这种误导。

    这里只做**顺序**，不校验引用：未声明父级与自父仍归
    ``RigSpec._validate_deformers``，那份逻辑不在这儿重复一遍，免得两处漂移。
    """
    items = list(deformers)
    declared = {deformer.deformer_id for deformer in items}
    placed: set = set()
    remaining = list(range(len(items)))
    ordered: List[Union[WarpDeformerSpec, RotationDeformerSpec]] = []
    while remaining:
        ready = [index for index in remaining
                 if not (items[index].parent_deformer_id
                         and items[index].parent_deformer_id in declared
                         and items[index].parent_deformer_id not in placed)]
        if not ready:
            return items                     # 环：交给 deformer_space_map 报错
        taken = set(ready)
        remaining = [index for index in remaining if index not in taken]
        for index in ready:
            ordered.append(items[index])
            placed.add(items[index].deformer_id)
    return ordered


def deformer_origin_offsets(spec: RigSpec) -> Dict[str, tuple]:
    """「rotation 父=warp」那条边让内核平移整棵子树的量（模型像素）。

    官方 Core 实测（2026-11-10）：父 warp 的静止控制格为 −200..200 / −180..220 时，
    一条**恒等**的 rotation（挂在它下面）把子网格整体挪到 (−200,−180) —— 位移量正好
    是父 warp 静止格的 min；把控制格的尺寸换掉、位移量随之等于新 min，尺度不变。
    所以内核把 rotation 及其整棵子树当成「以父 warp 静止格 min 为原点」的坐标来算。

    写出去之前必须把该子树的所有坐标减去同一个 min，静止帧才与「不挂变形器」重合；
    父 warp 自己的形变（键形）仍然作用在这棵子树之上，不需要额外处理。

    返回 ``{deformer_id: (dx, dy)}``；没有这条边时为空字典（绝大多数模型）。
    """
    by_id = {d.deformer_id: d for d in spec.deformers}
    param_by_id = {p.parameter_id: p for p in spec.parameters}
    out: Dict[str, tuple] = {}
    building: set = set()

    def of(deformer_id: str) -> tuple:
        if deformer_id in out:
            return out[deformer_id]
        deformer = by_id.get(deformer_id)
        if deformer is None or not deformer.parent_deformer_id:
            return (0.0, 0.0)
        if deformer_id in building:
            # 成环：validation / deformer_space_map 会点名报错，这里不抢话语权
            return (0.0, 0.0)
        building.add(deformer_id)
        try:
            parent = by_id.get(str(deformer.parent_deformer_id))
            base = of(deformer.parent_deformer_id)
            if (isinstance(deformer, RotationDeformerSpec)
                    and isinstance(parent, WarpDeformerSpec)):
                rect = reference_rect(parent, param_by_id)
                # 父级写出去之后的静止格 min = 原始 min − base；子树还要再减 base，
                # 净效果就是「父级**原始**静止格 min」，这里写成推导形式便于对照实测。
                value = (base[0] + (rect[0] - base[0]),
                         base[1] + (rect[1] - base[1]))
            else:
                value = base
            out[deformer_id] = value
            return value
        finally:
            building.discard(deformer_id)

    for deformer in spec.deformers:
        of(deformer.deformer_id)
    return {key: value for key, value in out.items()
            if abs(value[0]) > 1e-9 or abs(value[1]) > 1e-9}


def apply_deformer_offsets(spec: RigSpec) -> RigSpec:
    """把 ``deformer_origin_offsets`` 的平移预先扣进几何里。

    只动「模型像素」口径的输入（网格顶点、网格键形顶点、warp 控制网格、rotation
    枢轴）；(s,t) 之类的归一换算在写出时才发生，扣同一个平移后归一结果不变。
    """
    offsets = deformer_origin_offsets(spec)
    if not offsets:
        return spec

    def shifted(points, deformer_id):
        dx, dy = offsets.get(deformer_id, (0.0, 0.0))
        if not dx and not dy:
            return points
        return [(float(x) - dx, float(y) - dy) for x, y in points]

    meshes = []
    for mesh in spec.meshes:
        meshes.append(replace(
            mesh,
            vertices=shifted(mesh.vertices, mesh.deformer_id),
            keyform_shapes=[
                replace(shape,
                        vertices=shifted(shape.vertices, mesh.deformer_id))
                for shape in mesh.keyform_shapes]))
    parent_of = {d.deformer_id: str(d.parent_deformer_id or "")
                 for d in spec.deformers}
    deformers = []
    for deformer in spec.deformers:
        if isinstance(deformer, WarpDeformerSpec):
            deformers.append(replace(deformer, grids=[
                DeformerGrid(grid.key_value,
                             shifted(grid.points, deformer.deformer_id))
                for grid in deformer.grids]))
        else:
            # 枢轴按**父级**的平移量扣，而不是自己的：父级是 warp 时 origin 走父 warp
            # 的归一 (s,t)，那条边的 grid-min 平移只作用于子树的几何，不作用于 st
            # （st 是相对父级静止格定义的，扣完再归一反而把枢轴推出网格）。
            deformers.append(replace(deformer, keyforms=[
                replace(keyform,
                        origin=shifted([keyform.origin],
                                       parent_of[deformer.deformer_id])[0])
                for keyform in deformer.keyforms]))
    return replace(spec, meshes=meshes, deformers=deformers)


def _subdivide_rotation_keyforms(spec: RigSpec, max_error_px: float = 0.125) -> RigSpec:
    """Bound the pivot drift caused by Core's linear translation interpolation.

    Core interpolates the stored angle and translation independently. The
    translation ``(I - R(angle)) * pivot`` is curved even when angle and pivot
    vary linearly. Three keys at -160/0/160 degrees can therefore separate a
    limb by hundreds of pixels between its keys. Add keys without changing the
    authored angle, pivot, scale or opacity curves.

    For a segment with angular change a (radians), pivot radius r and pivot
    displacement d, the second derivative of that translation is bounded by
    a*a*r + 2*abs(a)*d. Linear interpolation error on n subdivisions is at most
    that bound / (8*n*n). Measure the bound in local model pixels, including
    the parent-warp origin convention used by the binary writer.
    """
    if not math.isfinite(max_error_px) or max_error_px <= 0:
        raise ValueError("max_error_px must be finite and positive")
    types = {d.deformer_id: d for d in spec.deformers}
    parameters = {p.parameter_id: p for p in spec.parameters}
    deformers = []
    changed = False
    for deformer in spec.deformers:
        if not isinstance(deformer, RotationDeformerSpec) or not deformer.is_keyformed:
            deformers.append(deformer)
            continue
        parent = types.get(deformer.parent_deformer_id)
        rect = reference_rect(parent, parameters) if isinstance(parent, WarpDeformerSpec) else None
        x0, y0 = (rect[0], rect[1]) if rect is not None else (0.0, 0.0)
        keys = [deformer.keyforms[0]]
        for left, right in zip(deformer.keyforms, deformer.keyforms[1:]):
            angle = math.radians(float(right.angle) - float(left.angle))
            radius = max(math.hypot(float(k.origin[0]) - x0,
                                    float(k.origin[1]) - y0) for k in (left, right))
            distance = math.hypot(float(right.origin[0]) - float(left.origin[0]),
                                  float(right.origin[1]) - float(left.origin[1]))
            curvature = angle * angle * radius + 2.0 * abs(angle) * distance
            if not math.isfinite(curvature):
                raise UnsupportedRig(f"{deformer.deformer_id}: rotation interpolation exceeds numeric limits")
            pieces = max(1, math.ceil(math.sqrt(curvature / (8.0 * max_error_px))))
            if len(keys) + pieces > 16384:
                raise UnsupportedRig(f"{deformer.deformer_id}: rotation requires more than 16384 precision keys")
            for index in range(1, pieces):
                t = index / pieces
                def blend(a, b):
                    return float(a) + (float(b) - float(a)) * t
                keys.append(RotationKeyform(
                    key_value=blend(left.key_value, right.key_value),
                    angle=blend(left.angle, right.angle),
                    origin=tuple(blend(a, b) for a, b in zip(left.origin, right.origin)),
                    scale=blend(left.scale, right.scale),
                    opacity=blend(left.opacity, right.opacity),
                    reflect_x=left.reflect_x, reflect_y=left.reflect_y))
            keys.append(right)
        if len(keys) != len(deformer.keyforms):
            changed = True
            deformers.append(replace(deformer, keyforms=keys))
        else:
            deformers.append(deformer)
    return replace(spec, deformers=deformers) if changed else spec


def compile_static_rig(spec: RigSpec) -> Moc3Container:
    """编译模型：静态几何 + 可选的参数形变键型。"""
    spec.validate()
    # 「rotation 父=warp」那条边会让内核平移整棵子树，先把补偿扣进几何再算槽位/
    # 空间基准，后面的规则（含 deformer_space_map 的逐级归一）就都作用在同一个
    # 坐标系里，不需要各分支各自记账。
    spec = apply_deformer_offsets(spec)
    spec = _subdivide_rotation_keyforms(spec)
    # 表序规范化必须发生在**任何槽位被算出来之前**：warps/rotations 两张子表、
    # deformer.ids、deformer.parent_deformer_indices、art_mesh.parent_deformer_indices
    # 全部从这一份 spec.deformers 取索引，一起搬走才不会新旧索引混用。
    ordered = parent_first_deformer_order(spec.deformers)
    if any(got is not want for got, want in zip(ordered, spec.deformers)):
        # 规范化**必须可见**：它改变槽位下标，而槽位下标进产物字节
        # （band 去重顺序、位置池顺序都跟着表序走）。官方 Core 只被实测过
        # 「父级在前」那一种表，所以这里是把产物搬到被量过的那一种上，
        # 不是「顺序无关」的免费操作。不记一条，读产物字节差异的人就只能自己猜
        # 是哪一处动的。
        log.info("变形器表按父链做了 parent-first 规范化：%s -> %s"
                 % ([d.deformer_id for d in spec.deformers],
                    [d.deformer_id for d in ordered]))
    spec = replace(spec, deformers=ordered)
    # 仍按 V3_03 写出：moc3 v5 的 count info 与 section 表都和 v3_03 不同
    # （见 moc3_sections.build_layout 的说明），改版本字节会被官方 Core 判为不一致。
    doc = Moc3Container(version=ms.MocVersion.V3_03)
    doc.canvas = CanvasInfo(
        pixels_per_unit=spec.pixels_per_unit,
        origin_x=spec.canvas_width / 2.0,
        origin_y=spec.canvas_height / 2.0,
        canvas_width=spec.canvas_width,
        canvas_height=spec.canvas_height,
    )

    meshes = list(spec.meshes)
    params = list(spec.parameters)
    count = len(meshes)
    # warp 与 rotation 是两张独立的子表，各自的数组只列本类型的条目
    warps = [d for d in spec.deformers if isinstance(d, WarpDeformerSpec)]
    rotations = [d for d in spec.deformers
                 if isinstance(d, RotationDeformerSpec)]

    # bindings = 去重的 (参数 id, 键值元组)；bands = 每个被驱动元素一个带，
    # 带内可含多个 binding（多参数带），其顺序即 keyform 展平轴序。
    bindings, bands = keyform_groups(spec)
    band_of_group = {band: 1 + j for j, band in enumerate(bands)}

    uv: List[float] = []
    indices: List[int] = []
    positions: List[float] = []
    uv_begin: List[int] = []
    index_begin: List[int] = []
    # 官方语义（对 Haru.moc3 实测，见 docs/native-runtime.md）：
    # ``art_mesh.position_index_counts`` = **唯一顶点数**，``vertex_counts`` = **索引条目数**，
    # 与字面直觉相反：前者对应 uv 段（每顶点 2 个 f32），后者对应 position_index 段。
    unique_vertex_counts: List[int] = []
    index_entry_counts: List[int] = []
    mesh_keyform_counts: List[int] = []
    mesh_keyform_begin: List[int] = []
    keyform_pos_begin: List[int] = []
    keyform_opacities: List[float] = []
    keyform_draw_orders: List[float] = []
    param_by_id = {p.parameter_id: p for p in params}
    # 挂在 warp 下的网格：顶点写成控制网格内的 (s, t)，而不是模型空间
    # 只有 warp 会改变成员网格的顶点空间（(s,t)）；rotation 下顶点照旧是模型空间。
    # 参考矩形一律取**规格里的模型像素静止形**：`deformer_space_map` 那套逐级映射
    # 只作用在点阵上，顶点这条不需要预映 —— 归一对同一条轴的线性映射自抵消，
    # 实测写出的 (s,t) 与 `deformer_space_map`  docstring 的规则 I 一致（用例
    # ``tests/unit/test_moc3_deformers.py::test_space_map_uses_the_parents_rest_rect_for_every_keyform``）。
    mesh_rects = {d.deformer_id: reference_rect(d, param_by_id)
                  for d in warps}

    def pool_vertices(mesh: MeshSpec):
        rect = mesh_rects.get(mesh.deformer_id)
        if rect is None:
            return lambda verts: verts
        return lambda verts: to_grid_st(verts, rect)

    def append_keyform_positions(shape_vertices, in_units=True) -> int:
        # 官方导出器把每个关键形的顶点位置起点对齐到 16 个 f32
        pad = -len(positions) % _KEYFORM_POS_ALIGN
        positions.extend([0.0] * pad)
        begin = len(positions)
        unit = 1.0 / spec.pixels_per_unit if in_units else 1.0
        for x, y in shape_vertices:
            # moc3 里存的是**单位坐标**（= 画布像素 / pixels_per_unit，相对原点）。
            # 实测依据见 tools/probe_ppu_convention.py：存画布像素会让模型被放大约
            # ppu 倍而整体移出画面，真实导出在官方运行时里一个像素都画不出来。
            # 例外：挂在 warp 下的网格存 (s, t)，它本身无量纲，不再除以 ppu。
            positions.append(float(x) * unit)
            positions.append(float(y) * unit)
        return begin

    for mesh in meshes:
        to_pool = pool_vertices(mesh)
        # 只有 warp 子网格的顶点被换成无量纲的 (s,t)，不能再除 ppu；
        # rotation 子网格仍是模型像素坐标，照旧换算。
        in_units = mesh.deformer_id not in mesh_rects
        uv_begin.append(len(uv))
        index_begin.append(len(indices))
        for u, v in mesh.uvs:
            uv.append(float(u))
            uv.append(float(v))
        for tri in mesh.triangles:
            indices.extend(int(i) for i in tri)
        index_entry_counts.append(len(mesh.triangles) * 3)   # 索引条目数
        unique_vertex_counts.append(len(mesh.vertices))      # 唯一顶点数

        mesh_keyform_begin.append(len(keyform_pos_begin))
        if mesh.keyform_shapes:
            mesh_keyform_counts.append(len(mesh.keyform_shapes))
            for shape in mesh.keyform_shapes:
                keyform_pos_begin.append(
                    append_keyform_positions(to_pool(shape.vertices), in_units))
                keyform_opacities.append(
                    mesh.opacity if shape.opacity is None else float(shape.opacity))
                keyform_draw_orders.append(
                    mesh.draw_order if shape.draw_order is None
                    else float(shape.draw_order))
        else:
            mesh_keyform_counts.append(1)
            keyform_pos_begin.append(
                append_keyform_positions(to_pool(mesh.vertices), in_units))
            keyform_opacities.append(float(mesh.opacity))
            keyform_draw_orders.append(float(mesh.draw_order))

    total_keyforms = len(keyform_pos_begin)

    # warp 变形器的控制网格与网格关键形共用同一个位置池（同样 16 f32 对齐）。
    # rotation 变形器没有位置池：它的键形只有角度/原点/缩放，另表存放。
    #
    # 嵌套 warp 的空间基准（规则 I）：第 D 级的点阵写成 `S_D(模型像素)`，也就是
    # **父级的归一 (s,t) 空间**。根级（parent_deformer_id 为空）走原来那条分支，
    # 坐标一个字节都不经过映射 —— `S_root` 是恒等，所以「根级不许变」是结构性的。
    space_map = deformer_space_map(spec)
    warp_keyform_begin: List[int] = []
    warp_keyform_pos_begin: List[int] = []
    warp_keyform_opacities: List[float] = []
    running = 0
    for deformer in warps:
        warp_keyform_begin.append(running)
        nested = bool(deformer.parent_deformer_id)
        to_space = space_map[deformer.deformer_id]
        for grid in deformer.grids:
            points = grid.points if not nested else [to_space(p) for p in grid.points]
            warp_keyform_pos_begin.append(append_keyform_positions(points))
            warp_keyform_opacities.append(float(deformer.opacity))
        running += len(deformer.grids)
    total_warp_keyforms = running

    _set_counts(doc, count, params, uv, indices, positions,
                total_keyforms, bindings, bands, len(spec.deformers),
                total_warp_keyforms, len(rotations),
                sum(len(d.keyforms) for d in rotations))
    _write_parts(doc, meshes)
    _write_deformers(doc, spec, warps, rotations, band_of_group,
                     warp_keyform_begin, warp_keyform_pos_begin,
                     warp_keyform_opacities, param_by_id)
    _write_meshes(doc, meshes, unique_vertex_counts, index_entry_counts,
                  uv_begin, index_begin, mesh_keyform_counts, mesh_keyform_begin,
                  band_of_group, spec)
    _write_geometry(doc, uv, indices, positions,
                    keyform_pos_begin, keyform_opacities, keyform_draw_orders)
    _write_bands(doc, bindings, bands)
    _write_parameters(doc, params, bindings)
    _write_draw_order(doc, count, [m.draw_order for m in meshes])
    return doc


def _deformer_group(deformer) -> tuple:
    return deformer.axes_spec


def _axes_key_index(axes, param_by_id: Dict[str, ParameterSpec]) -> int:
    """各轴都取参数默认值时的展平序号（= ``grids`` 里"静止形"的下标）。"""
    index, stride = 0, 1
    for pid, keys in axes:
        param = param_by_id.get(pid)
        if param is None:
            raise UnsupportedRig(f"参数 {pid} 未声明")
        nearest = min(range(len(keys)), key=lambda i: abs(float(keys[i]) - float(param.default)))
        if not math.isclose(float(keys[nearest]), float(param.default), abs_tol=1e-6):
            raise UnsupportedRig(
                f"参数 {pid} 需要恰好一个键值等于参数默认值 {param.default}"
                f"（当前键值 {list(keys)}）——没有可用的静止形")
        index += nearest * stride
        stride *= len(keys)
    return index


def reference_rect(deformer: WarpDeformerSpec,
                   param_by_id: Dict[str, ParameterSpec]) -> tuple:
    """变形器「静止形」控制网格的轴对齐范围 (x0, y0, x1, y1)。

    内核把挂在 warp 下的网格顶点当作该网格内的 (s, t) 归一化坐标，再用控制网格
    映回模型空间（对官方 Haru 实测：warp 下 80 个网格的顶点全在 ~[0,1]，而
    rotation 下的 4 个在像素模型空间）。静止形 = 参数默认值对应的那一形。
    """
    if len(deformer.grids) == 1:
        grid = deformer.grids[0]
    else:
        index = _axes_key_index(deformer.axes_spec, param_by_id)
        if index >= len(deformer.grids):
            raise UnsupportedRig(
                f"{deformer.deformer_id}: 静止形下标 {index} 超出控制网格数 "
                f"{len(deformer.grids)}")
        grid = deformer.grids[index]
    xs = [float(p[0]) for p in grid.points]
    ys = [float(p[1]) for p in grid.points]
    if max(xs) <= min(xs) or max(ys) <= min(ys):
        raise UnsupportedRig(
            f"{deformer.deformer_id}: 控制网格退化（宽或高为 0），"
            f"无法把顶点换算成 (s, t)")
    _require_axis_lattice(deformer, xs, ys)
    return min(xs), min(ys), max(xs), max(ys)


def _require_axis_lattice(deformer: WarpDeformerSpec,
                          xs: Sequence[float], ys: Sequence[float]) -> None:
    """静止形必须是轴对齐规则点阵，否则线性 (s, t) 换算不成立。"""
    tol = 1e-4 * max(max(xs) - min(xs), max(ys) - min(ys))
    uniq_x = sorted({round(x, 9) for x in xs})
    uniq_y = sorted({round(y, 9) for y in ys})
    kept_x = [x for i, x in enumerate(uniq_x)
              if i == 0 or x - uniq_x[i - 1] > tol]
    kept_y = [y for i, y in enumerate(uniq_y)
              if i == 0 or y - uniq_y[i - 1] > tol]
    if len(kept_x) != deformer.cols + 1 or len(kept_y) != deformer.rows + 1:
        raise UnsupportedRig(
            f"{deformer.deformer_id}: 静止形控制网格不是轴对齐规则点阵"
            f"（x 有 {len(kept_x)} 列、y 有 {len(kept_y)} 行，应为 "
            f"{deformer.cols + 1}x{deformer.rows + 1}），"
            f"内核的 (s, t) 映射无法用线性换算复现")


def to_grid_st(vertices: Sequence[Sequence[float]], rect: tuple) -> List[tuple]:
    """模型空间顶点 -> 参考网格内的 (s, t)。"""
    x0, y0, x1, y1 = rect
    sx, sy = x1 - x0, y1 - y0
    return [((float(x) - x0) / sx, (float(y) - y0) / sy) for x, y in vertices]


def _identity_space(point: Sequence[float]) -> tuple:
    """根级的空间映射 = 恒等（模型像素原样交给写出层的 ÷ppu）。"""
    return (float(point[0]), float(point[1]))


def deformer_space_map(spec: RigSpec) -> Dict[str, Callable[[Sequence[float]], tuple]]:
    """每个 warp 变形器 -> 「模型像素 → 该变形器该写的坐标」的映射。

    官方 Core 的规则是**每一级的输出就是父级点阵的 (s, t)**，不会拿父级的静止矩形
    再归一一次。规则 N（每级按自身静止矩形重归一）与该规则在父/子矩形不同尺寸时
    给出完全不同的数值，实测反号；两条各自钉在仓库里的测试是
    ``tests/unit/test_moc3_deformers.py::test_nested_warp_lattice_is_written_in_the_parent_fraction_space``
    （父 ±150、子 ±100 时子级点阵 = 子区域在父 st 里的 1/6..5/6）与
    ``tests/unit/test_moc3_deformers.py::test_third_level_is_normalized_by_the_level_directly_above_it``
    （三级链逐级按上一级**写出去**的矩形归一）。官方渲染侧的同一约定由
    ``tests/unit/test_deformer_parent_chain.py`` 与
    ``tests/unit/test_bindings_gap_probe.py`` 的 ``_rule_i_from_moc3``（从产物字节
    独立复算的参考实现）两路核对。所以非根级的控制网格必须存进
    **父级的归一 (s,t) 空间**（数值 ~[0,1]），官方实样同构：188 个纯嵌套 warp 的静止
    矩形 85.11% 完全落在 [0,1]、0.00% 以 0 为中心。

    根级例外，而且结构上单独一条分支：根 warp 以 0 为中心、单位就是模型像素
    （官方那唯一一个根 warp x∈[−0.8795, 0.8795]；实测「不挂变形器」与「一级恒等
    warp」的渲染逐字节相同 ``e035d547d377…``），所以 ``S_root`` 必须是恒等。
    父级是 rotation 的 warp 也是恒等：rotation 不改变子级的坐标口径，控制网格照旧
    按模型单位写（2026-11-10 官方 Core 实测，静止帧与「无变形器」逐字节相同）。
    写出层只对**父级非空**的分支调用本函数，根级的字节因此不可能被它改动 ——
    这条由黄金夹具 ``tests/unit/fixtures/moc3_root_level_flat_warps_golden.b64``
    （sha256 ``66ab863352dba657295fa45db39684070061ce1d0b0143f2be0f9c10eca5e8c8``、
    10880 字节，用例
    ``tests/unit/test_moc3_deformers.py::test_root_level_warp_bytes_are_unchanged_by_the_space_map``）
    从产物侧钉住。

    递归式（``reference_rect`` 用各级**自身**的静止矩形，坐标系跟着 ``S_parent`` 走）::

        S_root(v)  = v
        S_child(v) = pixels_per_unit × to_grid_st(S_parent(v), rect_parent_written)

    其中 ``rect_parent_written`` 是父级**写出去**那张静止网格的矩形：根级就是它的
    模型像素矩形，非根级是它自己在那一级空间里的矩形。因为每一级映射都是轴对齐
    单调线性，``_require_axis_lattice`` 的前提逐级保持。

    挂在第 D 级下的网格顶点写 ``to_grid_st(v, reference_rect(D))``（顶点仍按模型像素
    给出）：线性归一对 ``S_parent`` 是**自抵消**的 —— 把点和矩形同时映到父级空间再归一，
    与直接按静止矩形归一得到同一个 (s, t)，实测写出的 (s,t) 与上面的规则 I 一致
    （``tests/unit/test_moc3_deformers.py::test_nested_lattice_follows_the_parent_rect_not_its_own_size``）。
    """
    warps = {d.deformer_id: d for d in spec.deformers
             if isinstance(d, WarpDeformerSpec)}
    types = {d.deformer_id: d for d in spec.deformers}
    param_by_id = {p.parameter_id: p for p in spec.parameters}
    ppu = float(spec.pixels_per_unit)
    maps: Dict[str, Callable[[Sequence[float]], tuple]] = {}
    # 每一级「写出去」的静止网格矩形，单位与该级的存储空间一致（像素口径）
    written_rects: Dict[str, tuple] = {}
    building: List[str] = []

    def entry(deformer_id: str) -> tuple:
        if deformer_id in maps:
            return maps[deformer_id], written_rects[deformer_id]
        deformer = types.get(deformer_id)
        if deformer is None:
            raise UnsupportedRig(f"变形器 {deformer_id} 未声明，无法算空间基准")
        parent_id = str(deformer.parent_deformer_id or "")
        if not isinstance(deformer, WarpDeformerSpec):
            # 本函数只为 warp 求空间基准，走到这里只可能是**顺着别人的父链进来的**
            # （见下面递归前的那道预检：那条会点名子级，这条只是兜底）。
            raise UnsupportedRig(
                f"{deformer_id}: 它是某条 warp 的父级而自己是 rotation —— 跨"
                "rotation 的顶点空间基准未实测，拒绝编译而不是猜一个")
        if not parent_id:
            # 根级：恒等，且矩形就是它自己的静止矩形（模型像素）。
            maps[deformer_id] = _identity_space
            written_rects[deformer_id] = reference_rect(deformer, param_by_id)
            return maps[deformer_id], written_rects[deformer_id]
        if parent_id == deformer_id or deformer_id in building:
            raise UnsupportedRig(
                f"{deformer_id}: warp 父链成环（{building + [deformer_id]}），"
                "空间基准无法逐级求出")
        parent = types.get(parent_id)
        if isinstance(parent, RotationDeformerSpec):
            # 官方 Core 实测（2026-11-10，``probe_rot_warp_spaces4.py``）：warp 挂在
            # rotation 之下**照常生效** —— 控制网格按模型单位存（与根级同口径），
            # 成员网格按 (s,t)。此前「内核不应用」的结论是探针口径错误造成的：
            # 当时把已经归一的 (s,t) 当画布像素传进 MeshSpec，编译器二次归一
            # 把网格压成了一个点，两种控制网格自然渲染出同一张图。
            maps[deformer_id] = _identity_space
            written_rects[deformer_id] = reference_rect(deformer, param_by_id)
            return maps[deformer_id], written_rects[deformer_id]
        building.append(deformer_id)
        try:
            if parent is not None and not isinstance(parent, WarpDeformerSpec):
                raise UnsupportedRig(
                    f"{deformer_id}: warp 的父级 {parent_id} 既不是 warp 也不是 "
                    f"rotation，无法确定顶点空间")
            parent_map, parent_written = entry(parent_id)
        finally:
            building.pop()

        own_rect = reference_rect(deformer, param_by_id)

        def to_space(point: Sequence[float], parent_map=parent_map,
                     parent_written=parent_written) -> tuple:
            (s, t), = to_grid_st([parent_map(point)], parent_written)
            return (ppu * s, ppu * t)

        low = to_space((own_rect[0], own_rect[1]))
        high = to_space((own_rect[2], own_rect[3]))
        maps[deformer_id] = to_space
        written_rects[deformer_id] = (min(low[0], high[0]), min(low[1], high[1]),
                                      max(low[0], high[0]), max(low[1], high[1]))
        return maps[deformer_id], written_rects[deformer_id]

    for warp in warps.values():
        entry(warp.deformer_id)
    return maps


def _pivot_to_offset(origin, unit: float, total_angle: float) -> tuple:
    """把「想绕的枢轴」换算成内核要的平移量 (I − R)·p（含 ÷ppu）。"""
    theta = math.radians(float(total_angle))
    cos, sin = math.cos(theta), math.sin(theta)
    px, py = float(origin[0]) * unit, float(origin[1]) * unit
    return (px - (px * cos - py * sin), py - (px * sin + py * cos))


def _pivot_to_parent_warp_offset(origin_st, rect, total_angle: float) -> tuple:
    """rotation 位于非均匀父 warp 内时的 origin 平移量。

    ``origin_st`` 是相对父 warp 静止矩形的归一坐标。旧实现直接把它当作
    模型像素代入 ``(I − R)``，只在父矩形宽高相等时成立。肩臂矩形通常是
    窄而高的，肘部因此绕错点并与上臂分离。先还原成相对矩形 min 的像素
    向量，再把结果分别除以宽高写回 ``(s,t)``。官方 Core 已在 400×800
    父网格的 -30/0/30 与预旋几何逐像素核对。
    """
    x0, y0, x1, y1 = (float(value) for value in rect)
    width = x1 - x0
    height = y1 - y0
    if width <= 0 or height <= 0:
        raise UnsupportedRig("父 warp 静止矩形宽高必须为正，无法换算 rotation 枢轴")
    px = float(origin_st[0]) * width
    py = float(origin_st[1]) * height
    theta = math.radians(float(total_angle))
    cos, sin = math.cos(theta), math.sin(theta)
    dx = px - (px * cos - py * sin)
    dy = py - (px * sin + py * cos)
    return dx / width, dy / height


def _write_deformers(doc: Moc3Container, spec: RigSpec,
                     warps: List[WarpDeformerSpec],
                     rotations: List[RotationDeformerSpec],
                     band_of_group: Dict[tuple, int],
                     warp_keyform_begin: List[int],
                     warp_keyform_pos_begin: List[int],
                     warp_keyform_opacities: List[float],
                     param_by_id: Optional[Dict[str, ParameterSpec]] = None) -> None:
    """写公共 deformer 表 + warp / rotation 两张子表（官方 Haru 实测的引用关系）。

    types: 0 = warp，1 = rotation；`specific_indices` 是**各自类型内**的稠密下标
    （官方 Haru 97 个变形器：warp 的 specific 是 0..65，rotation 的是 0..30）。
    子表按类型分别成数组，所以必须只列本类型的条目。
    """
    deformers = list(spec.deformers)
    if not deformers:
        return
    n = len(deformers)
    ids = [d.deformer_id for d in deformers]
    first_part = spec.meshes[0].effective_part_id if spec.meshes else ""
    types = {d.deformer_id: d for d in deformers}
    warp_slot = {d.deformer_id: i for i, d in enumerate(warps)}
    rotation_slot = {d.deformer_id: i for i, d in enumerate(rotations)}
    doc.set("deformer.ids", ids)
    doc.set("deformer.keyform_binding_band_indices", [
        band_of_group[_deformer_group(d)] if d.is_keyformed else 0
        for d in deformers
    ])
    doc.set("deformer.visibles", [1] * n)
    doc.set("deformer.enables", [1] * n)
    doc.set("deformer.parent_part_indices", [
        _index_of(spec, d.parent_part_id or first_part) for d in deformers])
    doc.set("deformer.parent_deformer_indices", [
        ids.index(d.parent_deformer_id) if d.parent_deformer_id else -1
        for d in deformers
    ])
    doc.set("deformer.types", [d.deformer_type for d in deformers])
    doc.set("deformer.specific_indices", [
        warp_slot[d.deformer_id] if d.deformer_type == 0
        else rotation_slot[d.deformer_id] for d in deformers])

    if warps:
        doc.set("warp_deformer.keyform_binding_band_indices",
                [band_of_group[_deformer_group(d)] if d.is_keyformed else 0
                 for d in warps])
        doc.set("warp_deformer.keyform_begin_indices", warp_keyform_begin)
        doc.set("warp_deformer.keyform_counts", [len(d.grids) for d in warps])
        doc.set("warp_deformer.vertex_counts", [d.vertex_count for d in warps])
        doc.set("warp_deformer.rows", [d.rows for d in warps])
        doc.set("warp_deformer.cols", [d.cols for d in warps])
        doc.set("warp_deformer_keyform.opacities", warp_keyform_opacities)
        doc.set("warp_deformer_keyform.keyform_position_begin_indices",
                warp_keyform_pos_begin)

    if rotations:
        unit = 1.0 / spec.pixels_per_unit
        begin = 0
        begins: List[int] = []
        angles: List[float] = []
        origin_xs: List[float] = []
        origin_ys: List[float] = []
        scales: List[float] = []
        reflect_xs: List[int] = []
        reflect_ys: List[int] = []
        opacities: List[float] = []
        for deformer in rotations:
            begins.append(begin)
            parent = types.get(str(deformer.parent_deformer_id or ""))
            for keyform in deformer.keyforms:
                angles.append(float(keyform.angle))
                # 实测（tools/probe_rotation_offset.py）内核做的是
                #   p' = R(总角度)·p + origin
                # —— 这个字段是**平移量**，不是枢轴（0°/30°/60°/−45° 四个角度、
                # 八个候选里只有「按原样平移」逐像素命中）。所以要绕模型空间的
                # 枢轴 p，必须写 (I − R)·p。
                # 早前在 60° 上「写 R(−A)·p 恰好命中」是巧合：
                # I − R(A) = R(−A) 只在 cos A = 1/2 时成立 —— 这同时解释了
                # 30°/120° 为何全部不命中。
                total_angle = float(deformer.base_angle) + float(keyform.angle)
                if isinstance(parent, WarpDeformerSpec):
                    # 父级是 warp：origin 的口径换成**父 warp 的归一 (s,t)**（无量纲，
                    # 不再除 ppu）。旋转必须在父矩形的各向异性尺度还原后的像素空间
                    # 计算，再分别归一到 s/t；直接对 (s,t) 做等距旋转只适用于正方形
                    # 父矩形。网格顶点仍是模型单位，只有 origin 走 (s,t)。
                    rect = reference_rect(parent, param_by_id or {})
                    (sx, sy), = to_grid_st([keyform.origin], rect)
                    offset = _pivot_to_parent_warp_offset(
                        (sx, sy), rect, total_angle)
                else:
                    offset = _pivot_to_offset(keyform.origin, unit, total_angle)
                origin_xs.append(offset[0])
                origin_ys.append(offset[1])
                scales.append(float(keyform.scale))
                reflect_xs.append(int(keyform.reflect_x))
                reflect_ys.append(int(keyform.reflect_y))
                opacities.append(float(keyform.opacity))
            begin += len(deformer.keyforms)
        doc.set("rotation_deformer.keyform_binding_band_indices",
                [band_of_group[_deformer_group(d)] if d.is_keyformed else 0
                 for d in rotations])
        doc.set("rotation_deformer.keyform_begin_indices", begins)
        doc.set("rotation_deformer.keyform_counts",
                [len(d.keyforms) for d in rotations])
        doc.set("rotation_deformer.base_angles",
                [float(d.base_angle) for d in rotations])
        doc.set("rotation_deformer_keyform.angles", angles)
        doc.set("rotation_deformer_keyform.origin_xs", origin_xs)
        doc.set("rotation_deformer_keyform.origin_ys", origin_ys)
        doc.set("rotation_deformer_keyform.scales", scales)
        doc.set("rotation_deformer_keyform.reflect_xs", reflect_xs)
        doc.set("rotation_deformer_keyform.reflect_ys", reflect_ys)
        doc.set("rotation_deformer_keyform.opacities", opacities)

    # V3_03 起的 additional 段：每个变形器一个 quad-transform 标志，0 = 网格形变。
    # 空段的官方加载结果不稳定，导出前由 lint 强制拒绝。
    doc.set("additional.quad_transforms", [0] * n)


def _index_of(spec: RigSpec, part_id: str) -> int:
    parts = [m.effective_part_id for m in spec.meshes]
    return parts.index(part_id) if part_id in parts else 0


def _group_of(mesh: MeshSpec) -> tuple:
    return _mesh_axes(mesh)


def _set_counts(doc: Moc3Container, count: int, params: List[ParameterSpec],
                uv: List[float], indices: List[int], positions: List[float],
                total_keyforms: int, bindings: List[tuple],
                bands: List[tuple],
                n_deformers: int = 0,
                total_warp_keyforms: int = 0,
                n_rotations: int = 0,
                total_rotation_keyforms: int = 0) -> None:
    c = doc.counts
    c[ms.CountIdx.PARTS] = count
    c[ms.CountIdx.ART_MESHES] = count
    c[ms.CountIdx.PART_KEYFORMS] = count
    c[ms.CountIdx.ART_MESH_KEYFORMS] = total_keyforms
    c[ms.CountIdx.DEFORMERS] = n_deformers
    c[ms.CountIdx.WARP_DEFORMERS] = n_deformers - n_rotations
    c[ms.CountIdx.ROTATION_DEFORMERS] = n_rotations
    c[ms.CountIdx.WARP_DEFORMER_KEYFORMS] = total_warp_keyforms
    c[ms.CountIdx.ROTATION_DEFORMER_KEYFORMS] = total_rotation_keyforms
    c[ms.CountIdx.KEYFORM_POSITIONS] = len(positions)
    c[ms.CountIdx.UVS] = len(uv)
    c[ms.CountIdx.POSITION_INDICES] = len(indices)
    c[ms.CountIdx.PARAMETERS] = len(params)
    # band 0 是空带；此后每个 band 一个带（可引用多个 binding = 多参数带）
    c[ms.CountIdx.KEYFORM_BINDING_BANDS] = 1 + len(bands)
    c[ms.CountIdx.KEYFORM_BINDING_INDICES] = sum(len(b) for b in bands)
    c[ms.CountIdx.KEYFORM_BINDINGS] = len(bindings)
    c[ms.CountIdx.KEYS] = sum(len(values) for _, values in bindings)
    c[ms.CountIdx.DRAW_ORDER_GROUPS] = 1
    c[ms.CountIdx.DRAW_ORDER_GROUP_OBJECTS] = count


def _write_parts(doc: Moc3Container, meshes: List[MeshSpec]) -> None:
    count = len(meshes)
    doc.set("part.ids", [m.effective_part_id for m in meshes])
    doc.set("part.keyform_binding_band_indices", [0] * count)
    doc.set("part.keyform_begin_indices", list(range(count)))
    doc.set("part.keyform_counts", [1] * count)
    doc.set("part.visibles", [1] * count)
    doc.set("part.enables", [1] * count)
    doc.set("part.parent_part_indices", [-1] * count)
    doc.set("part_keyform.draw_orders", [float(m.draw_order) for m in meshes])


def _write_meshes(doc: Moc3Container, meshes: List[MeshSpec],
                  unique_vertex_counts: List[int],
                  index_entry_counts: List[int],
                  uv_begin: List[int], index_begin: List[int],
                  mesh_keyform_counts: List[int],
                  mesh_keyform_begin: List[int],
                  band_of_group: Dict[tuple, int],
                  spec: Optional[RigSpec] = None) -> None:
    count = len(meshes)
    deformer_ids = [d.deformer_id for d in (spec.deformers if spec else ())]
    doc.set("art_mesh.ids", [m.mesh_id for m in meshes])
    doc.set("art_mesh.keyform_binding_band_indices", [
        band_of_group[_group_of(m)] if m.keyform_shapes else 0 for m in meshes
    ])
    doc.set("art_mesh.keyform_begin_indices", mesh_keyform_begin)
    doc.set("art_mesh.keyform_counts", mesh_keyform_counts)
    doc.set("art_mesh.visibles", [1] * count)
    doc.set("art_mesh.enables", [1] * count)
    doc.set("art_mesh.parent_part_indices", list(range(count)))
    doc.set("art_mesh.parent_deformer_indices", [
        deformer_ids.index(m.deformer_id) if m.deformer_id in deformer_ids else -1
        for m in meshes
    ])
    doc.set("art_mesh.texture_indices", [m.texture_index for m in meshes])
    doc.set("art_mesh.drawable_flags", [0] * count)
    doc.set("art_mesh.position_index_counts", unique_vertex_counts)
    doc.set("art_mesh.vertex_counts", index_entry_counts)
    doc.set("art_mesh.uv_begin_indices", uv_begin)
    doc.set("art_mesh.position_index_begin_indices", index_begin)
    mesh_slots = {mesh.mesh_id: index for index, mesh in enumerate(meshes)}
    mask_indices, mask_begins = [], []
    for mesh in meshes:
        mask_begins.append(len(mask_indices))
        mask_indices.extend(mesh_slots[name] for name in mesh.masks)
    doc.counts[ms.CountIdx.DRAWABLE_MASKS] = len(mask_indices)
    doc.set("art_mesh.mask_begin_indices", mask_begins)
    doc.set("art_mesh.mask_counts", [len(mesh.masks) for mesh in meshes])
    doc.set("drawable_mask.art_mesh_indices", mask_indices)


def _write_geometry(doc: Moc3Container, uv: List[float], indices: List[int],
                    positions: List[float], keyform_pos_begin: List[int],
                    keyform_opacities: List[float],
                    keyform_draw_orders: List[float]) -> None:
    doc.set("uv.xys", uv)
    doc.set("position_index.indices", indices)
    doc.set("keyform_position.xys", positions)
    doc.set("art_mesh_keyform.opacities", keyform_opacities)
    doc.set("art_mesh_keyform.draw_orders", keyform_draw_orders)
    doc.set("art_mesh_keyform.keyform_position_begin_indices",
            keyform_pos_begin)


def _write_bands(doc: Moc3Container, bindings: List[tuple],
                 bands: List[tuple]) -> None:
    """band 0 为空带；此后每个 band 一个带，**可引用多个 binding**（多参数带）。

    binding 编号 == ``bindings`` 的下标；带内引用顺序
    （``keyform_binding_index.indices``）就是 keyform 的展平轴序。
    """
    index_of = {binding: j for j, binding in enumerate(bindings)}
    begins: List[int] = [0]
    counts: List[int] = [0]
    indices: List[int] = []
    for band in bands:
        begins.append(len(indices))
        counts.append(len(band))
        indices.extend(index_of[b] for b in band)
    doc.set("keyform_binding_band.begin_indices", begins)
    doc.set("keyform_binding_band.counts", counts)
    doc.set("keyform_binding_index.indices", indices)

    keys_begin: List[int] = []
    keys_counts: List[int] = []
    keys_values: List[float] = []
    for _, values in bindings:
        keys_begin.append(len(keys_values))
        keys_counts.append(len(values))
        keys_values.extend(values)
    doc.set("keyform_binding.keys_begin_indices", keys_begin)
    doc.set("keyform_binding.keys_counts", keys_counts)
    doc.set("keys.values", keys_values)


def _write_parameters(doc: Moc3Container, params: List[ParameterSpec],
                      bindings: List[tuple]) -> None:
    if not params:
        return
    count = len(params)
    begins: Dict[str, int] = {}
    counts: Dict[str, int] = {}
    for j, (pid, _) in enumerate(bindings):
        begins.setdefault(pid, j)
        counts[pid] = counts.get(pid, 0) + 1
    doc.set("parameter.ids", [p.parameter_id for p in params])
    doc.set("parameter.min_values", [float(p.minimum) for p in params])
    doc.set("parameter.max_values", [float(p.maximum) for p in params])
    doc.set("parameter.default_values", [float(p.default) for p in params])
    doc.set("parameter.repeats", [0] * count)
    doc.set("parameter.decimal_places", [int(p.decimal_places) for p in params])
    doc.set("parameter.keyform_binding_begin_indices", [
        begins.get(p.parameter_id, 0) for p in params
    ])
    doc.set("parameter.keyform_binding_counts", [
        counts.get(p.parameter_id, 0) for p in params
    ])


def _write_draw_order(doc: Moc3Container, count: int,
                      draw_orders: Optional[List[float]] = None) -> None:
    """写出绘制顺序组。

    **两个区间字段的语义与名字相反**（对 Cubism Core 5.0.0 实测，2026-10）：

    ``csmiCalculateRenderOrder`` 里维护一张「绘制序桶」表，
    ``桶下标 = 对象绘制序 - <max_draw_orders 槽位的值>``，
    ``桶数量 = <min_draw_orders 槽位的值> - <max_draw_orders 槽位的值> + 1``
    （gdb 直接读内核结构体确认：g+0x18 装 min 段、g+0x1C 装 max 段，
    两者相减后就是桶数）。

    也就是说：**``min_draw_orders`` 要写实际最大绘制序，``max_draw_orders`` 要写实际
    最小绘制序**。写反（按字面写 min/max）时桶下标全是负数 —— 越界写到相邻堆内存：
    1-2 个网格时靠运气看不出问题，多网格时表现为「只有首尾两个网格画得出来」，
    网格再多就直接段错误。这正是长期存在的「多网格模型渲染残缺」的根因。

    实测对照（3 网格测试床）：按字面写 min=0/max=2 → 只有首尾；写 min=2/max=0 →
    三个都画出来；14 网格真实产物写 min=13/max=0 → 14 个网格全部出像素。
    """
    orders = [int(round(float(o))) for o in (draw_orders or [0])] or [0]
    low, high = min(orders), max(orders)
    doc.set("draw_order_group.object_begin_indices", [0])
    doc.set("draw_order_group.object_counts", [count])
    doc.set("draw_order_group.object_total_counts", [count])
    doc.set("draw_order_group.min_draw_orders", [high])
    doc.set("draw_order_group.max_draw_orders", [low])
    doc.set("draw_order_group_object.types", [0] * count)
    doc.set("draw_order_group_object.indices", list(range(count)))
    doc.set("draw_order_group_object.group_indices", [-1] * count)
