use super::*;
use serde_json::{Value, json};

#[test]
fn new_layers_have_no_inherited_ai_success_and_merge_history_stays_bounded() -> Result<()> {
    let input = tempfile::tempdir()?;
    let output = tempfile::tempdir()?;
    let (path, _) = fixture(input.path())?;
    let mut document = Segmentation::reopen(&path)?;
    document.layers[1].groups = document.layers[0].groups.clone();
    document.layers = vec![document.merge_visible_pair(1).unwrap()];
    let first_merged_id = document.layers[0].id.clone();
    assert!(document.insert_layer_image(1, "new".into(), RgbaImage::new(40, 60)));
    assert_eq!(
        document.layers[1].evidence["completion_evidence_status"],
        "added"
    );
    assert_eq!(
        document.layers[1].evidence["completion_evidence_scope"],
        "unassessed_pixels"
    );
    assert!(!document.layers[1].evidence.contains_key("completed"));
    let merged = document.merge_visible_pair(1).unwrap();
    let sources = merged.evidence["completion_source_evidence"]
        .as_array()
        .unwrap();
    assert_eq!(sources.len(), 4);
    assert!(sources.iter().all(|source| {
        source["metadata"]
            .get("completion_source_evidence")
            .is_none()
    }));
    let previous = sources
        .iter()
        .find(|source| source["layer_id"] == first_merged_id)
        .unwrap();
    assert_eq!(
        previous["metadata"]["completion_source_layer_ids"],
        json!(["stable-clothes", "stable-hair"])
    );
    let original = sources
        .iter()
        .find(|source| source["layer_id"] == "stable-clothes")
        .unwrap();
    assert_eq!(original["metadata"]["completion_info"]["seed"], 42);
    document.layers = vec![merged];
    let exported = document.export(output.path())?;
    let reopened = Segmentation::reopen(&exported.join("layers.json"))?;
    assert_eq!(reopened.layers[0].evidence["review_required"], true);
    assert_eq!(
        reopened.layers[0].evidence["completion_source_evidence"],
        document.layers[0].evidence["completion_source_evidence"]
    );
    Ok(())
}

#[test]
fn invalid_or_duplicate_layer_ids_fail_before_export_writes_any_files() -> Result<()> {
    let input = tempfile::tempdir()?;
    let output = tempfile::tempdir()?;
    let (path, _) = fixture(input.path())?;
    for id in ["".to_owned(), "x".repeat(129), "stable-hair".to_owned()] {
        let mut document = Segmentation::reopen(&path)?;
        document.layers[0].id = id;
        assert!(document.export(output.path()).is_err());
        assert_eq!(fs::read_dir(output.path())?.count(), 0);
    }
    Ok(())
}

fn fixture(root: &Path) -> Result<(PathBuf, Vec<RgbaImage>)> {
    let mut images = Vec::new();
    for (name, color, left, top) in [
        ("clothes_top", [60, 110, 190, 255], 10, 20),
        ("hair_front", [170, 80, 210, 220], 8, 4),
    ] {
        let mut image = RgbaImage::new(40, 60);
        for y in top..top + 24 {
            for x in left..left + 18 {
                image.put_pixel(x, y, image::Rgba(color));
            }
        }
        image.save(root.join(format!("{name}.png")))?;
        images.push(image);
    }
    let manifest = json!({
        "model":"evidence fixture", "canvas":[40,60],
        "parsing":{"engine":"fixture-only","learned":true,"quality":{"iou":0.91}},
        "standard_profile":"live2d_52", "completion_strategy_requested":"sd15_materials",
        "completion_method_counts":{"sd15_inpaint":1,"lama_inpaint":1},
        "generated_part_count":1, "review_required":false,
        "unrelated":{"id":"fake","file":"../outside.png"},
        "layers":[
            {"id":"stable-clothes", "name":"clothes_top", "file":"clothes_top.png",
             "group_path":"Body/Clothes", "visible":true,"opacity":237,
             "completion_method":"sd15_inpaint","completed":true,"completed_pixels":19,
             "filled_pixels":19,"filled_count":1,
             "completion_info":{"filled_pixels":19,"is_generative":true,"seed":42},
             "completion_evidence":{"content_score":0.88,"boundary_score":0.94,"semantic_flags":[]},
             "completion_confidence":0.0,"completion_rejected":false,
             "synthesized":false,"status":"completed","provenance":{"source":"fixture"},
             "split_limited":false,"split_warnings":[],"review_required":false},
            {"id":"stable-hair", "name":"hair_front", "file":"hair_front.png",
             "group_path":"Head/Hair",
             "completion_method":"lama_inpaint","completed":true,"completed_pixels":11,
             "completion_info":{"filled_pixels":11},"completion_evidence":{"content_score":0.8},
             "synthesized":false,"split_limited":true,"split_warnings":["long fringe"],
             "review_required":true}
        ]
    });
    let path = root.join("layers.json");
    fs::write(&path, serde_json::to_vec_pretty(&manifest)?)?;
    Ok((path, images))
}

fn read(path: &Path) -> Result<Value> {
    Ok(serde_json::from_reader(fs::File::open(path)?)?)
}

fn assert_evidence(document: &Segmentation) {
    assert_eq!(
        document.evidence["completion_strategy_requested"],
        "sd15_materials"
    );
    assert_eq!(
        document.evidence["completion_method_counts"],
        json!({"sd15_inpaint":1,"lama_inpaint":1})
    );
    assert_eq!(document.evidence["generated_part_count"], 1);
    assert_eq!(document.evidence["parsing"]["engine"], "fixture-only");
    assert_eq!(document.evidence["standard_profile"], "live2d_52");
    assert!(!document.evidence.contains_key("unrelated"));
    let clothes = document
        .layers
        .iter()
        .find(|l| l.id == "stable-clothes")
        .unwrap();
    assert_eq!(clothes.evidence["completion_method"], "sd15_inpaint");
    assert_eq!(clothes.evidence["completion_confidence"], 0.0);
    assert_eq!(clothes.evidence["completion_info"]["seed"], 42);
    assert_eq!(
        clothes.evidence["completion_evidence"]["boundary_score"],
        0.94
    );
    assert_eq!(clothes.evidence["completed_pixels"], 19);
    assert_eq!(clothes.evidence["filled_pixels"], 19);
    assert_eq!(clothes.evidence["filled_count"], 1);
    assert_eq!(
        clothes.evidence["completion_source_layer_id"],
        "stable-clothes"
    );
}

#[test]
fn completion_evidence_survives_export_project_and_model_pack_readback() -> Result<()> {
    let input = tempfile::tempdir()?;
    let output = tempfile::tempdir()?;
    let (path, images) = fixture(input.path())?;
    let bytes = fs::read(&path)?;
    let mut document = Segmentation::reopen(&path)?;
    assert_evidence(&document);
    document.layers.swap(0, 1);
    document.layers[0].name = "renamed hair".into();
    document.layers[0].visible = false;
    document.layers[1].opacity = 149;
    let exported = document.export(output.path())?;
    let value = read(&exported.join("layers.json"))?;
    assert_eq!(value["layers"][0]["id"], "stable-hair");
    assert_eq!(value["layers"][0]["name"], "renamed hair");
    assert_eq!(value["layers"][0]["visible"], false);
    assert_eq!(value["layers"][1]["opacity"], 149);
    assert!(value.get("completion_evidence_status").is_none());
    for entry in value["layers"].as_array().unwrap() {
        let file = Path::new(entry["file"].as_str().unwrap());
        assert_eq!(file.file_name(), Some(file.as_os_str()));
    }
    let restored = Segmentation::reopen(&exported.join("layers.json"))?;
    assert_evidence(&restored);
    assert_eq!(restored.layer_image(0), images[1]);
    assert_eq!(restored.layer_image(1), images[0]);
    assert_eq!(restored.layers[0].group_path(), "Head/Hair");
    let project = crate::project::save(
        output.path(),
        None,
        Some(std::sync::Arc::new(restored.clone())),
        Default::default(),
    )?;
    let reopened = crate::project::open(&project)?.layers.unwrap();
    assert_evidence(&reopened);
    let package = crate::model_pack::export(
        output.path(),
        None,
        std::sync::Arc::new(reopened),
        Default::default(),
    )?;
    let packed_project = crate::model_pack::resolve_project(&package.join("native_model.json"))?;
    assert_eq!(fs::read(&path)?, bytes);
    input.close()?;
    let packed = crate::project::open(&packed_project)?.layers.unwrap();
    assert_evidence(&packed);
    assert_eq!(
        packed
            .layers
            .iter()
            .map(|l| l.id.as_str())
            .collect::<Vec<_>>(),
        vec!["stable-hair", "stable-clothes"]
    );
    assert_eq!(packed.layer_image(0), images[1]);
    assert_eq!(packed.layer_image(1), images[0]);
    Ok(())
}

#[test]
fn changed_pixels_keep_historical_measurements_with_explicit_scope() -> Result<()> {
    let input = tempfile::tempdir()?;
    let output = tempfile::tempdir()?;
    let (path, _) = fixture(input.path())?;
    let mut document = Segmentation::reopen(&path)?;
    let before = document.layers[0].evidence.clone();
    assert!(document.replace_layer_image(0, document.layer_image(0)));
    assert_eq!(document.layers[0].evidence, before);
    assert!(!document.replace_layer_image(0, RgbaImage::new(1, 1)));
    assert_eq!(document.layers[0].evidence, before);
    let mut pixels = document.layer_image(0);
    pixels.put_pixel(1, 1, image::Rgba([1, 2, 3, 255]));
    assert!(document.replace_layer_image(0, pixels.clone()));
    assert_eq!(document.layers[0].id, "stable-clothes");
    assert_eq!(
        document.layers[0].evidence["completion_evidence"],
        before["completion_evidence"]
    );
    assert_eq!(
        document.layers[0].evidence["completion_evidence_status"],
        "source_pixels_changed"
    );
    assert_eq!(
        document.layers[0].evidence["completion_evidence_scope"],
        "source_pixels"
    );
    assert_eq!(document.layers[0].evidence["review_required"], true);
    let exported = document.export(output.path())?;
    let manifest = read(&exported.join("layers.json"))?;
    assert_eq!(
        manifest["completion_evidence_status"],
        "source_pixels_changed"
    );
    assert_eq!(manifest["completion_evidence_scope"], "source_manifest");
    assert_eq!(manifest["generated_part_count"], 1);
    assert_eq!(manifest["review_required"], true);
    let project = crate::project::save(
        output.path(),
        None,
        Some(std::sync::Arc::new(document)),
        Default::default(),
    )?;
    let reopened = crate::project::open(&project)?.layers.unwrap();
    assert_eq!(
        reopened.layers[0].evidence["completion_evidence_status"],
        "source_pixels_changed"
    );
    assert_eq!(reopened.layer_image(0), pixels);
    Ok(())
}

#[test]
fn merged_layer_has_derived_provenance_and_retains_source_evidence() -> Result<()> {
    let input = tempfile::tempdir()?;
    let output = tempfile::tempdir()?;
    let (path, _) = fixture(input.path())?;
    let mut document = Segmentation::reopen(&path)?;
    document.layers[1].groups = document.layers[0].groups.clone();
    let before = document.composite();
    let merged = document.merge_visible_pair(1).unwrap();
    let merged_id = merged.id.clone();
    assert_ne!(merged_id, "stable-hair");
    assert_eq!(merged.evidence["completion_evidence_status"], "derived");
    assert_eq!(
        merged.evidence["completion_evidence_scope"],
        "source_layers"
    );
    assert!(merged.evidence.get("completion_method").is_none());
    assert_eq!(
        merged.evidence["completion_source_layer_ids"],
        json!(["stable-clothes", "stable-hair"])
    );
    assert_eq!(
        merged.evidence["completion_source_evidence"][0]["metadata"]["completion_info"]["seed"],
        42
    );
    document.layers = vec![merged];
    assert_eq!(document.composite(), before);
    let exported = document.export(output.path())?;
    let reopened = Segmentation::reopen(&exported.join("layers.json"))?;
    assert_eq!(reopened.layers[0].id, merged_id);
    assert_eq!(
        reopened.layers[0].evidence["completion_evidence_status"],
        "derived"
    );
    assert_eq!(reopened.evidence["review_required"], true);
    assert_eq!(reopened.composite(), before);
    Ok(())
}

#[test]
fn layer_removal_and_copy_mark_source_summary_as_historical() -> Result<()> {
    let input = tempfile::tempdir()?;
    let output = tempfile::tempdir()?;
    let (path, _) = fixture(input.path())?;
    for copy in [false, true] {
        let mut document = Segmentation::reopen(&path)?;
        if copy {
            let mut duplicate = document.layers[0].clone();
            duplicate.id = new_layer_id();
            document.layers.push(duplicate);
        } else {
            document.layers.remove(0);
        }
        let exported = document.export(output.path())?;
        let manifest = read(&exported.join("layers.json"))?;
        assert_eq!(manifest["completion_evidence_status"], "layer_set_changed");
        assert_eq!(manifest["completion_evidence_scope"], "source_manifest");
        assert_eq!(manifest["generated_part_count"], 1);
        assert_eq!(manifest["review_required"], true);
    }
    Ok(())
}

#[test]
fn old_manifests_without_evidence_remain_plain_and_ids_become_stable() -> Result<()> {
    let input = tempfile::tempdir()?;
    let output = tempfile::tempdir()?;
    RgbaImage::from_pixel(2, 3, image::Rgba([1, 2, 3, 127])).save(input.path().join("old.png"))?;
    let path = input.path().join("layers.json");
    fs::write(
        &path,
        r#"{"model":"old","canvas":[2,3],"layers":[{"name":"old","file":"old.png"}]}"#,
    )?;
    let document = Segmentation::reopen(&path)?;
    let id = document.layers[0].id.clone();
    assert!(document.evidence.is_empty());
    assert!(document.layers[0].evidence.is_empty());
    let exported = document.export(output.path())?;
    let manifest = read(&exported.join("layers.json"))?;
    assert!(manifest.get("completion_strategy_requested").is_none());
    assert!(manifest["layers"][0].get("completion_method").is_none());
    let restored = Segmentation::reopen(&exported.join("layers.json"))?;
    assert_eq!(restored.layers[0].id, id);
    assert_eq!(restored.layer_image(0), document.layer_image(0));
    Ok(())
}

#[test]
fn metadata_never_overwrites_authoritative_layer_or_document_fields() -> Result<()> {
    let input = tempfile::tempdir()?;
    let output = tempfile::tempdir()?;
    let (path, _) = fixture(input.path())?;
    let mut document = Segmentation::reopen(&path)?;
    for key in [
        "id",
        "name",
        "file",
        "groups",
        "group_path",
        "opacity",
        "visible",
        "psd_bounds",
    ] {
        document.layers[0]
            .evidence
            .insert(key.into(), json!("../outside.png"));
    }
    for key in ["model", "canvas", "layers", "unrelated"] {
        document.evidence.insert(key.into(), json!("spoofed"));
    }
    let exported = document.export(output.path())?;
    let manifest = read(&exported.join("layers.json"))?;
    assert_eq!(manifest["model"], "evidence fixture");
    assert_eq!(manifest["canvas"], json!([40, 60]));
    assert_eq!(manifest["layers"][0]["id"], "stable-clothes");
    assert_eq!(manifest["layers"][0]["name"], "clothes_top");
    assert_eq!(manifest["layers"][0]["opacity"], 237);
    assert_eq!(manifest["layers"][0]["visible"], true);
    assert_eq!(manifest["layers"][0]["file"], "000_clothes_top.png");
    assert!(manifest.get("unrelated").is_none());
    assert_eq!(
        Segmentation::reopen(&exported.join("layers.json"))?.layer_image(0),
        document.layer_image(0)
    );
    Ok(())
}

#[test]
fn oversized_or_deep_evidence_is_rejected_on_file_import() -> Result<()> {
    let input = tempfile::tempdir()?;
    let (path, _) = fixture(input.path())?;
    let template = read(&path)?;
    let mut deep = json!(0);
    for _ in 0..14 {
        deep = json!({"nested":deep});
    }
    let wide: serde_json::Map<_, _> = (0..257).map(|i| (format!("k{i}"), json!(i))).collect();
    let many_nodes = json!(vec![vec![vec![0; 20]; 20]; 21]);
    let large_bytes = json!(vec!["x".repeat(16384); 5]);
    for value in [
        json!("x".repeat(16385)),
        json!(vec![0; 2049]),
        Value::Object(wide),
        deep,
        many_nodes,
        large_bytes,
    ] {
        let mut manifest = template.clone();
        manifest["layers"][0]["completion_evidence"] = value;
        fs::write(&path, serde_json::to_vec(&manifest)?)?;
        assert!(Segmentation::reopen(&path).is_err());
    }
    Ok(())
}

#[test]
fn invalid_evidence_export_leaves_output_directory_untouched() -> Result<()> {
    let input = tempfile::tempdir()?;
    let output = tempfile::tempdir()?;
    let (path, _) = fixture(input.path())?;
    let mut document = Segmentation::reopen(&path)?;
    document.layers[0]
        .evidence
        .insert("completion_evidence".into(), json!("x".repeat(16385)));
    fs::write(output.path().join("keep.txt"), b"keep")?;
    assert!(document.export(output.path()).is_err());
    assert_eq!(fs::read_dir(output.path())?.count(), 1);
    assert_eq!(fs::read(output.path().join("keep.txt"))?, b"keep");
    Ok(())
}
