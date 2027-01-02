use eframe::egui::{self, Color32, CornerRadius, Margin, RichText, Stroke};

use crate::{PathAction, SettingsTab, Stage, i18n::Lang, theme};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum PaletteAction {
    GoHome,
    SwitchStage(Stage),
    OpenLibraryHub,
    OpenExportModal,
    OpenSettings(SettingsTab),
    ChoosePath(PathAction),
    StartAutoSegment,
    Undo,
    Redo,
    FitZoom,
    ToggleLeftPanel,
    ToggleRightPanel,
    ToggleFocusMode,
    ToggleTimelineDrawer,
    ToggleLogDrawer,
    ToggleExpertMode,
    ToggleTheme,
    ToggleLanguage,
    MotionLoadDemo,
    MotionTogglePlay,
    RigResetPose,
    RigToggleAutoShowcase,
}

#[derive(Clone, Copy)]
struct CommandSpec {
    action: PaletteAction,
    cat_zh: &'static str,
    cat_en: &'static str,
    title_zh: &'static str,
    title_en: &'static str,
    shortcut: &'static str,
    keywords: &'static str,
}

const COMMANDS: &[CommandSpec] = &[
    CommandSpec {
        action: PaletteAction::ChoosePath(PathAction::Image),
        cat_zh: "文件",
        cat_en: "File",
        title_zh: "打开立绘图片（PNG / JPG / WebP / SVG）",
        title_en: "Open Portrait Illustration",
        shortcut: "Ctrl+O",
        keywords: "open image portrait png jpg webp svg dakai lihui",
    },
    CommandSpec {
        action: PaletteAction::ChoosePath(PathAction::ImportPsd),
        cat_zh: "文件",
        cat_en: "File",
        title_zh: "导入分层 PSD 文件",
        title_en: "Import Layered PSD",
        shortcut: "",
        keywords: "import psd photoshop layers daoru",
    },
    CommandSpec {
        action: PaletteAction::ChoosePath(PathAction::OpenProject),
        cat_zh: "文件",
        cat_en: "File",
        title_zh: "打开本地项目快照（project.json）",
        title_en: "Open Local Project Snapshot",
        shortcut: "",
        keywords: "open project snapshot json xiangmu",
    },
    CommandSpec {
        action: PaletteAction::ChoosePath(PathAction::SaveProject),
        cat_zh: "文件",
        cat_en: "File",
        title_zh: "另存当前项目快照",
        title_en: "Save Project Snapshot",
        shortcut: "Ctrl+S",
        keywords: "save snapshot baocun",
    },
    CommandSpec {
        action: PaletteAction::OpenExportModal,
        cat_zh: "交付",
        cat_en: "Export",
        title_zh: "打开导出与模型包交付窗口",
        title_en: "Open Export & Delivery Modal",
        shortcut: "Ctrl+E",
        keywords: "export psd layerir rig manifest model pack daochu",
    },
    CommandSpec {
        action: PaletteAction::ChoosePath(PathAction::ImportModelPack),
        cat_zh: "文件",
        cat_en: "File",
        title_zh: "导入外部模型包（.model3.json / .iki / .zip / .zip.001 分卷）",
        title_en: "Import External Model Pack or Split ZIP (.zip.001)",
        shortcut: "",
        keywords: "import model3 iki zip zip.001 split archive live2d moxing fenjuan 分卷",
    },
    CommandSpec {
        action: PaletteAction::StartAutoSegment,
        cat_zh: "创作",
        cat_en: "Create",
        title_zh: "拆分部件（自动识别并拆分角色部件）",
        title_en: "Split Character Parts",
        shortcut: "",
        keywords: "segment auto 52 split parts chaifen bujian fenceng",
    },
    CommandSpec {
        action: PaletteAction::SwitchStage(Stage::Create),
        cat_zh: "模式",
        cat_en: "Mode",
        title_zh: "切换到「1 创作角色 / 2 拆分部件」",
        title_en: "Switch to 1 Create & Split Parts",
        shortcut: "Ctrl+1",
        keywords: "stage mode create layers split 1 chuangzuo fenceng chaifen",
    },
    CommandSpec {
        action: PaletteAction::SwitchStage(Stage::Rig),
        cat_zh: "模式",
        cat_en: "Mode",
        title_zh: "切换到「2 绑定与网格」",
        title_en: "Switch to 2 Rig & Mesh",
        shortcut: "Ctrl+2",
        keywords: "stage mode rig mesh deformer 9dir 2 bangding wangge",
    },
    CommandSpec {
        action: PaletteAction::SwitchStage(Stage::Motion),
        cat_zh: "模式",
        cat_en: "Mode",
        title_zh: "切换到「3 动画与曲线」",
        title_en: "Switch to 3 Motion & Curves",
        shortcut: "Ctrl+3",
        keywords: "stage mode motion timeline curve keyframe 3 donghua quxian",
    },
    CommandSpec {
        action: PaletteAction::SwitchStage(Stage::FaceCapture),
        cat_zh: "模式",
        cat_en: "Mode",
        title_zh: "切换到「4 实时面捕」",
        title_en: "Switch to 4 Face Capture",
        shortcut: "Ctrl+4",
        keywords: "stage mode face capture camera webcam track 4 mianbu",
    },
    CommandSpec {
        action: PaletteAction::SwitchStage(Stage::Pet),
        cat_zh: "模式",
        cat_en: "Mode",
        title_zh: "切换到「5 桌宠中心」",
        title_en: "Switch to 5 Pet Center",
        shortcut: "Ctrl+5",
        keywords: "stage mode pet voice tts clone chat 5 zhuochong yuyin",
    },
    CommandSpec {
        action: PaletteAction::SwitchStage(Stage::Preview),
        cat_zh: "模式",
        cat_en: "Mode",
        title_zh: "切换到「6 预览」",
        title_en: "Switch to 6 Preview",
        shortcut: "Ctrl+6",
        keywords: "stage preview 6 yulan",
    },
    CommandSpec {
        action: PaletteAction::GoHome,
        cat_zh: "导航",
        cat_en: "Navigate",
        title_zh: "返回启动首页",
        title_en: "Return to Home Screen",
        shortcut: "",
        keywords: "home start shouye",
    },
    CommandSpec {
        action: PaletteAction::OpenLibraryHub,
        cat_zh: "导航",
        cat_en: "Navigate",
        title_zh: "打开作品 / 角色 / 回收站中心",
        title_en: "Open Works, Characters & Trash Hub",
        shortcut: "",
        keywords: "library works characters trash zuopin juese huishouzhan",
    },
    CommandSpec {
        action: PaletteAction::ToggleFocusMode,
        cat_zh: "视图",
        cat_en: "View",
        title_zh: "切换画布专注模式（隐藏 / 恢复左右栏）",
        title_en: "Toggle Canvas Focus Mode (Hide / Show Panels)",
        shortcut: "Ctrl+\\",
        keywords: "focus zen hide panels canvas full zhuanzhu quanping",
    },
    CommandSpec {
        action: PaletteAction::ToggleLeftPanel,
        cat_zh: "视图",
        cat_en: "View",
        title_zh: "折叠 / 展开左侧面板",
        title_en: "Toggle Left Sidebar Panel",
        shortcut: "Ctrl+[",
        keywords: "left panel sidebar toggle zuolan zhedie",
    },
    CommandSpec {
        action: PaletteAction::ToggleRightPanel,
        cat_zh: "视图",
        cat_en: "View",
        title_zh: "折叠 / 展开右侧检查器",
        title_en: "Toggle Right Inspector Panel",
        shortcut: "Ctrl+]",
        keywords: "right panel inspector toggle youlan zhedie",
    },
    CommandSpec {
        action: PaletteAction::ToggleExpertMode,
        cat_zh: "视图",
        cat_en: "View",
        title_zh: "切换「基础模式 / 专家模式」（展开高级参数）",
        title_en: "Toggle Basic / Expert Mode",
        shortcut: "",
        keywords: "expert basic pro advanced mode zhuanjia jichu",
    },
    CommandSpec {
        action: PaletteAction::ToggleTimelineDrawer,
        cat_zh: "视图",
        cat_en: "View",
        title_zh: "展开 / 收起底部动画时间轴抽屉",
        title_en: "Toggle Bottom Timeline Drawer",
        shortcut: "",
        keywords: "timeline drawer animation shijianzhou",
    },
    CommandSpec {
        action: PaletteAction::ToggleLogDrawer,
        cat_zh: "视图",
        cat_en: "View",
        title_zh: "展开 / 收起本地运行日志抽屉",
        title_en: "Toggle Event Log Drawer",
        shortcut: "",
        keywords: "log console drawer rizhi",
    },
    CommandSpec {
        action: PaletteAction::FitZoom,
        cat_zh: "视图",
        cat_en: "View",
        title_zh: "画布缩放到适应窗口（100%）",
        title_en: "Fit Canvas Zoom (100%)",
        shortcut: "Ctrl+0",
        keywords: "zoom fit reset 100 suofang shiying",
    },
    CommandSpec {
        action: PaletteAction::Undo,
        cat_zh: "编辑",
        cat_en: "Edit",
        title_zh: "撤销当前工作区操作",
        title_en: "Undo in Active Workspace",
        shortcut: "Ctrl+Z",
        keywords: "undo chexiao",
    },
    CommandSpec {
        action: PaletteAction::Redo,
        cat_zh: "编辑",
        cat_en: "Edit",
        title_zh: "重做当前工作区操作",
        title_en: "Redo in Active Workspace",
        shortcut: "Ctrl+Y",
        keywords: "redo chongzuo",
    },
    CommandSpec {
        action: PaletteAction::RigResetPose,
        cat_zh: "绑定",
        cat_en: "Rig",
        title_zh: "2.5D 角色姿态与物理回正",
        title_en: "Reset 2.5D Pose & Physics",
        shortcut: "",
        keywords: "rig reset pose center huizheng zitai",
    },
    CommandSpec {
        action: PaletteAction::RigToggleAutoShowcase,
        cat_zh: "绑定",
        cat_en: "Rig",
        title_zh: "切换 2.5D 自动 9 方向巡演",
        title_en: "Toggle 9-Direction Auto Showcase",
        shortcut: "",
        keywords: "rig showcase auto turn 9dir xunyan",
    },
    CommandSpec {
        action: PaletteAction::MotionLoadDemo,
        cat_zh: "动画",
        cat_en: "Motion",
        title_zh: "载入示范动作曲线并进入动画模式",
        title_en: "Load Demo Motion & Open Motion Mode",
        shortcut: "",
        keywords: "motion demo sample curve shifan donghua",
    },
    CommandSpec {
        action: PaletteAction::MotionTogglePlay,
        cat_zh: "动画",
        cat_en: "Motion",
        title_zh: "播放 / 暂停动作时间轴",
        title_en: "Play / Pause Motion Timeline",
        shortcut: "Space",
        keywords: "play pause motion space bofang zanting",
    },
    CommandSpec {
        action: PaletteAction::ToggleTheme,
        cat_zh: "偏好",
        cat_en: "Prefs",
        title_zh: "切换深色 / 浅色工作台主题",
        title_en: "Toggle Dark / Light Theme",
        shortcut: "",
        keywords: "theme dark light zhuti shense qianse",
    },
    CommandSpec {
        action: PaletteAction::ToggleLanguage,
        cat_zh: "偏好",
        cat_en: "Prefs",
        title_zh: "切换界面语言（中文 / English）",
        title_en: "Switch UI Language (ZH / EN)",
        shortcut: "",
        keywords: "language zh en i18n yuyan",
    },
    CommandSpec {
        action: PaletteAction::OpenSettings(SettingsTab::Engine),
        cat_zh: "设置",
        cat_en: "Settings",
        title_zh: "打开设置 · 引擎与密钥",
        title_en: "Open Settings · Engines & Keys",
        shortcut: "Ctrl+,",
        keywords: "settings engine api key shezhi yinqing",
    },
    CommandSpec {
        action: PaletteAction::OpenSettings(SettingsTab::Diagnostics),
        cat_zh: "设置",
        cat_en: "Settings",
        title_zh: "打开设置 · 系统体检与诊断",
        title_en: "Open Settings · System Diagnostics",
        shortcut: "",
        keywords: "diagnostics health check tijian zhenduan",
    },
    CommandSpec {
        action: PaletteAction::OpenSettings(SettingsTab::Compliance),
        cat_zh: "设置",
        cat_en: "Settings",
        title_zh: "打开设置 · 合规与本地隐私授权",
        title_en: "Open Settings · Compliance & Privacy",
        shortcut: "",
        keywords: "compliance privacy consent license hegui yinsi",
    },
    CommandSpec {
        action: PaletteAction::OpenSettings(SettingsTab::Help),
        cat_zh: "设置",
        cat_en: "Settings",
        title_zh: "打开帮助中心与完整快捷键表",
        title_en: "Open Help & Keyboard Shortcuts",
        shortcut: "",
        keywords: "help shortcuts guide bangzhu kuaijiejian",
    },
];

#[derive(Default)]
pub(crate) struct CommandPalette {
    pub open: bool,
    query: String,
    selected: usize,
    just_opened: bool,
    recent: Vec<PaletteAction>,
}

impl CommandPalette {
    pub fn toggle(&mut self) {
        if self.open {
            self.close();
        } else {
            self.open();
        }
    }

    pub fn open(&mut self) {
        self.open = true;
        self.query.clear();
        self.selected = 0;
        self.just_opened = true;
    }

    pub fn close(&mut self) {
        self.open = false;
        self.just_opened = false;
    }

    pub fn record_recent(&mut self, action: PaletteAction) {
        self.recent.retain(|a| *a != action);
        self.recent.insert(0, action);
        if self.recent.len() > 6 {
            self.recent.truncate(6);
        }
    }

    fn filtered_indices(&self) -> Vec<usize> {
        let q = self.query.trim().to_lowercase();
        if q.is_empty() {
            let mut ordered: Vec<usize> = Vec::with_capacity(COMMANDS.len());
            for &recent_act in &self.recent {
                if let Some(idx) = COMMANDS.iter().position(|c| c.action == recent_act) {
                    ordered.push(idx);
                }
            }
            for idx in 0..COMMANDS.len() {
                if !ordered.contains(&idx) {
                    ordered.push(idx);
                }
            }
            return ordered;
        }
        let mut scored: Vec<(i32, usize)> = COMMANDS
            .iter()
            .enumerate()
            .filter_map(|(idx, cmd)| {
                let hay = format!(
                    "{} {} {} {} {} {}",
                    cmd.cat_zh, cmd.cat_en, cmd.title_zh, cmd.title_en, cmd.shortcut, cmd.keywords
                )
                .to_lowercase();
                let mut score = score_match(&q, &hay)?;
                if self.recent.contains(&cmd.action) {
                    score += 8;
                }
                Some((score, idx))
            })
            .collect();
        scored.sort_by(|a, b| b.0.cmp(&a.0).then_with(|| a.1.cmp(&b.1)));
        scored.into_iter().map(|(_, idx)| idx).collect()
    }

    pub fn show(&mut self, ctx: &egui::Context, lang: Lang) -> Option<PaletteAction> {
        if !self.open {
            return None;
        }
        theme::draw_modal_scrim(ctx);

        let matches = self.filtered_indices();
        if matches.is_empty() {
            self.selected = 0;
        } else if self.selected >= matches.len() {
            self.selected = matches.len() - 1;
        }

        let (esc, down, up, enter) = ctx.input(|i| {
            (
                i.key_pressed(egui::Key::Escape),
                i.key_pressed(egui::Key::ArrowDown),
                i.key_pressed(egui::Key::ArrowUp),
                i.key_pressed(egui::Key::Enter),
            )
        });
        if esc {
            self.close();
            return None;
        }
        if !matches.is_empty() {
            if down {
                self.selected = (self.selected + 1) % matches.len();
            } else if up {
                self.selected = if self.selected == 0 {
                    matches.len() - 1
                } else {
                    self.selected - 1
                };
            }
        }

        let mut chosen: Option<PaletteAction> = None;
        if enter && let Some(&cmd_idx) = matches.get(self.selected) {
            chosen = Some(COMMANDS[cmd_idx].action);
        }

        let mut keep_open = self.open;
        let query_id = egui::Id::new("command-palette-search");

        egui::Window::new(lang.pick("快捷命令面板", "Command Palette"))
            .open(&mut keep_open)
            .collapsible(false)
            .resizable(false)
            .frame(theme::modal_window_frame())
            .anchor(egui::Align2::CENTER_TOP, [0.0, 72.0])
            .fixed_size([560.0, 420.0])
            .show(ctx, |ui| {
                let edit = ui.add(
                    egui::TextEdit::singleline(&mut self.query)
                        .id(query_id)
                        .hint_text(lang.pick(
                            "输入功能名称、模式、导出或快捷键搜索（↑↓ 选择 · Enter 执行 · Esc 关闭）…",
                            "Search commands, modes, export, or shortcuts (↑↓ select · Enter run · Esc close)…",
                        ))
                        .desired_width(f32::INFINITY),
                );
                if self.just_opened {
                    edit.request_focus();
                    self.just_opened = false;
                }
                if edit.changed() {
                    self.selected = 0;
                }
                ui.add_space(6.0);

                if matches.is_empty() {
                    ui.add_space(28.0);
                    ui.vertical_centered(|ui| {
                        ui.label(
                            RichText::new(lang.pick(
                                "未找到匹配的命令，试试输入「导出」「绑定」「桌宠」或「专注」",
                                "No matching commands. Try 'export', 'rig', 'pet', or 'focus'.",
                            ))
                            .size(12.0)
                            .color(theme::text_muted()),
                        );
                    });
                } else {
                    let show_recent_hint = self.query.trim().is_empty() && !self.recent.is_empty();
                    egui::ScrollArea::vertical()
                        .max_height(336.0)
                        .show(ui, |ui| {
                            ui.spacing_mut().item_spacing.y = 3.0;
                            for (row_idx, &cmd_idx) in matches.iter().enumerate() {
                                let cmd = &COMMANDS[cmd_idx];
                                let is_sel = row_idx == self.selected;
                                let is_recent = show_recent_hint && self.recent.contains(&cmd.action);
                                let row_bg = if is_sel {
                                    theme::accent_lavender_bg()
                                } else {
                                    Color32::TRANSPARENT
                                };
                                let row_stroke = if is_sel {
                                    Stroke::new(1.0_f32, theme::accent_lavender())
                                } else {
                                    Stroke::NONE
                                };
                                let resp = egui::Frame::new()
                                    .fill(row_bg)
                                    .stroke(row_stroke)
                                    .corner_radius(CornerRadius::same(6))
                                    .inner_margin(Margin::symmetric(8, 5))
                                    .show(ui, |ui| {
                                        ui.set_width(ui.available_width());
                                        ui.horizontal(|ui| {
                                            theme::badge(
                                                ui,
                                                lang.pick(cmd.cat_zh, cmd.cat_en),
                                                theme::accent_lavender(),
                                                theme::accent_lavender_bg(),
                                            );
                                            if is_recent {
                                                theme::badge(
                                                    ui,
                                                    lang.pick("最近", "Recent"),
                                                    theme::accent_cyan(),
                                                    theme::bg_elevated(),
                                                );
                                            }
                                            ui.label(
                                                RichText::new(lang.pick(cmd.title_zh, cmd.title_en))
                                                    .size(12.5)
                                                    .color(theme::text_primary()),
                                            );
                                            if !cmd.shortcut.is_empty() {
                                                ui.with_layout(
                                                    egui::Layout::right_to_left(egui::Align::Center),
                                                    |ui| {
                                                        theme::badge(
                                                            ui,
                                                            cmd.shortcut,
                                                            theme::text_secondary(),
                                                            theme::bg_elevated(),
                                                        );
                                                    },
                                                );
                                            }
                                        });
                                    })
                                    .response
                                    .interact(egui::Sense::click());
                                if resp.hovered() {
                                    self.selected = row_idx;
                                }
                                if resp.clicked() {
                                    chosen = Some(cmd.action);
                                }
                            }
                        });
                }

                ui.add_space(4.0);
                ui.separator();
                ui.horizontal(|ui| {
                    ui.label(
                        RichText::new(lang.pick(
                            "提示：随时按 Ctrl+K 呼出，支持中英文及拼音首词搜索",
                            "Tip: Press Ctrl+K anytime to jump to any mode, file action, or view toggle",
                        ))
                        .size(10.5)
                        .color(theme::text_muted()),
                    );
                });
            });

        if let Some(act) = chosen {
            self.record_recent(act);
            self.close();
            return Some(act);
        }
        if !keep_open {
            self.close();
        }
        None
    }
}

/// Scores how well `query` matches `haystack` (space-separated tokens, substring or subsequence).
pub(crate) fn score_match(query: &str, haystack: &str) -> Option<i32> {
    let mut total = 0_i32;
    for token in query.split_whitespace() {
        if let Some(pos) = haystack.find(token) {
            total += 100 - (pos.min(60) as i32);
        } else if is_subsequence(token, haystack) {
            total += 35;
        } else {
            return None;
        }
    }
    Some(total)
}

fn is_subsequence(needle: &str, haystack: &str) -> bool {
    let mut hay = haystack.chars();
    for nc in needle.chars() {
        let mut found = false;
        for hc in hay.by_ref() {
            if hc == nc {
                found = true;
                break;
            }
        }
        if !found {
            return false;
        }
    }
    true
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn filters_chinese_and_english_queries() {
        let mut pal = CommandPalette::default();
        pal.query = "导出".into();
        let res = pal.filtered_indices();
        assert!(!res.is_empty());
        assert_eq!(COMMANDS[res[0]].action, PaletteAction::OpenExportModal);

        pal.query = "focus".into();
        let res2 = pal.filtered_indices();
        assert!(res2.iter().any(|&i| COMMANDS[i].action == PaletteAction::ToggleFocusMode));
    }

    #[test]
    fn finds_split_zip_model_import_in_both_languages() {
        let mut pal = CommandPalette::default();
        for query in ["分卷", ".zip.001", "split zip", "fenjuan"] {
            pal.query = query.into();
            assert!(
                pal.filtered_indices().iter().any(|&i| {
                    COMMANDS[i].action == PaletteAction::ChoosePath(PathAction::ImportModelPack)
                }),
                "{query}"
            );
        }
    }

    #[test]
    fn recent_commands_rank_first_when_query_empty() {
        let mut pal = CommandPalette::default();
        pal.record_recent(PaletteAction::ToggleTheme);
        pal.record_recent(PaletteAction::MotionLoadDemo);
        let res = pal.filtered_indices();
        assert_eq!(COMMANDS[res[0]].action, PaletteAction::MotionLoadDemo);
        assert_eq!(COMMANDS[res[1]].action, PaletteAction::ToggleTheme);
    }

    #[test]
    fn multi_token_and_subsequence_scoring_works() {
        assert!(score_match("psd import", "import layered psd").is_some());
        assert!(score_match("exm", "export model").is_some());
        assert!(score_match("nonexistentxyz", "export model").is_none());
    }
}
