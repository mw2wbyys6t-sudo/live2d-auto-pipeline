// Test-only capture. Requires explicitly supplied, isolated installation, WAV,
// per-sample timeline and a local video. Never enables camera capture.
fn exercise_voice(host: &mut Host, id: &str, ctx: &egui::Context, dir: &Path, output: &Path) {
    use std::io::Write;
    use crate::face_capture::FaceCapturePanel;
    use crate::param_mixer::ExpressionPreset;
    let video = PathBuf::from(std::env::var_os("STUDIO_TEST_VIDEO").unwrap());
    let wav = PathBuf::from(std::env::var_os("STUDIO_TEST_WAV").unwrap());
    let timeline_path = PathBuf::from(std::env::var_os("STUDIO_TEST_TIMELINE").unwrap());
    let timeline: AudioLipSyncTimeline = workspace_store::read_json(&timeline_path).unwrap();
    let root = PathBuf::from(std::env::var_os("STUDIO_REAL_PET_TEST_ROOT").unwrap());
    assert!(video.is_file() && wav.is_file() && output.starts_with(root));
    fs::create_dir(output).unwrap();
    let mut log = std::io::BufWriter::new(fs::File::create(output.join("trace.jsonl")).unwrap());
    let mut capture = std::io::BufWriter::new(fs::File::create(output.join("live.bgra")).unwrap());
    let meta = fs::read(dir.join("status.json")).unwrap();
    fs::write(output.join("initial.json"), &meta).unwrap();
    let report: Report = serde_json::from_slice(&meta).unwrap();
    println!("mouth {:?}, response {} pixels, residual {}", report.mouth_map,
             report.mouth_probe.pixels, report.mouth_probe.residual);
    assert_eq!(report.mouth_probe.state, "visible");
    let mut engine = crate::runtime::Runtime::start();
    let timeout = Instant::now();
    while engine.is_pending() {
        assert!(timeout.elapsed().as_secs() < 32, "{}",engine.status());
        assert!(engine.poll().is_none(),"{}",engine.status());
        std::thread::sleep(Duration::from_millis(10));
    }
    assert!(engine.managed(),"{}",engine.status());
    let mut panel=FaceCapturePanel::default();
    panel.set_video_path(&video);
    panel.tracking_active = true;
    panel.start_tracking(ctx, engine.port());
    let mut preview = LivePreview::default();
    let timeout = Instant::now();
    while !panel.update_capture(ctx, &mut preview, false, false) {
        assert!(panel.tracking_active && timeout.elapsed().as_secs()<25,"{}",panel.status);
        std::thread::sleep(Duration::from_millis(20));
    }
    let mut player=LipSyncPlayer::default();
    let mut clock=speech::Transport::default();
    let mut frames = 0u32;
    let mut requested = false;
    let mut done = false;
    let mut last_preview=0;
    let mut last_sample=0.;
    let mut successes=[0usize;3];
    let mut start_offset=0.;
    let mut stop_at=0.;
    let mut prev = Instant::now();
    let start=prev;
    loop {
        let now=Instant::now();
        let t=start.elapsed().as_secs_f32();
        let dt=(now-prev).as_secs_f32();
        prev=now;
        assert!(t<player.duration.max(1.)+30. || done, "audio clock stalled");
        if !requested && t>=1.8 {
            clock.start(&mut player, "本机波形验收", &wav, timeline.clone(),0.).unwrap();
            requested=true;
            start_offset=t;
        }
        let face=panel.update_capture(ctx,&mut preview,false,false);
        let use_face=face && (!requested || clock.position>2.4);
        if !use_face {preview.set_face_capture_frame(None);}
        if requested {
            clock.update(&mut player,dt,0.,false).unwrap();
            if !clock.playing() && !done {
                done=true;stop_at=t;
            }
            assert!(done || clock.position>=last_sample,"sample clock went backwards");
            last_sample=clock.position;
        }
        let fading=clock.drive(&player,&mut preview);
        let smile=(4.8..7.4).contains(&clock.position);
        preview.mixer.expression=if smile {ExpressionPreset::Smile} else {ExpressionPreset::Neutral};
        let pose=preview.mixer.resolve(&preview.params,None,t,false);
        let send_face=use_face && !done;
        let active=player.active || fading || send_face;
        if active || host.last_mouth.is_some() {
            host.mouth(id,active.then_some(&pose),send_face);
        }
        host.poll(id,true,ctx);
        assert!(host.report.ready(), "{}", host.report.error);
        if host.report.preview>last_preview {
            let pixels=fs::read(dir.join("preview.bgra")).unwrap();
            assert_eq!(pixels.len(),report.width*report.height*4);
            capture.write_all(&pixels).unwrap();
            last_preview=host.report.preview;
            frames+=1;
        }
        let section=if done {"stop"} else if !requested {"face"} else if use_face {"joint"} else {"audio"};
        if !done {
            successes[if !requested {0} else if use_face {2} else {1}]+=1;
        }
        let row=json!({"seconds":t,"audio_time":clock.position,"rms":clock.energy,
            "weight":clock.weight,"section":section,"expression":smile,"confidence":clock.confidence,
            "jaw":pose.mouth_open,"target":player.mouth_open,"form":pose.mouth_form,
            "pose":[pose.angle_x,pose.angle_y,pose.eye_l_open,pose.eye_r_open],
            "sent":active,"pet":host.report.mouth,"frame_ms":host.report.frame_ms,
            "sent_us":host.report.sent_us,"rendered_frame":host.report.preview,
            "capture":frames,"audio_start":start_offset});
        writeln!(log,"{row}").unwrap();
        if done && t-stop_at > 0.9 && (host.report.mouth.abs()<0.001 || t-stop_at>2.) {break;}
        std::thread::sleep(Duration::from_millis(7));
    }
    panel.stop_tracking();
    log.flush().unwrap();
    capture.flush().unwrap();
    println!("observations {:?}, visible host frames {frames}, restored {}",successes,host.report.mouth);
    assert!(successes.iter().all(|x| *x>5) && frames>=20);
    assert!(host.report.mouth.abs()<0.001);
}
