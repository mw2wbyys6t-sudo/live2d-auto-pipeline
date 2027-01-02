//! Artist edits live in rest coordinates so the same point receives the same
//! full-body displacement on both sides of a seam, regardless of crop size.
use super::*;
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;
#[derive(Default, Clone, Debug, Serialize, Deserialize)]
#[serde(default)]
pub struct Adjustment {
    pub lattice: WarpLattice3x3,
    pub turn: f32,
    pub bend: f32,
    pub pin: f32,
    pub density: Option<MeshDensity>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub binding: Option<String>,
}
#[derive(Default, Clone, Debug, Serialize, Deserialize)]
#[serde(default)]
pub struct Bindings {
    pub body: Adjustment,
    pub parts: BTreeMap<String, Adjustment>,
}
impl Bindings {
    pub(crate) fn save_for(
        &self,
        directory: &std::path::Path,
        seg: &Segmentation,
    ) -> Result<(), String> {
        if !self.valid() {
            return Err("变形数据超出范围，请复位后再试".into());
        }
        let mut saved = self.clone();
        saved
            .parts
            .retain(|name, _| seg.layers.iter().any(|l| l.name == *name));
        let path = directory.join("studio-bindings.json");
        crate::workspace_store::write_json_atomic(&path, &saved)
            .map_err(|e| format!("无法保存手动绑定：{e}"))
    }
    pub(crate) fn load_for(directory: &std::path::Path) -> Result<Self, String> {
        let path = directory.join("studio-bindings.json");
        if !path.try_exists().map_err(|e| e.to_string())? {
            return Ok(Self::default());
        }
        let meta = path.symlink_metadata().map_err(|e| e.to_string())?;
        if !meta.is_file() || meta.len() > 4 * 1024 * 1024 {
            return Err("绑定文件异常或过大".into());
        }
        let binding: Self = crate::workspace_store::read_json(&path)
            .map_err(|e| format!("无法读取手动绑定：{e}"))?;
        if !binding.valid() {
            return Err("手动绑定超出范围".into());
        }
        Ok(binding)
    }

    pub fn valid(&self) -> bool {
        self.parts.len() <= 1024
            && self.parts.values().chain([&self.body]).all(|x| {
                x.turn.abs() <= 90.
                    && x.bend.abs() <= 0.5
                    && (0.0..=1.0).contains(&x.pin)
                    && x.binding
                        .as_deref()
                        .is_none_or(|b| PartGroup::from_binding_name(b).is_some())
                    && x.lattice
                        .keyform_deltas
                        .iter()
                        .flatten()
                        .flatten()
                        .all(|d| d.abs() <= 0.35)
            })
    }
}
pub(super) struct Pose {
    handles: [[f32; 2]; 9],
    sin: f32,
    cos: f32,
    bend: f32,
    pin: f32,
    empty: bool,
}
impl Adjustment {
    pub(super) fn pose(&self, ax: f32, ay: f32) -> Pose {
        let handles = self.lattice.sample_handles(ax, ay);
        let (sin, cos) = self.turn.to_radians().sin_cos();
        Pose {
            sin,
            cos,
            bend: self.bend,
            pin: self.pin,
            empty: self.turn == 0. && self.bend == 0. && handles.iter().all(|p| *p == [0., 0.]),
            handles,
        }
    }
}
impl Pose {
    pub(super) fn offset(&self, u: f32, v: f32, w: f32, h: f32, aspect: f32) -> (f32, f32) {
        if self.empty {
            return (0., 0.);
        }
        let (du, dv) = WarpLattice3x3::eval_warp(&self.handles, u, v);
        let x = (u - 0.5) * w * aspect;
        let y = (v - 0.5 * (1. - self.pin)) * h;
        let weight = 1. - self.pin * (1. - v).powi(3);
        let dx = (x * (self.cos - 1.) - y * self.sin) / aspect + w * (du + self.bend * v * v);
        let dy = x * self.sin + y * (self.cos - 1.) + dv * h;
        (dx * weight, dy * weight)
    }
}
impl LivePreview {
    pub(crate) fn follow_rename(
        &mut self,
        old: &[crate::inference::Layer],
        new: &[crate::inference::Layer],
    ) {
        if old.len() != new.len() {
            return;
        }
        let mut changed = old.iter().zip(new).filter(|(a, b)| a.name != b.name);
        let Some((before, after)) = changed.next() else {
            return;
        };
        if changed.next().is_some() {
            return;
        }
        for b in self.undo_bindings.iter_mut().chain(self.redo_bindings.iter_mut()){
            if let Some(value)=b.parts.remove(&before.name){b.parts.insert(after.name.clone(),value);}
        }
        if let Some(setting) = self.bindings.parts.remove(&before.name) {
            self.bindings.parts.insert(after.name.clone(), setting);
        }
        if self.scope.as_ref() == Some(&before.name) {
            self.select_scope(Some(after.name.clone()));
        }
    }

    pub fn select_scope(&mut self, name: Option<String>) {
        self.dragging_handle = None;self.vertex_drag=None;
        self.scope = name;
    }
    pub fn active_binding(&self) -> &Adjustment {
        self.scope
            .as_ref()
            .and_then(|n| self.bindings.parts.get(n))
            .unwrap_or_else(|| {
                if self.scope.is_some() {
                    &self.neutral_binding
                } else {
                    &self.bindings.body
                }
            })
    }
    // Minimum-norm control movement subject to the requested displacement
    // at (u,v). Reuses the exact Bernstein basis sampled in native and export.
    pub(super) fn shift_vertex(handles:&mut [[f32;2];9],[u,v]:[f32;2],delta:[f32;2]){
        let basis=|x:f32|[(1.-x).powi(2),2.*x*(1.-x),x*x];
        let (x,y)=(basis(u),basis(v));
        let norm=x.iter().map(|n|n*n).sum::<f32>()*y.iter().map(|n|n*n).sum::<f32>();
        for (i,h) in handles.iter_mut().enumerate(){
            let w=x[i%3]*y[i/3]/norm.max(0.001);
            for k in 0..2{h[k]=(h[k]+delta[k]*w).clamp(-0.35,0.35);}
        }
    }
    pub fn restore_binding_step(&mut self,undo:bool){
        let (src,dst)=if undo{(&mut self.undo_bindings,&mut self.redo_bindings)}else{(&mut self.redo_bindings,&mut self.undo_bindings)};
        if let Some(prev)=src.pop(){
            dst.push(std::mem::replace(&mut self.bindings,prev));
            self.mesh_density=self.bindings.body.density.unwrap_or_default();
            self.binding_changed=true;self.binding_dirty=true;self.binding_drag=false;self.invalidate();
        }
    }
    pub fn edit_binding(&mut self) -> &mut Adjustment {
        if !self.binding_drag{
            if self.undo_bindings.len()>=40{self.undo_bindings.remove(0);}
            self.undo_bindings.push(self.bindings.clone());self.redo_bindings.clear();
            self.binding_drag=true;
        }
        self.binding_dirty = true;
        self.binding_changed = true;
        match &self.scope {
            None => &mut self.bindings.body,
            Some(name) => self.bindings.parts.entry(name.clone()).or_default(),
        }
    }
    pub fn scope_density(&self) -> MeshDensity {
        self.active_binding()
            .density
            .or(self.bindings.body.density)
            .unwrap_or_default()
    }
    pub fn restore_bindings(&mut self, b: Bindings) {
        self.scope = None;
        self.bindings = b;self.undo_bindings.clear();self.redo_bindings.clear();self.binding_drag=false;
        self.binding_dirty = false;
        self.binding_changed = false;
        self.mesh_density = self.scope_density();
        self.invalidate();
    }
    fn body_bounds(&self) -> [f32; 4] {
        if self.layers.is_empty() {
            return [0., 0., 1., 1.];
        }
        self.layers
            .iter()
            .fold([1., 1., 0., 0.], |[l, t, r, b], p| {
                [l.min(p.nx0), t.min(p.ny0), r.max(p.nx1), b.max(p.ny1)]
            })
    }
    pub(super) fn edits(&self, ax: f32, ay: f32) -> Edits {
        Edits {
            bounds: self.body_bounds(),
            aspect: self.canvas_w / self.canvas_h.max(1.),
            body: self.bindings.body.pose(ax, ay),
        }
    }
}
pub(super) struct Edits {
    pub(super) bounds: [f32; 4],
    aspect: f32,
    body: Pose,
}
impl Edits {
    pub(super) fn apply(
        &self,
        layer: &CachedLayer,
        local: Option<&Pose>,
        pos: (f32, f32),
        uv: [f32; 2],
    ) -> (f32, f32) {
        let [u, v] = uv;
        let w = layer.nx1 - layer.nx0;
        let h = layer.ny1 - layer.ny0;
        let [l, t, r, b] = self.bounds;
        let (x, y) = self.body.offset(
            (layer.nx0 + u * w - l) / (r - l).max(0.00001),
            (layer.ny0 + v * h - t) / (b - t).max(0.00001),
            r - l,
            b - t,
            self.aspect,
        );
        let (px, py) = local.map_or((0., 0.), |p| p.offset(u, v, w, h, self.aspect));
        // The compiled rigid body turn is a parent of the articulated pose.
        // Rotate the motion delta too, leaving authored screen-space offsets intact.
        let (dx, dy) = if self.body.pin == 0. && self.body.sin != 0. {
            let dx = (pos.0 - (layer.nx0 + u * w)) * self.aspect;
            let dy = pos.1 - (layer.ny0 + v * h);
            (((self.body.cos - 1.) * dx - self.body.sin * dy) / self.aspect,
             self.body.sin * dx + (self.body.cos - 1.) * dy)
        } else {
            (0., 0.)
        };
        (pos.0 + x + px + dx, pos.1 + y + py + dy)
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn whole_and_part_warps_are_independent_and_persist() {
        let mut view = LivePreview::default();
        view.edit_binding().turn = 14.;
        view.select_scope(Some("boot_L".into()));
        assert_eq!(view.active_binding().turn, 0.);
        view.edit_binding().pin = 1.;
        view.edit_binding().bend = 0.2;
        view.set_mesh_density(MeshDensity::High);
        let pose = view.active_binding().pose(0., 0.);
        assert_eq!(pose.offset(0.5, 0., 0.2, 0.5, 1.), (0., 0.));
        assert!(pose.offset(0.5, 1., 0.2, 0.5, 1.).0 > 0.03);
        let saved = serde_json::to_vec(&view.bindings).unwrap();
        let mut v = LivePreview::default();
        v.restore_bindings(serde_json::from_slice(&saved).unwrap());
        assert_eq!(v.active_binding().turn, 14.);
        assert_eq!(v.scope_density(), MeshDensity::Standard);
        v.select_scope(Some("boot_L".into()));
        assert_eq!(v.scope_density(), MeshDensity::High);
        assert!(v.bindings.valid());
        v.edit_binding().bend = 5.;
        assert!(!v.bindings.valid());
    }
}

#[cfg(test)]
mod delivery_tests {
    use super::*;
    #[test]
    fn layer_bundle_transfers_edits_and_excludes_deleted_layers() {
        let root = tempfile::tempdir().unwrap();
        let mut view = LivePreview::default();
        view.edit_binding().turn = 12.;
        view.select_scope(Some("sleeve".into()));
        view.edit_binding().pin = 0.85;
        view.select_scope(Some("deleted".into()));
        view.edit_binding().turn = 1.;
        let rgba = RgbaImage::from_pixel(12, 20, Rgba([200, 130, 100, 255]));
        rgba.save(root.path().join("sleeve.png")).unwrap();
        let seg = Segmentation::import_png_folder(root.path()).unwrap();
        let dir = seg.export(root.path()).unwrap();
        assert!(view.binding_changed);
        view.bindings.save_for(&dir, &seg).unwrap();
        let data = Bindings::load_for(&dir).unwrap();
        assert_eq!(data.parts.len(), 1);
        assert_eq!(data.parts["sleeve"].pin, 0.85);
        assert_eq!(data.body.turn, 12.);
        view.restore_bindings(data);
        assert!(!view.binding_changed);
        std::fs::write(
            dir.join("studio-bindings.json"),
            r#"{"body":{"turn":120.0}}"#,
        )
        .unwrap();
        assert!(Bindings::load_for(&dir).is_err());
    }
}

#[cfg(test)]
#[test]
fn point_drag_uses_saved_lattice_and_undo_groups_one_gesture(){
    let mut p=LivePreview::default();p.select_scope(Some("eye".into()));
    let (u,v)=(0.71,0.23);
    for _ in 0..2{
        LivePreview::shift_vertex(&mut p.edit_binding().lattice.keyform_deltas[4],[u,v],[0.01,-0.02]);
    }
    let displacement=||[0.02_f32,-0.04_f32];
    let read=|p:&LivePreview|WarpLattice3x3::eval_warp(&p.active_binding().lattice.sample_handles(0.,0.),u,v);
    let (x,y)=read(&p);
    assert!((x-displacement()[0]).abs()<0.00001&&(y-displacement()[1]).abs()<0.00001);
    assert_eq!(p.undo_bindings.len(),1);
    p.restore_binding_step(true);assert_eq!(read(&p),(0.,0.));
    p.restore_binding_step(false);assert_eq!(read(&p),(x,y));assert!(p.bindings.valid());
}

#[cfg(test)]
#[test]
fn explicit_material_binding_persists_across_reopen_and_rejects_unknown() {
    let root = tempfile::tempdir().unwrap();
    let rgba = RgbaImage::from_pixel(32, 64, Rgba([210, 170, 140, 255]));
    rgba.save(root.path().join("arm_upper_R.png")).unwrap();
    let seg = Segmentation::import_png_folder(root.path()).unwrap();
    let dir = seg.export(root.path()).unwrap();

    // Explicit ArmLowerR override on a layer whose name would otherwise classify as ArmUpperR
    let mut view = LivePreview::default();
    view.select_scope(Some("arm_upper_R".into()));
    view.edit_binding().binding = Some("ArmLowerR".into());
    assert!(view.bindings.valid());
    view.bindings.save_for(&dir, &seg).unwrap();

    let reloaded = Bindings::load_for(&dir).unwrap();
    assert_eq!(
        reloaded.parts["arm_upper_R"].binding.as_deref(),
        Some("ArmLowerR")
    );
    assert_eq!(
        PartGroup::from_binding_name(reloaded.parts["arm_upper_R"].binding.as_deref().unwrap()),
        Some(PartGroup::ArmLowerR)
    );

    // Unknown binding name must fail validation on reopen
    std::fs::write(
        dir.join("studio-bindings.json"),
        r#"{"parts":{"arm_upper_R":{"binding":"NonExistentBone"}}}"#,
    )
    .unwrap();
    assert!(Bindings::load_for(&dir).is_err());

    // Legacy files without the optional `binding` field continue loading cleanly
    std::fs::write(
        dir.join("studio-bindings.json"),
        r#"{"parts":{"arm_upper_R":{"pin":0.5}}}"#,
    )
    .unwrap();
    let legacy = Bindings::load_for(&dir).unwrap();
    assert_eq!(legacy.parts["arm_upper_R"].binding, None);
}
