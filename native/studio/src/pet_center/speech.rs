//! One audio transport shared by tracking, local preview, and the desktop host.
use super::*;
use playback::Wave;

#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub(super) struct Settings {
    pub gain: f32,
    pub smoothing: f32,
    pub offset_ms: f32,
    pub speech_share: f32,
    pub voicevox_speaker: u16,
    pub edge_voice: usize,
}
impl Default for Settings {
    fn default() -> Self {
        Self { gain:1., smoothing:0., offset_ms:0., speech_share:1., voicevox_speaker:1, edge_voice:0 }
    }
}
impl Settings {
    pub fn valid(self) -> Self {
        Self { gain:self.gain.clamp(0.3,2.5), smoothing:self.smoothing.clamp(0.,100.),
            offset_ms:self.offset_ms.clamp(-350.,350.), speech_share:self.speech_share.clamp(0.,1.), voicevox_speaker:self.voicevox_speaker, edge_voice:self.edge_voice.min(2) }
    }
}

#[derive(Default)]
pub(super) struct Transport {
    pub settings: Settings,
    settings_dirty: bool,
    wave: Option<Wave>,
    #[cfg(windows)]
    device: Option<playback::Device>,
    pub position: f32,
    pub paused: bool,
    pub peaks: Vec<(f32,f32)>,
    pub energy: f32,
    gain: f32,
    last: Option<f32>,
    elapsed_at_start: Option<Instant>,
    fade: Option<(Instant,LipSyncInput)>,
    pub face: bool,
    pub confidence: Option<f32>,
    pub weight: f32,
    pub form: f32,
    pub jaw: f32,
}

impl LipSyncPlayer {
    pub(super) fn sample(&self, time: f32) -> [f32;6] {
        let rows = &self.audio_frames;
        if rows.is_empty() || !time.is_finite() || time < 0. || time>=self.duration {
            return [0.;6];
        }
        let next = rows.partition_point(|f| f.t <= time);
        let left = &rows[next.saturating_sub(1)];
        let right = rows.get(next).unwrap_or(left);
        let f = ((time-left.t)/(right.t-left.t).max(1e-6)).clamp(0.,1.);
        let a = [left.mouth_open,left.a,left.i,left.u,left.e,left.o];
        let b = [right.mouth_open,right.a,right.i,right.u,right.e,right.o];
        std::array::from_fn(|i|(a[i]+(b[i]-a[i])*f).clamp(0.,1.))
    }
    fn pose(&mut self, params: [f32;6]) {
        let [jaw,a,i,u,e,o] = params;
        self.mouth_open = jaw;
        let weights = [a,i,u,e,o];
        self.current_viseme = if jaw > 0.05 {
            (0..5).max_by(|&i,&j| weights[i].total_cmp(&weights[j]))
        } else {None};
        self.current_vowels = Some(weights);
    }
}

impl Transport {
    pub fn start(&mut self, lip: &mut LipSyncPlayer, text:&str, path:&Path,
                 timeline:AudioLipSyncTimeline, volume:f32) -> Result<(),String> {
        self.stop(lip);
        self.wave=None;
        self.peaks.clear();
        lip.audio_frames.clear();
        let wave = Wave::read(path)?;
        if timeline.frames.is_empty() || timeline.frames.len() > 120_000
            || (wave.seconds() - timeline.duration_sec).abs()>0.04
            || !(10.0..=60.0).contains(&timeline.fps)
            || timeline.frames[0].t.abs() > 0.001
            || timeline.frames.windows(2).any(|p| p[1].t <= p[0].t)
            || (timeline.frames.last().unwrap().t - wave.seconds()).abs() > 1.5/timeline.fps {
            return Err("口型时间轴与 WAV 不匹配，已停止播放。".into());
        }
        self.peaks=wave.waveform(310);
        self.wave=Some(wave);
        self.paused=false;
        self.position=0.;
        self.fade=None;
        self.seek(0.,volume)?;
        lip.start_audio_timeline(text,timeline);
        Ok(())
    }

    pub fn clear_character(&mut self, lip:&mut LipSyncPlayer) {
        self.stop(lip);
        self.fade=None;
        self.position=0.;
        self.peaks.clear();
        self.wave=None;
        *lip=LipSyncPlayer::default();
    }

    pub fn playing(&self) -> bool {
        #[cfg(windows)]
        {
            self.device.is_some()
        }
        #[cfg(not(windows))]
        {
            self.wave.is_some() && self.elapsed_at_start.is_some()
        }
    }

    pub fn seek(&mut self, seconds:f32, volume:f32) -> Result<(),String> {
        let wave=self.wave.as_ref().ok_or("没有可播放的 WAV")?;
        let frame=((seconds.max(0.)*wave.rate as f32) as usize).min(wave.frames().saturating_sub(1));
        self.gain=volume.clamp(0.,1.);
        self.position=frame as f32/wave.rate as f32;
        self.last=None;
        self.elapsed_at_start=Some(Instant::now());
        #[cfg(windows)] {
            self.device=None;
            self.device=Some(playback::Device::play(wave,frame,self.gain,self.paused)?);
            Ok(())
        }
        #[cfg(not(windows))] {
            Ok(())
        }
    }

    pub fn toggle(&mut self) -> Result<(),String> {
        #[cfg(windows)] {
            let output=self.device.as_ref().ok_or("没有正在播放的音频")?;
            output.pause(!self.paused)?;
            self.paused=!self.paused;
            self.last=None;
        }
        #[cfg(not(windows))] {
            if !self.playing() {
                return Err("没有正在播放的音频".into());
            }
            self.paused = !self.paused;
            self.last = None;
        }
        Ok(())
    }

    pub fn stop(&mut self, lip:&mut LipSyncPlayer) {
        if lip.active && lip.is_audio_driven() {
            self.fade=Some((Instant::now(),lip.to_lip_sync_input()));
        }
        #[cfg(windows)] {self.device=None;}
        self.energy=0.;
        self.paused=false;
        self.last=None;
        self.elapsed_at_start=None;
        lip.stop();
    }

    pub fn update(&mut self, lip:&mut LipSyncPlayer, dt:f32, volume:f32, muted:bool) -> Result<(),String> {
        if self.playing() {
            let effective_vol = if muted { 0. } else { volume.clamp(0., 1.) };
            #[cfg(windows)]
            {
                if (effective_vol - self.gain).abs() > 0.0001 {
                    self.seek(self.position, effective_vol)?;
                }
                let wave = self.wave.as_ref().ok_or("音频已释放")?;
                let frame = self.device.as_mut().ok_or("播放设备不可用")?.frame()?;
                self.position = frame as f32 / wave.rate as f32;
                lip.elapsed = self.position;
                if frame >= wave.frames() {
                    self.stop(lip);
                    return Ok(());
                }
            }
            #[cfg(not(windows))]
            {
                self.gain = effective_vol;
                let total_sec = self.wave.as_ref().map_or(0., Wave::seconds);
                if !self.paused {
                    self.position = (self.position + dt.clamp(0., 0.1)).min(total_sec);
                }
                lip.elapsed = self.position;
                if self.position >= total_sec - 1e-4 {
                    self.stop(lip);
                    return Ok(());
                }
            }
            if self.paused || muted {
                self.energy=0.;
                lip.pose([0.;6]);
                return Ok(());
            }
            let wave = self.wave.as_ref().ok_or("音频已释放")?;
            self.energy=wave.rms(self.position);
            let settings=self.settings.valid();
            let mut values=lip.sample(self.position+settings.offset_ms/1000.);
            let previous=lip.current_vowels.unwrap_or_default();
            let alpha=if let Some(last)=self.last && settings.smoothing>0. {
                1.-(-(self.position-last).max(0.)*1000./settings.smoothing).exp()
            } else {1.};
            self.last=Some(self.position);
            let gate=values[0] < 0.0001;
            for (i, value) in values.iter_mut().enumerate(){
                let prev=if i==0 {lip.mouth_open} else {previous[i-1]};
                let target=(*value*settings.gain).clamp(0.,1.);
                *value=if gate {0.} else {prev+(target-prev)*alpha};
            }
            lip.pose(values);
            return Ok(());
        }
        // Only a separately requested text rehearsal has no audio clock.
        if !lip.is_audio_driven() {lip.step(dt);}
        Ok(())
    }

    pub fn drive(&mut self, lip:&LipSyncPlayer, preview:&mut LivePreview) -> bool {
        let mut input=lip.to_lip_sync_input();
        let mut envelope=1.;
        if input.active {
            self.fade=None;
            if let Some(at)=self.elapsed_at_start {
                envelope=(at.elapsed().as_secs_f32()/0.035).clamp(0.,1.);
            }
        } else if let Some((at,mut previous))=self.fade {
            let remaining=(1.-at.elapsed().as_secs_f32()/0.09).clamp(0.,1.);
            if remaining>0. {
                previous.mouth_open*=remaining;
                if let Some(v)=previous.vowels.as_mut() {for x in v {*x*=remaining;}}
                input=previous;
                envelope=remaining;
            } else { self.fade=None; }
        }
        preview.mixer.speech_share=self.settings.speech_share;
        preview.mixer.speech_envelope=envelope;
        preview.set_lip_sync(input);
        self.face=preview.mixer.has_face();
        self.confidence=preview.mixer.face_confidence;
        self.weight=preview.mixer.speech_weight();
        self.fade.is_some()
    }
}

impl PetCenterPanel {
    pub(super) fn voice_tick(&mut self,ctx:&egui::Context,live:&mut LivePreview,dt:f32) {
        if let Err(message)=self.transport.update(&mut self.lip_sync,dt,self.volume,self.muted) {
            self.stop_voice();
            self.status=message;
        }
        let transitioning=self.transport.drive(&self.lip_sync,live);
        let params=live.mixer.resolve(&live.params,None,self.stage_elapsed,false);
        self.transport.form=params.mouth_form;
        self.transport.jaw=params.mouth_open;
        let standalone = if self.transport.face && !self.link_capture {
            // Never route face values to a desktop model if the user disabled linking.
            let mut mixer = live.mixer.clone();
            mixer.set_face_capture_frame(None);
            Some(mixer.resolve(&live.params,None,self.stage_elapsed,false))
        } else {None};
        self.sessions.mouth(self.instances.get(self.selected), standalone.as_ref().unwrap_or(&params),
            self.lip_sync.active || transitioning, self.transport.face && self.link_capture);
        if self.voice_job_busy || self.lip_sync.active || transitioning {
            ctx.request_repaint_after(std::time::Duration::from_millis(16));
        }
    }

    pub(super) fn transport_ui(&mut self,ui:&mut egui::Ui,tools:&Tools) {
        let _ = tools;
        let playing=self.transport.playing();
        if self.synth_pending && ui.small_button("取消本次播放").clicked(){
            self.stop_voice();
            self.status="已取消播放，等待当前音频处理结束。".into();
        }
        ui.horizontal_wrapped(|ui|{
            #[cfg(any(windows,target_os="macos"))]
            if ui.add_enabled(!self.voice_job_busy,egui::Button::new("导入 WAV")).clicked()
                && let Some(path)=rfd::FileDialog::new().add_filter("WAV",&["wav"]).pick_file() {
                self.spawn_audio(tools,"本地音频".into(), Some(path));
            }
            if playing && ui.button(if self.transport.paused {"继续"} else {"暂停"}).clicked()
                && let Err(e)=self.transport.toggle() {self.status=e;}
            if !playing && self.transport.wave.is_some() && !self.lip_sync.audio_frames.is_empty()
                && ui.button("重播").clicked() {
                match self.transport.seek(0.,if self.muted {0.}else{self.volume}) {
                    Ok(()) => {self.lip_sync.active=true; self.lip_sync.elapsed=0.;}
                    Err(e) => self.status=e,
                }
            }
            if self.transport.wave.is_some() {
                let state=if self.transport.paused {"暂停"} else if playing && self.muted {"静音"} else if playing {"播放"} else {"停止"};
                ui.monospace(format!("{state}  {:.2} / {:.2} s",self.transport.position,self.lip_sync.duration));
            }
        });
        let transport=&mut self.transport;
        if !transport.peaks.is_empty() {
            let (area,response)=ui.allocate_exact_size(egui::vec2(ui.available_width(),46.),egui::Sense::click());
            let painter=ui.painter_at(area);
            painter.rect_filled(area,5.,theme::accent_lavender().gamma_multiply(0.09));
            let cursor=area.left()+area.width()*(transport.position/self.lip_sync.duration.max(0.01)).clamp(0.,1.);
            for (k,(lo,hi)) in transport.peaks.iter().enumerate() {
                let x=area.left()+area.width()*k as f32/transport.peaks.len() as f32;
                let col=if x<=cursor {theme::accent_cyan()}else{theme::accent_lavender()};
                let point=|amp:f32|egui::pos2(x,area.center().y-amp*area.height()*0.45);
                painter.line_segment([point(*lo-0.016),point(*hi+0.016)],Stroke::new(1.2_f32,col));
            }
            painter.vline(cursor,area.y_range(),Stroke::new(1.5_f32,theme::accent_coral()));
            if playing && response.clicked() && let Some(pos)=response.interact_pointer_pos() {
                let t=((pos.x-area.left())/area.width().max(1.)).clamp(0.,1.)*self.lip_sync.duration;
                if let Err(e)=transport.seek(t,if self.muted {0.} else {self.volume}){
                    transport.stop(&mut self.lip_sync); self.status=e;
                }
            }
        }
        let old=transport.settings;
        ui.collapsing("语音与面捕调试",|ui|{
            ui.weak(if playing {"音频设备采样时钟 · 点击波形跳转"} else {"播放后显示实测能量与设备位置"});
            let db=20.*transport.energy.max(0.00001).log10();
            ui.monospace(format!("能量 {db:.1} dBFS   开合 {:.2}   嘴形 {:+.2}",transport.jaw,transport.form));
            let face=if !transport.face {"面捕无信号".to_owned()} else if let Some(value)=transport.confidence {
                format!("人脸检测置信度 {:.0}%",value*100.)
            } else {"面捕有效 · 未报告置信度".to_owned()};
            ui.label(format!("{face} · 语音权重 {:.0}%",100.*transport.weight));
            ui.weak("元音为频谱估计。语音占比只影响嘴部，面捕可继续控制头眼。");
            let s=&mut transport.settings;
            ui.add(egui::Slider::new(&mut s.speech_share,0.0..=1.).text("语音占比"));
            ui.add(egui::Slider::new(&mut s.gain,0.3..=2.5).text("开合增益"));
            ui.add(egui::Slider::new(&mut s.smoothing,0.0..=100.).text("平滑 ms"));
            ui.add(egui::Slider::new(&mut s.offset_ms,-350.0..=350.).text("提前 ms"));
            if ui.small_button("恢复默认").clicked(){
                *s=Settings{voicevox_speaker:s.voicevox_speaker,edge_voice:s.edge_voice,..Default::default()};
            }
            if !playing && !self.voice_job_busy && !self.subtitle_preview.trim().is_empty()
                && ui.small_button("仅预演字幕和嘴型（无声）").clicked(){
                transport.clear_character(&mut self.lip_sync);
                self.lip_sync.start(&self.subtitle_preview);
                self.status="按文字节奏排练，未合成语音。".into();
            }
        });
        transport.settings_dirty |= old != transport.settings;
        if transport.settings_dirty && !ui.input(|i|i.pointer.any_down()) {
            transport.settings_dirty = false;
            if let Some(path)=&self.roster_path && let Err(err)=self.save_roster_to(path) {
                self.status=format!("语音设置仅本次生效，未写入磁盘（{err}）");
            }
        }
    }
}
