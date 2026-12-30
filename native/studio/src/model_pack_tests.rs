use super::*;
use image::{Rgba, RgbaImage};
use serde_json::{Value, json};

fn motion() -> Value {
    json!({"Version":3,"Meta":{"Duration":0.3,"Fps":10},"Curves":[
        {"Target":"Parameter","Id":"ParamBodyAngleZ","Segments":[0,0,0,0.1,15,0,0.3,-15]},
        {"Target":"Parameter","Id":"ParamMoveX","Segments":[0,-0.1,0,0.3,0.1]}
    ]})
}

fn fixture(root: &Path) -> Segmentation {
    let mut image = RgbaImage::new(40, 60);
    for y in 16..52 {
        for x in 10..30 {
            image.put_pixel(x, y, Rgba([90, 140, 190, 255]));
        }
    }
    image.save(root.join("clothes_top.png")).unwrap();
    for y in 4..19 {
        for x in 9..31 {
            image.put_pixel(x, y, Rgba([170, 80, 210, 255]));
        }
    }
    image.save(root.join("hair_front.png")).unwrap();
    Segmentation::import_png_folder(root).unwrap()
}

#[test]
fn package_reopens_without_source_and_retains_mesh_motion_and_pixels() {
    let input = tempfile::tempdir().unwrap();
    let output = tempfile::tempdir().unwrap();
    let mut layers = fixture(input.path());
    layers.layers[0].opacity = 198;
    layers.layers[0].groups = crate::inference::LayerGroup::from_path("Body/Clothes");
    let mut preview = LivePreview::default();
    preview.load_segmentation_headless(&layers);
    let mut native = preview.native_mesh_document();
    for mesh in native["meshes"].as_array_mut().unwrap() {
        let base = mesh["vertices"].as_array().unwrap().clone();
        let shifted = |dx: f64| {
            Value::Array(
                base.iter()
                    .enumerate()
                    .map(|(i, v)| {
                        if i % 2 == 0 {
                            json!(v.as_f64().unwrap() + dx)
                        } else {
                            v.clone()
                        }
                    })
                    .collect(),
            )
        };
        mesh["keyforms"] = json!({"axes":[["ParamMoveX",[-0.1,0.1]]],
            "vertices":[shifted(-1.0),shifted(1.0)],"opacities":[1,1]});
    }
    let settings = project::Settings {
        native_mesh_document: Some(native.clone()),
        motion_document: Some(motion()),
        motion_playhead: 0.1,
        ..Default::default()
    };
    let original: Vec<_> = (0..layers.layers.len())
        .map(|i| layers.layer_image(i))
        .collect();
    let ids: Vec<_> = layers.layers.iter().map(|l| l.id.clone()).collect();
    let package = export(output.path(), None, Arc::new(layers), settings).unwrap();
    input.close().unwrap();
    let manifest = package.join("native_model.json");
    let path = resolve_project(&manifest).unwrap();
    let restored = project::open(&path).unwrap();
    assert!(path.starts_with(package.canonicalize().unwrap()));
    assert!(restored.source.is_none());
    assert_eq!(restored.settings.motion_document, Some(motion()));
    assert_eq!(restored.settings.motion_playhead, 0.1);
    let layers = restored.layers.unwrap();
    assert_eq!(
        layers
            .layers
            .iter()
            .map(|l| l.id.clone())
            .collect::<Vec<_>>(),
        ids
    );
    assert_eq!(layers.layers[0].opacity, 198);
    assert_eq!(layers.layers[0].group_path(), "Body/Clothes");
    for (i, rgba) in original.iter().enumerate() {
        assert_eq!(&layers.layer_image(i), rgba);
    }
    let stored: Value =
        serde_json::from_slice(&fs::read(package.join("native_mesh.json")).unwrap()).unwrap();
    LivePreview::validate_native_document(&stored).unwrap();
    assert_eq!(stored["meshes"].as_array().unwrap().len(), 2);
    assert!(stored["meshes"][0]["keyforms"]["axes"].is_array());
    let delivery: Value = serde_json::from_slice(&fs::read(&manifest).unwrap()).unwrap();
    assert_eq!(delivery["official_cubism_runtime_ready"], false);
    let out = output.path().join("frames");
    let report = crate::performance_export::export_project(&manifest, &out).unwrap();
    let report: Value = serde_json::from_slice(&fs::read(report).unwrap()).unwrap();
    assert_eq!(report["frame_count"], 3);
    assert_eq!(report["changed_frame_transitions"], 2);
    assert_eq!(report["total_inverted_triangles"], 0);
    assert_eq!(report["frames_touching_edge"], 0);
    // Keep the pose and camera identical while disabling only keyforms.
    // The packaged keyforms must change real textured pixels.
    let mut control: Value = serde_json::from_slice(&fs::read(&path).unwrap()).unwrap();
    for mesh in control["settings"]["native_mesh_document"]["meshes"]
        .as_array_mut()
        .unwrap()
    {
        mesh["keyforms"] = Value::Null;
    }
    let control_path = path.parent().unwrap().join("without-keyforms.json");
    fs::write(&control_path, control.to_string()).unwrap();
    let control_out = output.path().join("control");
    let control_report =
        crate::performance_export::export_project(&control_path, &control_out).unwrap();
    let control_report: Value = serde_json::from_slice(&fs::read(control_report).unwrap()).unwrap();
    assert_eq!(report["output_canvas"], control_report["output_canvas"]);
    assert_eq!(
        report["viewport_normalized"],
        control_report["viewport_normalized"]
    );
    for (frame, control) in report["frames"]
        .as_array()
        .unwrap()
        .iter()
        .zip(control_report["frames"].as_array().unwrap())
    {
        assert_eq!(frame["parameters"], control["parameters"]);
        assert_eq!(frame["resolved"], control["resolved"]);
        let rendered = image::open(out.join(frame["file"].as_str().unwrap()))
            .unwrap()
            .into_rgba8();
        let controlled = image::open(control_out.join(control["file"].as_str().unwrap()))
            .unwrap()
            .into_rgba8();
        assert_ne!(rendered, controlled);
    }
    let psd = fs::read_dir(&package)
        .unwrap()
        .map(|e| e.unwrap().path())
        .find(|p| p.extension().is_some_and(|s| s == "psd"))
        .unwrap();
    let psd = Segmentation::import_psd(&psd).unwrap();
    assert_eq!(psd.layers.len(), 2);
    assert_eq!(psd.layers[0].group_path(), "Body/Clothes");
    assert_eq!(psd.layers[0].opacity, 198);
    for (i, rgba) in original.iter().enumerate() {
        assert_eq!(&psd.layer_image(i), rgba);
    }
}

#[test]
fn failed_package_validation_leaves_output_untouched() {
    let input = tempfile::tempdir().unwrap();
    let output = tempfile::tempdir().unwrap();
    fs::write(output.path().join("keep.txt"), b"keep").unwrap();
    let layers = fixture(input.path());
    let settings = project::Settings {
        native_mesh_document: Some(json!({"format":"unrelated","version":7})),
        ..Default::default()
    };
    assert!(export(output.path(), None, Arc::new(layers), settings).is_err());
    assert_eq!(fs::read(output.path().join("keep.txt")).unwrap(), b"keep");
    assert_eq!(fs::read_dir(output.path()).unwrap().count(), 1);
}

#[test]
fn manifest_resolution_validates_package_type_and_relative_project() {
    let root = tempfile::tempdir().unwrap();
    let path = root.path().join("native_model.json");
    for doc in [
        json!({"format":"other","version":1,"project":"project.json"}),
        json!({"format":"pygmalion-native-model","version":2,"project":"project.json"}),
        json!({"format":"pygmalion-native-model","version":1}),
        json!({"format":"pygmalion-native-model","version":1,"project":"missing.json"}),
    ] {
        fs::write(&path, doc.to_string()).unwrap();
        assert!(resolve_project(&path).is_err());
    }
}
