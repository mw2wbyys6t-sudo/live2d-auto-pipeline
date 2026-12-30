use super::*;
use serde_json::json;

fn fixture() -> (tempfile::TempDir,Segmentation,LivePreview) {
    let dir = tempfile::tempdir().unwrap();
    let mut img = RgbaImage::new(40,60);
    for y in 8..52 { for x in 8..32 {
        img.put_pixel(x,y,Rgba([(x*5) as u8,(y*3) as u8,90,255]));
    }}
    img.save(dir.path().join("art.png")).unwrap();
    let seg = Segmentation::import_png_folder(dir.path()).unwrap();
    let mut preview = LivePreview::default();
    preview.load_segmentation_headless(&seg);
    (dir,seg,preview)
}

#[test]
fn explicit_binding_controls_pixels_and_survives_project_reopen() {
    let (dir, seg, mut preview) = fixture();
    let output = tempfile::tempdir().unwrap();
    preview.resolved.arm_r_angle = 25.0;
    preview.resolved.forearm_r_angle = 35.0;
    let fallback = preview.render_software_frame(80,120,[0;4]).0;
    let mut doc = preview.native_mesh_document();
    doc["meshes"][0]["binding"] = json!("ArmLowerR");
    preview.install_native_mesh_document(doc.clone()).unwrap();
    assert_eq!(preview.layers[0].group, PartGroup::ArmLowerR);
    let bound = preview.render_software_frame(80,120,[0;4]).0;
    assert_ne!(fallback, bound);
    assert_eq!(preview.native_mesh_document()["meshes"][0]["binding"], "ArmLowerR");
    let settings = crate::project::Settings { native_mesh_document:Some(doc), ..Default::default() };
    let path = crate::project::save(output.path(),None,Some(Arc::new(seg)),settings).unwrap();
    dir.close().unwrap();
    let opened = crate::project::open(&path).unwrap();
    let mut restored = LivePreview::default();
    restored.load_segmentation_headless(&opened.layers.unwrap());
    opened.settings.apply_preview(&mut restored).unwrap();
    restored.resolved = preview.resolved.clone();
    assert_eq!(restored.layers[0].group,PartGroup::ArmLowerR);
    assert_eq!(bound,restored.render_software_frame(80,120,[0;4]).0);
}

#[test]
fn invalid_bindings_are_atomic_and_missing_binding_restores_automatic_role() {
    let (_dir, _seg, mut preview) = fixture();
    let base = preview.layers[0].group;
    let mut good = preview.native_mesh_document();
    good["meshes"][0]["binding"] = json!("ArmLowerR");
    preview.install_native_mesh_document(good.clone()).unwrap();
    let before = preview.render_software_frame(80,120,[0;4]).0;
    for value in [json!("unsupported"),json!(null),json!(23),json!({"HandR":null})] {
        let mut bad = good.clone();
        bad["meshes"][0]["binding"] = value;
        assert!(preview.install_native_mesh_document(bad).is_err());
        assert_eq!(preview.layers[0].group,PartGroup::ArmLowerR);
        assert_eq!(before,preview.render_software_frame(80,120,[0;4]).0);
    }
    good["meshes"][0].as_object_mut().unwrap().remove("binding");
    preview.install_native_mesh_document(good).unwrap();
    assert_eq!(preview.layers[0].group,base);
}

fn translate(doc:&mut serde_json::Value,amount:f64) {
    for v in doc["meshes"][0]["vertices"].as_array_mut().unwrap().chunks_exact_mut(2) {
        v[0] = json!(v[0].as_f64().unwrap()+amount);
    }
}

#[test]
fn native_vertex_edit_moves_pixels_and_leaves_uv_attached() {
    let (_dir,_seg,mut p) = fixture();
    let before = p.render_software_frame(80,120,[0;4]).0;
    let mut doc = p.native_mesh_document();
    let uvs = doc["meshes"][0]["uvs"].clone();
    translate(&mut doc,4.0);
    p.install_native_mesh_document(doc).unwrap();
    for (a,b) in p.native_mesh_document()["meshes"][0]["uvs"].as_array().unwrap().iter().zip(uvs.as_array().unwrap()) {
        assert!((a.as_f64().unwrap()-b.as_f64().unwrap()).abs()<1e-6);
    }
    let after = p.render_software_frame(80,120,[0;4]).0;
    assert_ne!(before,after);
    // The renderer includes a 4% framing margin, so this is a 7.68-pixel
    // translation. Compare alpha moments rather than rounding it to 8 pixels.
    let centroid = |image:&RgbaImage| {
        let (mut mass,mut sum) = (0.0,0.0);
        for (x,_y,v) in image.enumerate_pixels() { mass += v[3] as f64; sum += x as f64*v[3] as f64; }
        sum/mass
    };
    assert!((centroid(&after)-centroid(&before)-7.68).abs()<0.15);
}

#[test]
fn native_project_reopens_without_original_art_and_retains_render() {
    let (dir,seg,mut p) = fixture();
    let output = tempfile::tempdir().unwrap();
    let mut doc = p.native_mesh_document();
    translate(&mut doc,2.0);
    p.install_native_mesh_document(doc.clone()).unwrap();
    let before = p.render_software_frame(80,120,[0;4]).0;
    let settings = crate::project::Settings { native_mesh_document:Some(doc),..Default::default() };
    let path = crate::project::save(output.path(),None,Some(Arc::new(seg)),settings).unwrap();
    dir.close().unwrap();
    let opened = crate::project::open(&path).unwrap();
    let mut restored = LivePreview::default();
    restored.load_segmentation_headless(&opened.layers.unwrap());
    opened.settings.apply_preview(&mut restored).unwrap();
    assert_eq!(before,restored.render_software_frame(80,120,[0;4]).0);
}

#[test]
fn native_refinement_and_keyforms_are_used_in_render() {
    let (_dir,_seg,mut p) = fixture();
    let mut doc = p.native_mesh_document();
    let count = doc["meshes"][0]["vertices"].as_array().unwrap().len();
    doc["meshes"][0] = crate::rig_tools::refine(&doc["meshes"][0],0).unwrap();
    assert!(doc["meshes"][0]["vertices"].as_array().unwrap().len() > count);
    let base = doc["meshes"][0]["vertices"].clone();
    let mut moved = doc.clone();
    translate(&mut moved,4.0);
    doc["meshes"][0]["keyforms"] = json!({"axes":[["ParamAngleX",[0,30]]],
        "vertices":[base,moved["meshes"][0]["vertices"]],"opacities":[1.0,1.0]});
    p.install_native_mesh_document(doc).unwrap();
    let neutral = p.render_software_frame(80,120,[0;4]).0;
    p.resolved.angle_x = 15.0;
    let points = p.layers[0].positions(&p.resolved);
    let rest = &p.layers[0].vertices_uv;
    let delta = points[0][0]-rest[0][0];
    assert!((delta*(p.layers[0].nx1-p.layers[0].nx0)*40.0-2.0).abs()<0.001);
    assert_ne!(neutral,p.render_software_frame(80,120,[0;4]).0);
}

#[test]
fn malformed_native_mesh_cannot_replace_previous_mesh() {
    let (_dir,_seg,mut p) = fixture();
    let good = p.native_mesh_document();
    p.install_native_mesh_document(good.clone()).unwrap();
    let before = p.render_software_frame(80,120,[0;4]).0;
    for kind in 0..5 {
        let mut bad = good.clone();
        match kind {
            0 => bad["meshes"][0]["indices"][0] = json!(999999),
            1 => bad["meshes"][0]["vertices"][0] = json!("NaN"),
            2 => bad["meshes"][0]["id"] = json!("missing-layer"),
            3 => bad["meshes"][0]["indices"][1] = bad["meshes"][0]["indices"][0].clone(),
            _ => bad["canvas"]["width"] = json!(41),
        };
        assert!(p.install_native_mesh_document(bad).is_err());
        assert_eq!(before,p.render_software_frame(80,120,[0;4]).0);
    }
}

#[test]
fn reloading_texture_with_same_layer_id_keeps_edited_vertices() {
    let (_dir,seg,mut p) = fixture();
    let mut doc = p.native_mesh_document();
    translate(&mut doc,2.0);
    p.install_native_mesh_document(doc.clone()).unwrap();
    p.load_segmentation_headless(&seg);
    let reopened = p.native_mesh_document();
    for (a,b) in doc["meshes"][0]["vertices"].as_array().unwrap().iter()
        .zip(reopened["meshes"][0]["vertices"].as_array().unwrap()) {
        assert!((a.as_f64().unwrap()-b.as_f64().unwrap()).abs()<1e-4);
    }
}
