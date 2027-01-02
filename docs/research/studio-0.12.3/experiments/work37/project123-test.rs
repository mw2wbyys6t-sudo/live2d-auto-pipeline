#[test]
fn verify_project_123() -> Result<()> {
    let work = PathBuf::from(std::env::var_os("LOCAL_WORK123").unwrap());
    let atlas = work.join("finalprofile123/Pygmalion Studio/workspace/projects/Atlas/project.json");
    let restored = open(&atlas)?;
    assert_eq!(restored.layers.unwrap().layers.len(),39);
    assert_eq!(restored.settings.zoom,1.25);
    assert!(restored.source.unwrap().is_file());
    assert_eq!(crate::recent::load()[0].path,atlas);
    let settings=crate::workspace_store::load_settings();
    assert!(settings.expert_mode);
    assert_eq!(settings.max_concurrent_pets,3);
    println!("Atlas project opened, 39 layers, zoom, settings and recents preserved");
    let dest = work.parent().unwrap().parent().unwrap().join("Pygmalion-Examples-0.12.3");
    let example=dest.join("Nona");
    if !example.exists() {
        fs::create_dir_all(&dest)?;
        let seg = Segmentation::reopen(&work.join("installed123-Nona/layers/layers.json"))?;
        let photo=work.parent().unwrap().parent().unwrap().join("studio-main/docs/assets/demos/nona_input.png");
        let snapshot=save(&dest,Some(&photo),Some(Arc::new(seg)),Settings{
            stage:Stage::Create,selected_layer:None,show_source:false,zoom:1.,checkerboard:true,
            model_manifest:None,bindings:Default::default(),runtime_model:None,
            motion:Some(crate::motion::performance_document("dance",1.)?),
        })?;
        let generated=snapshot.parent().unwrap().canonicalize()?;
        assert_eq!(generated.parent().unwrap(),dest.canonicalize()?);
        assert!(generated.file_name().unwrap().to_string_lossy().starts_with("pygmalion-project-"));
        fs::rename(generated,&example)?;
    }
    let restored=open(&example.join("project.json"))?;
    assert_eq!(restored.layers.unwrap().layers.len(),47);
    let mut editor=crate::motion::Editor::default();
    editor.restore_snapshot(restored.settings.motion);
    assert!(editor.has_document());
    println!("Nona opened, 47 layers, {}",editor.timeline_summary());
    Ok(())
}
