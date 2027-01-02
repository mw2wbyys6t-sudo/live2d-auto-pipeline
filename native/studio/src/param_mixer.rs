//! Unified Multi-Input Parameter Mixer & Expression Scheduler (Section 16).
//!
//! Blends simultaneous input channels (Manual, Showcase, Timeline, FaceCapture,
//! Gaze, LipSync, Expression, ProceduralIdle) with explicit priorities, weights,
//! and blend modes (Override / Additive / Multiply) so eye tracking, blinking,
//! breathing, speech lip-sync, expressions, timeline curves, and head tracking
//! all operate concurrently without clobbering one another.

/// Full Live2D Cubism-aligned 2.5D rig parameter vector (9-DOF head + body + L/R eyes + brows + mouth + limbs).
#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
pub struct RigParams {
    // 9-DOF head control (3 rotations + 3 spatial translations + 3 local shape corrections)
    pub angle_x: f32,
    pub angle_y: f32,
    pub angle_z: f32,
    pub head_pos_x: f32,
    pub head_pos_y: f32,
    pub head_pos_z: f32,
    pub perspective_boost: f32,
    pub cheek_puff: f32,
    pub jaw_shift: f32,

    // Body
    pub body_angle_x: f32,
    pub body_angle_y: f32,
    pub body_angle_z: f32,
    pub breath: f32,

    // Independent L/R eyes & binocular gaze
    pub eye_l_open: f32,
    pub eye_r_open: f32,
    pub eye_l_smile: f32,
    pub eye_r_smile: f32,
    pub eyeball_x: f32,
    pub eyeball_l_x: f32,
    pub eyeball_r_x: f32,
    pub eyeball_y: f32,

    // Brows & cheek
    pub brow_l_y: f32,
    pub brow_r_y: f32,
    pub brow_l_angle: f32,
    pub brow_r_angle: f32,
    pub cheek_blush: f32,

    // Mouth & visemes
    pub mouth_open: f32,
    pub mouth_form: f32,
    pub vowel_a: f32,
    pub vowel_i: f32,
    pub vowel_u: f32,
    pub vowel_e: f32,
    pub vowel_o: f32,

    // Limbs
    pub arm_l_angle: f32,
    pub arm_r_angle: f32,
    pub forearm_l_angle: f32,
    pub forearm_r_angle: f32,
    pub leg_l_angle: f32,
    pub leg_r_angle: f32,
    pub calf_l_angle: f32,
    pub calf_r_angle: f32,
    #[serde(default)]
    pub move_x: f32,
    #[serde(default)]
    pub move_y: f32,
}

impl Default for RigParams {
    fn default() -> Self {
        Self {
            angle_x: 0.0,
            angle_y: 0.0,
            angle_z: 0.0,
            head_pos_x: 0.0,
            head_pos_y: 0.0,
            head_pos_z: 0.0,
            perspective_boost: 0.0,
            cheek_puff: 0.0,
            jaw_shift: 0.0,
            body_angle_x: 0.0,
            body_angle_y: 0.0,
            body_angle_z: 0.0,
            breath: 0.0,
            eye_l_open: 1.0,
            eye_r_open: 1.0,
            eye_l_smile: 0.0,
            eye_r_smile: 0.0,
            eyeball_x: 0.0,
            eyeball_l_x: 0.0,
            eyeball_r_x: 0.0,
            eyeball_y: 0.0,
            brow_l_y: 0.0,
            brow_r_y: 0.0,
            brow_l_angle: 0.0,
            brow_r_angle: 0.0,
            cheek_blush: 0.0,
            mouth_open: 0.0,
            mouth_form: 0.0,
            vowel_a: 0.0,
            vowel_i: 0.0,
            vowel_u: 0.0,
            vowel_e: 0.0,
            vowel_o: 0.0,
            arm_l_angle: 0.0,
            arm_r_angle: 0.0,
            forearm_l_angle: 0.0,
            forearm_r_angle: 0.0,
            leg_l_angle: 0.0,
            leg_r_angle: 0.0,
            calf_l_angle: 0.0,
            calf_r_angle: 0.0,
            move_x: 0.0,
            move_y: 0.0,
        }
    }
}

impl RigParams {
    pub fn clamp_all(&mut self) {
        self.angle_x = self.angle_x.clamp(-30.0, 30.0);
        self.angle_y = self.angle_y.clamp(-30.0, 30.0);
        self.angle_z = self.angle_z.clamp(-30.0, 30.0);
        self.head_pos_x = self.head_pos_x.clamp(-1.0, 1.0);
        self.head_pos_y = self.head_pos_y.clamp(-1.0, 1.0);
        self.head_pos_z = self.head_pos_z.clamp(-1.0, 1.0);
        self.perspective_boost = self.perspective_boost.clamp(-1.0, 1.0);
        self.cheek_puff = self.cheek_puff.clamp(0.0, 1.0);
        self.jaw_shift = self.jaw_shift.clamp(-1.0, 1.0);
        self.body_angle_x = self.body_angle_x.clamp(-10.0, 10.0);
        self.body_angle_y = self.body_angle_y.clamp(-10.0, 10.0);
        self.body_angle_z = self.body_angle_z.clamp(-10.0, 10.0);
        self.breath = self.breath.clamp(0.0, 1.0);
        self.eye_l_open = self.eye_l_open.clamp(0.0, 1.0);
        self.eye_r_open = self.eye_r_open.clamp(0.0, 1.0);
        self.eye_l_smile = self.eye_l_smile.clamp(0.0, 1.0);
        self.eye_r_smile = self.eye_r_smile.clamp(0.0, 1.0);
        self.eyeball_x = self.eyeball_x.clamp(-1.0, 1.0);
        self.eyeball_l_x = self.eyeball_l_x.clamp(-1.0, 1.0);
        self.eyeball_r_x = self.eyeball_r_x.clamp(-1.0, 1.0);
        self.eyeball_y = self.eyeball_y.clamp(-1.0, 1.0);
        self.brow_l_y = self.brow_l_y.clamp(-1.0, 1.0);
        self.brow_r_y = self.brow_r_y.clamp(-1.0, 1.0);
        self.brow_l_angle = self.brow_l_angle.clamp(-1.0, 1.0);
        self.brow_r_angle = self.brow_r_angle.clamp(-1.0, 1.0);
        self.cheek_blush = self.cheek_blush.clamp(0.0, 1.0);
        self.mouth_open = self.mouth_open.clamp(0.0, 1.0);
        self.mouth_form = self.mouth_form.clamp(-1.0, 1.0);
        self.vowel_a = self.vowel_a.clamp(0.0, 1.0);
        self.vowel_i = self.vowel_i.clamp(0.0, 1.0);
        self.vowel_u = self.vowel_u.clamp(0.0, 1.0);
        self.vowel_e = self.vowel_e.clamp(0.0, 1.0);
        self.vowel_o = self.vowel_o.clamp(0.0, 1.0);
        self.arm_l_angle = self.arm_l_angle.clamp(-65.0, 65.0);
        self.arm_r_angle = self.arm_r_angle.clamp(-65.0, 65.0);
        self.forearm_l_angle = self.forearm_l_angle.clamp(-60.0, 60.0);
        self.forearm_r_angle = self.forearm_r_angle.clamp(-60.0, 60.0);
        self.leg_l_angle = self.leg_l_angle.clamp(-40.0, 40.0);
        self.leg_r_angle = self.leg_r_angle.clamp(-40.0, 40.0);
        self.move_x = self.move_x.clamp(-1.0, 1.0);
        self.move_y = self.move_y.clamp(-1.0, 1.0);
        self.calf_l_angle = self.calf_l_angle.clamp(-55.0, 55.0);
        self.calf_r_angle = self.calf_r_angle.clamp(-55.0, 55.0);
    }

    /// Apply a Live2D standard parameter ID/value pair (used by Timeline, FaceCapture, and external drivers).
    pub fn apply_named(&mut self, id: &str, value: f32, weight: f32, additive: bool) {
        if !value.is_finite() || weight <= 0.0 {
            return;
        }
        let w = weight.clamp(0.0, 1.0);
        let apply = |slot: &mut f32, v: f32| {
            if additive {
                *slot += v * w;
            } else {
                *slot = *slot + (v - *slot) * w;
            }
        };
        match id {
            "ParamAngleX" => apply(&mut self.angle_x, value),
            "ParamAngleY" => apply(&mut self.angle_y, value),
            "ParamAngleZ" => apply(&mut self.angle_z, value),
            "ParamBodyAngleX" => apply(&mut self.body_angle_x, value),
            "ParamBodyAngleY" => apply(&mut self.body_angle_y, value),
            "ParamBodyAngleZ" => apply(&mut self.body_angle_z, value),
            "ParamBreath" => apply(&mut self.breath, value),
            "ParamEyeLOpen" => apply(&mut self.eye_l_open, value),
            "ParamEyeROpen" => apply(&mut self.eye_r_open, value),
            "ParamEyeLSmile" => apply(&mut self.eye_l_smile, value),
            "ParamEyeRSmile" => apply(&mut self.eye_r_smile, value),
            "ParamEyeBallX" => {
                apply(&mut self.eyeball_x, value);
                apply(&mut self.eyeball_l_x, value);
                apply(&mut self.eyeball_r_x, value);
            }
            "ParamEyeBallY" => apply(&mut self.eyeball_y, value),
            "ParamBrowLY" => apply(&mut self.brow_l_y, value),
            "ParamBrowRY" => apply(&mut self.brow_r_y, value),
            "ParamBrowLAngle" => apply(&mut self.brow_l_angle, value),
            "ParamBrowRAngle" => apply(&mut self.brow_r_angle, value),
            "ParamCheek" => apply(&mut self.cheek_blush, value),
            "ParamMouthOpenY" => apply(&mut self.mouth_open, value),
            "ParamMouthForm" => apply(&mut self.mouth_form, value),
            "ParamArmLA" => apply(&mut self.arm_l_angle, value),
            "ParamArmRA" => apply(&mut self.arm_r_angle, value),
            "ParamArmLB" => apply(&mut self.forearm_l_angle, value),
            "ParamArmRB" => apply(&mut self.forearm_r_angle, value),
            "ParamLegLA" => apply(&mut self.leg_l_angle, value),
            "ParamLegRA" => apply(&mut self.leg_r_angle, value),
            "ParamLegLB" => apply(&mut self.calf_l_angle, value),
            "ParamLegRB" => apply(&mut self.calf_r_angle, value),
            "ParamMoveX" => apply(&mut self.move_x, value),
            "ParamMoveY" => apply(&mut self.move_y, value),
            _ => {}
        }
    }
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
pub enum ExpressionPreset {
    #[default]
    Neutral,
    Smile,
    Happy,
    Surprised,
    Angry,
    Sad,
    Shy,
    WinkLeft,
}

impl ExpressionPreset {
    pub const ALL: [Self; 8] = [
        Self::Neutral,
        Self::Smile,
        Self::Happy,
        Self::Surprised,
        Self::Angry,
        Self::Sad,
        Self::Shy,
        Self::WinkLeft,
    ];

    pub fn label(self) -> &'static str {
        match self {
            Self::Neutral => "自然",
            Self::Smile => "微笑",
            Self::Happy => "开心",
            Self::Surprised => "惊讶",
            Self::Angry => "生气",
            Self::Sad => "悲伤",
            Self::Shy => "害羞",
            Self::WinkLeft => "眨眼",
        }
    }
}

#[derive(Clone, Copy, Debug, Default)]
pub struct LipSyncInput {
    pub active: bool,
    pub mouth_open: f32,
    pub vowel: Option<char>,
    pub vowels: Option<[f32; 5]>,
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum MixBlend {
    /// Standard weighted override (Cubism default motion priority).
    #[default]
    Replace,
    /// Additive delta layered on top of lower tracks / base pose.
    Add,
    /// Blend relative to neutral setup pose (`RigParams::default()`).
    Setup,
}

/// Multi-source layered parameter mixer following Cubism's 12-step evaluation order:
/// Base/Load -> Timeline Motion (MixBlend) -> FaceCapture -> Auto EyeBlink
/// (mutually exclusive with active motion eye curves) -> Expression ->
/// Gaze + Micro-saccade -> Breath (Additive) -> LipSync (Max/AEIOU).
/// XPBD Physics and Pose/PartOpacity execute immediately after `resolve()`.
#[derive(Clone, Debug)]
pub struct ParamMixer {
    pub expression: ExpressionPreset,
    pub expression_weight: f32,
    pub timeline_weight: f32,
    pub timeline_blend: MixBlend,
    pub gaze_weight: f32,
    pub face_capture_weight: f32,
    // 1 = speech owns articulation, 0 = defer to an available face signal.
    pub speech_share: f32,
    pub speech_envelope: f32,
    pub face_confidence: Option<f32>,
    pub idle_breath_blink: bool,
    timeline_frame: Vec<(String, f32)>,
    face_frame: Option<Vec<(String, f32)>>,
    lip_sync: LipSyncInput,
}

impl Default for ParamMixer {
    fn default() -> Self {
        Self {
            expression: ExpressionPreset::Neutral,
            expression_weight: 1.0,
            timeline_weight: 1.0,
            timeline_blend: MixBlend::Replace,
            gaze_weight: 1.0,
            face_capture_weight: 1.0,
            speech_share: 1.0,
            speech_envelope: 1.0,
            face_confidence: None,
            idle_breath_blink: true,
            timeline_frame: Vec::new(),
            face_frame: None,
            lip_sync: LipSyncInput::default(),
        }
    }
}

impl ParamMixer {
    pub fn set_timeline_frame(&mut self, frame: Vec<(String, f32)>) {
        self.timeline_frame = frame;
    }

    pub fn clear_timeline(&mut self) {
        self.timeline_frame.clear();
    }

    pub fn set_face_capture_frame(&mut self, frame: Option<Vec<(String, f32)>>) {
        if frame.is_none() { self.face_confidence = None; }
        self.face_frame = frame;
    }

    pub fn set_lip_sync(&mut self, lip: LipSyncInput) {
        self.lip_sync = lip;
    }

    pub fn has_face(&self) -> bool { self.face_frame.is_some() }

    pub fn speech_weight(&self) -> f32 {
        if !self.lip_sync.active { return 0.; }
        let face = if self.face_frame.as_ref().is_some_and(|f|
            f.iter().any(|(k,v)| k == "ParamMouthOpenY" && v.is_finite())) {
            self.face_capture_weight.clamp(0.,1.) * self.face_confidence
                .filter(|v| v.is_finite()).unwrap_or(1.).clamp(0.,1.)
        } else {0.};
        self.speech_envelope.clamp(0.,1.) * (1. - face*(1. - self.speech_share.clamp(0.,1.)))
    }

    /// Studio resolves the following channels in order:
    /// 1. Base/Manual pose
    /// 2. Timeline Motion (`MixBlend`: Replace / Add / Setup)
    /// 3. Real-time FaceCapture override
    /// 4. Procedural EyeBlink (strictly mutually exclusive with active motion eye-open curves,
    ///    manual blink override, or active face capture)
    /// 5. Expression Preset (additive on brows/smile/cheek, multiplicative on eye closure)
    /// 6. Gaze + Micro-saccade (smooth eye & gentle head/body follow)
    /// 7. Procedural Breath (additive wave)
    /// 8. Speech owns jaw and vowel slots, retaining an expression contribution on corners.
    pub fn resolve(
        &self,
        base: &RigParams,
        gaze: Option<crate::gaze::GazeValues>,
        time: f32,
        manual_blink_override: bool,
    ) -> RigParams {
        let mut out = match self.timeline_blend {
            MixBlend::Setup if !self.timeline_frame.is_empty() && self.timeline_weight > 0.0 => {
                RigParams::default()
            }
            _ => base.clone(),
        };

        // Step 1-2: Timeline motion curves with explicit MixBlend mode
        let mut timeline_drives_eye_l = false;
        let mut timeline_drives_eye_r = false;
        if !self.timeline_frame.is_empty() && self.timeline_weight > 0.0 {
            let additive = self.timeline_blend == MixBlend::Add;
            for (id, val) in &self.timeline_frame {
                if id == "ParamEyeLOpen" {
                    timeline_drives_eye_l = true;
                } else if id == "ParamEyeROpen" {
                    timeline_drives_eye_r = true;
                }
                out.apply_named(id, *val, self.timeline_weight, additive);
            }
        }

        // Step 3: Real-time Face Capture (highest priority for head/eye/mouth when active)
        if let Some(frame) = &self.face_frame
            && self.face_capture_weight > 0.0
        {
            for (id, val) in frame {
                out.apply_named(id, *val, self.face_capture_weight, false);
            }
        }

        // Step 4: Procedural EyeBlink (mutually exclusive with motion blink curves & face capture!)
        if self.idle_breath_blink && !manual_blink_override && self.face_frame.is_none() {
            let cycle = time % 3.9;
            let blink_mul = if cycle > 3.68 {
                let u = (cycle - 3.68) / 0.22;
                1.0 - (u * std::f32::consts::PI).sin().clamp(0.0, 1.0)
            } else {
                1.0
            };
            if !timeline_drives_eye_l {
                out.eye_l_open *= blink_mul;
            }
            if !timeline_drives_eye_r {
                out.eye_r_open *= blink_mul;
            }
        }

        // Step 5: Expression Preset layer (additive on brows/smile/cheek, multiplicative on eye closure)
        let ew = self.expression_weight.clamp(0.0, 1.0);
        if ew > 0.0 {
            match self.expression {
                ExpressionPreset::Neutral => {}
                ExpressionPreset::Smile => {
                    out.mouth_form += 0.65 * ew;
                    out.eye_l_smile += 0.45 * ew;
                    out.eye_r_smile += 0.45 * ew;
                    out.brow_l_y += 0.15 * ew;
                    out.brow_r_y += 0.15 * ew;
                }
                ExpressionPreset::Happy => {
                    out.mouth_form += 0.95 * ew;
                    out.mouth_open = out.mouth_open.max(0.45 * ew);
                    out.eye_l_smile += 0.85 * ew;
                    out.eye_r_smile += 0.85 * ew;
                    out.cheek_blush += 0.55 * ew;
                    out.brow_l_y += 0.35 * ew;
                    out.brow_r_y += 0.35 * ew;
                }
                ExpressionPreset::Surprised => {
                    out.mouth_open = out.mouth_open.max(0.70 * ew);
                    out.vowel_o = out.vowel_o.max(0.8 * ew);
                    out.brow_l_y += 0.75 * ew;
                    out.brow_r_y += 0.75 * ew;
                }
                ExpressionPreset::Angry => {
                    out.brow_l_y -= 0.45 * ew;
                    out.brow_r_y -= 0.45 * ew;
                    out.brow_l_angle -= 0.75 * ew;
                    out.brow_r_angle -= 0.75 * ew;
                    out.mouth_form -= 0.65 * ew;
                }
                ExpressionPreset::Sad => {
                    out.brow_l_y -= 0.25 * ew;
                    out.brow_r_y -= 0.25 * ew;
                    out.brow_l_angle += 0.70 * ew;
                    out.brow_r_angle += 0.70 * ew;
                    out.mouth_form -= 0.55 * ew;
                    out.eye_l_open *= 1.0 - 0.22 * ew;
                    out.eye_r_open *= 1.0 - 0.22 * ew;
                }
                ExpressionPreset::Shy => {
                    out.cheek_blush += 0.95 * ew;
                    out.mouth_form += 0.35 * ew;
                    out.brow_l_angle += 0.35 * ew;
                    out.brow_r_angle += 0.35 * ew;
                }
                ExpressionPreset::WinkLeft => {
                    out.eye_l_open *= 1.0 - 0.95 * ew;
                    out.eye_l_smile += 0.8 * ew;
                    out.mouth_form += 0.55 * ew;
                }
            }
        }

        // Step 6: Gaze + Micro-saccade (additive/smooth eyes + gentle head/body follow)
        if let Some(g) = gaze
            && self.gaze_weight > 0.0
        {
            let w = self.gaze_weight.clamp(0.0, 1.0);
            out.eyeball_x = (out.eyeball_x * (1.0 - w) + g.eye_x * w).clamp(-1.0, 1.0);
            out.eyeball_l_x = (out.eyeball_l_x * (1.0 - w) + g.eye_l_x * w).clamp(-1.0, 1.0);
            out.eyeball_r_x = (out.eyeball_r_x * (1.0 - w) + g.eye_r_x * w).clamp(-1.0, 1.0);
            out.eyeball_y = (out.eyeball_y * (1.0 - w) + g.eye_y * w).clamp(-1.0, 1.0);
            if self.face_frame.is_none() {
                out.angle_x += g.head_x * w;
                out.angle_y += g.head_y * w;
                out.body_angle_x += g.body_x * w;
                out.body_angle_y += g.body_y * w;
            }
        }

        // Step 7: Procedural Breath (additive wave)
        if self.idle_breath_blink {
            let breath_wave = (time * 1.65).sin() * 0.5 + 0.5;
            out.breath = (out.breath * 0.2 + breath_wave * 0.8).clamp(0.0, 1.0);
        }

        // A closed phonation frame is a real target. A max blend would let
        // the webcam, a smile preset or a dance curve hold the jaw open.
        let w = self.speech_weight();
        if w > 0. {
            let jaw = self.lip_sync.mouth_open.clamp(0., 1.);
            out.mouth_open += (jaw - out.mouth_open) * w;
            let [a,i,u,e,o] = self.lip_sync.vowels.unwrap_or_else(|| {
                ['A','I','U','E','O'].map(|c| if self.lip_sync.vowel == Some(c) {1.} else {0.})
            }).map(|v| if jaw > 0.005 && v.is_finite() {v.clamp(0.,1.)} else {0.});
            for (slot, target) in [
                (&mut out.vowel_a, a), (&mut out.vowel_i, i), (&mut out.vowel_u, u),
                (&mut out.vowel_e, e), (&mut out.vowel_o, o),
            ] {
                *slot += (target - *slot)*w;
            }
            // Spectral vowels are soft cues, not phoneme labels. A legacy
            // single-vowel audition retains the full expression setting.
            if self.lip_sync.vowels.is_some() {
                let color = (0.72*i + 0.5*e - 0.7*u - 0.54*o).clamp(-1.,1.);
                out.mouth_form = out.mouth_form * (1. - 0.34*w*jaw) + color*w;
            }
        }

        out.clamp_all();
        out
    }

    pub fn active_channels(&self, gaze_active: bool) -> Vec<&'static str> {
        let mut list = Vec::new();
        if !self.timeline_frame.is_empty() {
            list.push("Timeline");
        }
        if self.face_frame.is_some() {
            list.push("FaceCapture");
        }
        if gaze_active {
            list.push("Gaze");
        }
        if self.lip_sync.active {
            list.push("LipSync");
        }
        if self.expression != ExpressionPreset::Neutral {
            list.push("Expression");
        }
        if self.idle_breath_blink {
            list.push("Breath/Blink");
        }
        list
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn multi_source_gaze_lipsync_expression_and_blink_compose_simultaneously() {
        let mut mixer = ParamMixer::default();
        mixer.expression = ExpressionPreset::Smile;
        mixer.set_lip_sync(LipSyncInput {
            active: true,
            mouth_open: 0.72,
            vowel: Some('O'),
            vowels: None,
        });
        let gaze = crate::gaze::GazeValues {
            eye_x: 0.6,
            eye_l_x: 0.56,
            eye_r_x: 0.64,
            eye_y: -0.3,
            head_x: 12.0,
            head_y: -5.0,
            body_x: 2.0,
            body_y: 0.0,
        };
        // Pick time = 3.79s (mid-blink) to confirm blink still closes eyes while gazing & talking
        let resolved = mixer.resolve(&RigParams::default(), Some(gaze), 3.79, false);
        assert!(resolved.eyeball_l_x > 0.5 && resolved.eyeball_r_x > resolved.eyeball_l_x);
        assert!(resolved.angle_x > 10.0, "gaze should turn head");
        assert!(resolved.mouth_open >= 0.70 && resolved.vowel_o > 0.9, "lipsync should drive mouth");
        assert!(resolved.mouth_form > 0.5, "smile expression should stay active");
        assert!(resolved.eye_l_open < 0.25, "natural blink should still fire while gazing/talking");
    }

    #[test]
    fn procedural_blink_yields_when_timeline_drives_eye_open() {
        let mut mixer = ParamMixer::default();
        mixer.idle_breath_blink = true;
        // Motion explicitly holds Left eye open (0.9) while Right eye is not in motion clip
        mixer.set_timeline_frame(vec![("ParamEyeLOpen".into(), 0.9)]);
        // At t = 3.79s procedural blink is active: L must stay at 0.9 (mutually exclusive), R blinks
        let out = mixer.resolve(&RigParams::default(), None, 3.79, false);
        assert!((out.eye_l_open - 0.9).abs() < 1e-4, "motion eye curve must suppress auto-blink on that eye");
        assert!(out.eye_r_open < 0.25, "uncontrolled eye should still blink procedurally");
    }

    #[test]
    fn mix_blend_add_composes_timeline_on_base() {
        let mut mixer = ParamMixer::default();
        mixer.idle_breath_blink = false;
        mixer.timeline_blend = MixBlend::Add;
        mixer.set_timeline_frame(vec![("ParamAngleX".into(), 8.0)]);
        let mut base = RigParams::default();
        base.angle_x = 12.0;
        let out = mixer.resolve(&base, None, 0.2, false);
        assert!((out.angle_x - 20.0).abs() < 1e-4);
    }

    #[test]
    fn continuous_audio_lip_sync_drives_multi_vowel_weights() {
        let mut mixer = ParamMixer::default();
        mixer.idle_breath_blink = false;
        mixer.set_lip_sync(LipSyncInput {
            active: true,
            mouth_open: 0.65,
            vowel: Some('A'),
            vowels: Some([0.52, 0.13, 0.0, 0.0, 0.0]),
        });
        let out = mixer.resolve(&RigParams::default(), None, 0.2, false);
        assert!((out.mouth_open - 0.65).abs() < 1e-4);
        assert!((out.vowel_a - 0.52).abs() < 1e-4);
        assert!((out.vowel_i - 0.13).abs() < 1e-4);
        assert_eq!(out.vowel_o, 0.0);
    }

    #[test]
    fn speech_closes_jaw_during_smile_and_preserves_captured_pose() {
        let mut mixer = ParamMixer::default();
        mixer.expression = ExpressionPreset::Smile;
        mixer.set_timeline_frame(vec![("ParamMouthOpenY".into(),0.82)]);
        mixer.set_face_capture_frame(Some(vec![("ParamMouthOpenY".into(),0.9),
            ("ParamAngleX".into(),-17.),("ParamEyeLOpen".into(),0.12)]));
        let base = RigParams::default();
        let before = mixer.resolve(&base,None,0.,false);
        mixer.set_lip_sync(LipSyncInput{active:true,vowels:Some([0.;5]),..Default::default()});
        let out = mixer.resolve(&base,None,0.,false);
        assert!(out.mouth_open < 0.001 && before.mouth_open > 0.8);
        assert_eq!(out.angle_x,before.angle_x);
        assert_eq!(out.eye_l_open,before.eye_l_open);
        assert!(out.mouth_form>0.5);
        mixer.speech_share=0.5;
        assert!((mixer.resolve(&base,None,0.,false).mouth_open-0.45).abs()<0.001);
        mixer.face_confidence=Some(0.2);
        assert!((mixer.speech_weight()-0.9).abs()<0.001);
        mixer.set_lip_sync(LipSyncInput::default());
        assert_eq!(mixer.resolve(&base,None,0.,false).mouth_open,before.mouth_open);
        mixer.set_face_capture_frame(None);
        mixer.set_lip_sync(LipSyncInput{active:true,..Default::default()});
        assert_eq!(mixer.speech_weight(),1.);
    }

    #[test]
    fn wink_expression_closes_only_left_eye() {
        let mut mixer = ParamMixer::default();
        mixer.expression = ExpressionPreset::WinkLeft;
        mixer.idle_breath_blink = false;
        let out = mixer.resolve(&RigParams::default(), None, 0.5, false);
        assert!(out.eye_l_open < 0.1, "left eye should close on wink");
        assert!(out.eye_r_open > 0.95, "right eye should stay open on wink");
    }

    #[test]
    fn speech_owns_mouth_while_face_capture_keeps_head_and_eyes_then_restores() {
        let mut mixer = ParamMixer::default();
        mixer.speech_share = 1.0;
        mixer.speech_envelope = 1.0;
        mixer.face_confidence = Some(0.95);
        mixer.set_face_capture_frame(Some(vec![
            ("ParamAngleX".into(), 18.0),
            ("ParamAngleY".into(), -9.0),
            ("ParamEyeLOpen".into(), 0.25),
            ("ParamEyeROpen".into(), 0.90),
            ("ParamMouthOpenY".into(), 0.05),
        ]));
        mixer.set_lip_sync(LipSyncInput {
            active: true,
            mouth_open: 0.78,
            vowel: None,
            vowels: Some([0.85, 0.05, 0.0, 0.1, 0.0]),
        });

        let during = mixer.resolve(&RigParams::default(), None, 1.0, false);
        assert!((during.angle_x - 18.0).abs() < 0.01);
        assert!((during.angle_y - (-9.0)).abs() < 0.01);
        assert!((during.eye_l_open - 0.25).abs() < 0.01);
        assert!((during.mouth_open - 0.78).abs() < 0.01);
        assert!(during.vowel_a > 0.80);

        mixer.set_lip_sync(LipSyncInput::default());
        let after = mixer.resolve(&RigParams::default(), None, 1.1, false);
        assert!((after.mouth_open - 0.05).abs() < 0.01);
        assert!(after.vowel_a < 0.01);
    }
}
