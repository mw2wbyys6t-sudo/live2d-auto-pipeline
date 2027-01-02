use serde::{Deserialize, Serialize};
use std::{
    fs,
    path::{Path, PathBuf},
    sync::Arc,
};

use crate::{
    Stage,
    inference::{self, Segmentation},
};

type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;

#[derive(Clone,Serialize,Deserialize)]
pub struct Identity{
    pub name:String,
    #[serde(default)]pub description:String,
}
#[derive(Serialize, Deserialize)]
pub struct Settings {
    #[serde(default,skip_serializing_if="Option::is_none")]
    pub identity:Option<Identity>,
    pub stage: Stage,
    pub selected_layer: Option<usize>,
    pub show_source: bool,
    pub zoom: f32,
    pub checkerboard: bool,
    pub model_manifest: Option<PathBuf>,
    #[serde(default)]
    pub runtime_model:Option<PathBuf>,
    #[serde(skip)]
    pub motion:Option<serde_json::Value>,
    #[serde(default)]
    pub bindings:crate::live_preview::Bindings,
}

#[derive(Serialize, Deserialize)]
struct Snapshot {
    version: u32,
    source: bool,
    #[serde(default)]
    source_svg: bool,
    layers: Option<PathBuf>,
    settings: Settings,
}

pub struct Project {
    pub source: Option<PathBuf>,
    pub layers: Option<Segmentation>,
    pub settings: Settings,
}

pub fn save(
    parent: &Path,
    source: Option<&Path>,
    layers: Option<Arc<Segmentation>>,
    settings: Settings,
) -> Result<PathBuf> {
    save_inner(parent,source,layers,settings,false)
}

pub fn export_portable(parent:&Path,source:Option<&Path>,layers:Option<Arc<Segmentation>>,settings:Settings)->Result<PathBuf>{
    save_inner(parent,source,layers,settings,true)
}

fn save_inner(parent:&Path,source:Option<&Path>,layers:Option<Arc<Segmentation>>,mut settings:Settings,portable:bool)->Result<PathBuf>{
    if source.is_none() && layers.is_none() && settings.identity.is_none() && settings.motion.is_none() {
        return Err("请先打开作品或图层".into());
    }
    let dir = tempfile::Builder::new()
        .prefix("pygmalion-project-")
        .tempdir_in(parent)?;
    if portable{
        settings.model_manifest=None;
        if let Some(file)=settings.runtime_model.take(){
            settings.runtime_model=Some(crate::characters::models::ingest(&file,dir.path())?);
        }
    }
    let mut source_svg=false;
    if let Some(source) = source {
        let prepared=if inference::vector::is_svg(source){Some(inference::vector::prepare(source)?)}else{None};
        let pixels=if let Some(art)=&prepared{
            image::load_from_memory_with_format(&art.png,image::ImageFormat::Png)?.into_rgba8()
        }else{inference::open_image(source)?.into_rgba8()};
        if layers.is_none() && !pixels.pixels().any(|p|p[3]>0) {
            return Err("图片完全透明，请选择一张有人物的图片".into());
        }
        if let Some(art)=prepared {
            fs::write(dir.path().join("source.svg"),&art.svg)?;
            fs::write(dir.path().join("source.png"),&art.png)?;
            source_svg=true;
        } else {
            pixels.save(dir.path().join("source.png"))?;
        }
    }
    let layers = layers
        .map(|layers| {
            let folder = layers.export(dir.path())?;
            let name = folder.file_name().ok_or("图层目录无效")?;
            Ok::<_, Box<dyn std::error::Error>>(PathBuf::from(name).join("layers.json"))
        })
        .transpose()?;
    if let Some(doc)=&settings.motion {
        let payload=serde_json::to_vec(doc)?;
        if payload.len()>32*1024*1024{return Err("动作文档超过 32 MiB，未更新项目".into());}
        fs::write(dir.path().join("timeline.motion3.json"),payload)?;
    }
    let snapshot = Snapshot {
        // Existing v1 snapshots stay readable in older editors. Blank and
        // model-only snapshots use v2; no transparent stand-in is invented.
        version: if source.is_none()&&layers.is_none(){2}else{1},
        source: source.is_some(),
        source_svg,
        layers,
        settings,
    };
    serde_json::to_writer_pretty(
        fs::File::create(dir.path().join("project.json"))?,
        &snapshot,
    )?;
    Ok(dir.keep().join("project.json"))
}

pub fn open(path: &Path) -> Result<Project> {
    let path = path.canonicalize()?;
    let root = path.parent().ok_or("项目目录无效")?;
    if path.metadata()?.len() > 1024 * 1024 {
        return Err("项目清单超过 1 MiB".into());
    }
    let mut data: Snapshot = serde_json::from_reader(fs::File::open(&path)?)?;
    if !data.settings.bindings.valid(){return Err("项目中的变形数据超出范围".into());}
    if !matches!(data.version,1|2) {
        return Err("不支持的项目版本".into());
    }
    let inside = |relative: &Path| -> Result<PathBuf> {
        if !relative
            .components()
            .all(|part| matches!(part, std::path::Component::Normal(_)))
        {
            return Err("项目素材路径无效".into());
        }
        let file = root.join(relative).canonicalize()?;
        if !file.starts_with(root) {
            return Err("项目素材位于项目目录之外".into());
        }
        Ok(file)
    };
    let timeline=Path::new("timeline.motion3.json");
    if root.join(timeline).is_file(){
        let file=inside(timeline)?;
        if file.metadata()?.len()>32*1024*1024{return Err("动作文件超过 32 MiB".into());}
        data.settings.motion=Some(serde_json::from_reader(fs::File::open(file)?)?);
    }
    let source = data
        .source
        .then(|| inside(Path::new(if data.source_svg{"source.svg"}else{"source.png"})))
        .transpose()?;
    let layers = data
        .layers
        .as_deref()
        .map(|path| inside(path).and_then(|file| Segmentation::reopen(&file)))
        .transpose()?;
    if let Some(id)=&data.settings.identity&&(!crate::characters::valid_identity(&id.name)||id.description.chars().count()>2000){
        return Err("项目中的角色资料无效".into())
    }
    if let Some(file)=data.settings.runtime_model.as_deref()&&file.is_relative(){
        if !file.to_string_lossy().ends_with(".model3.json"){return Err("关联的模型格式无效".into())}
        data.settings.runtime_model=Some(inside(file)?);
    }
    if source.is_none() && layers.is_none() && (data.version==1 ||
        (data.settings.identity.is_none()&&data.settings.motion.is_none())) {
        return Err("项目没有可恢复的素材".into());
    }
    Ok(Project {
        source,
        layers,
        settings: data.settings,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn blank_settings()->Settings{
        Settings{identity:Some(Identity{name:"拾光".into(),description:"空白工程".into()}),
            stage:Stage::Create,selected_layer:None,show_source:true,zoom:1.,checkerboard:true,
            model_manifest:None,runtime_model:None,motion:None,bindings:Default::default()}
    }
    /// One opt-in local integration pass. Requires the installed Python runtime.
    /// PYGMALION_VECTOR_OUTPUT is a fresh directory for the editable result.
    #[test]
    #[ignore = "requires the packaged offline runtime and an explicit evidence directory"]
    fn vector_portrait_round_trip() -> Result<()> {
        use crate::inference::{local::Request, vector};
        let root = PathBuf::from(std::env::var_os("PYGMALION_VECTOR_OUTPUT").ok_or("output required")?);
        fs::create_dir(&root)?;
        let example=PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../docs/assets/demos/atelier-courier.svg");
        let snapshot=save(&root,Some(&example),None,blank_settings())?;
        let art=open(&snapshot)?.source.ok_or("no source")?;
        assert!(vector::is_svg(&art));
        let image=inference::open_image(&art)?.into_rgba8();
        assert_eq!(image.dimensions(),(512,768));
        let tools=crate::runtime_tools::Tools::default();
        let (mut doc,manifest)=Segmentation::segment_52_python(
            &art,tools.python_executable(),&tools.repo_root(),None)?;
        fs::write(root.join("split.json"),serde_json::to_vec_pretty(&manifest)?)?;
        assert_eq!(doc.image.dimensions(),image.dimensions());
        let scan=doc.foreground.as_ref().and_then(|v|v.scan()).ok_or("missing scan")?;
        println!("scan = {scan}");
        assert_eq!(scan["source"],"svg");
        assert!(scan["svg"]["scanned"].as_u64().unwrap_or(0)>5);
        assert!(scan["paths"]["vertices"].as_u64().unwrap_or(0)>5);
        assert!(scan["restored_px"].as_object().is_some_and(|counts|!counts.is_empty()));
        assert!(doc.layers.len()>=10);
        let composite=doc.composite();
        composite.save(root.join("composite.png"))?;
        let exported=doc.export(&root)?;
        vector::trace_export(&exported)?;
        let map=exported.join("review/contours.svg");
        assert!(map.metadata()?.len()>512);
        fs::copy(&map,root.join("contours.svg"))?;
        let face=doc.layers.iter().position(|l|l.name=="face").ok_or("missing face")?;
        let fill=doc.local_candidate(face,Request::Extend{radius:6})?;
        assert!(fill.changed>0);
        fill.preview.save(root.join("face-support.png"))?;
        doc.layers.splice(face..=face,fill.layers);
        assert!(doc.composite()==composite);
        let name="clothes_top";
        let coat=doc.layers.iter().position(|l|l.name==name).ok_or("missing coat")?;
        let paint=doc.layer_image(coat);
        // Use the belt buckle interior, not a one-pixel antialiased edge.
        let (x,y)=(256,399);
        assert!(paint[(x,y)][3]>220);
        let split=doc.local_candidate(coat,Request::Separate{seed:[x,y],tolerance:28})?;
        assert!(split.changed>=16);
        split.preview.save(root.join("coat-region.png"))?;
        doc.layers.splice(coat..=coat,split.layers);
        assert!(doc.composite()==composite);
        let count=doc.layers.len();
        let project=export_portable(&root,Some(&art),Some(Arc::new(doc)),blank_settings())?;
        let reopened=open(&project)?;
        assert!(vector::is_svg(reopened.source.as_ref().ok_or("no saved svg")?));
        let saved=reopened.layers.ok_or("no layers")?;
        assert_eq!(saved.layers.len(),count);
        assert!(saved.composite()==composite);
        assert!(saved.foreground.as_ref().and_then(|v|v.scan()).is_some());
        let psd=crate::psd::export(&saved,&root)?;
        let back=Segmentation::import_psd(&psd)?;
        assert_eq!(back.layers.len(),count);
        println!("layers={} extended={} split={} saved={} psd={}",count-1,fill.changed,split.changed,project.display(),psd.display());
        Ok(())
    }

    #[test]
    fn blank_identity_is_portable_without_inventing_a_picture()->Result<()>{
        let parent=tempfile::tempdir()?;
        let file=export_portable(parent.path(),None,None,blank_settings())?;
        let doc=open(&file)?;
        assert!(doc.source.is_none()&&doc.layers.is_none());
        assert_eq!(doc.settings.identity.unwrap().name,"拾光");
        let source=parent.path().join("alpha.png");
        image::RgbaImage::new(20,20).save(&source)?;
        assert!(export_portable(parent.path(),Some(&source),None,blank_settings()).is_err());
        assert!(open(&file).is_ok());
        Ok(())
    }
    #[test]
    fn exported_runtime_is_relative_moves_with_document_and_cannot_escape()->Result<()>{
        let input=tempfile::tempdir()?;
        let output=tempfile::tempdir()?;
        // File reference fixture only. Actual Core loading is a separate runtime check.
        let mut mock=vec![0;128];mock[..4].copy_from_slice(b"MOC3");
        fs::write(input.path().join("actor.moc3"),mock)?;
        image::RgbaImage::new(5,5).save(input.path().join("atlas.png"))?;
        let model=input.path().join("actor.model3.json");
        fs::write(&model,serde_json::to_vec(&serde_json::json!({"FileReferences":{"Moc":"actor.moc3","Textures":["atlas.png"]}}))?)?;
        let mut settings=blank_settings();settings.runtime_model=Some(model);
        settings.model_manifest=Some(input.path().join("local.json"));
        let original=export_portable(input.path(),None,None,settings)?;
        let copy=output.path().join("另存的工程");
        fs::rename(original.parent().unwrap(),&copy)?;
        input.close()?;
        let file=copy.join("project.json");
        let restored=open(&file)?;
        assert!(restored.settings.model_manifest.is_none());
        let runtime=restored.settings.runtime_model.unwrap();
        assert!(runtime.starts_with(copy.canonicalize()?));
        assert!(runtime.with_file_name("actor.moc3").is_file());
        assert!(runtime.with_file_name("atlas.png").is_file());
        let mut meta:serde_json::Value=serde_json::from_slice(&fs::read(&file)?)?;
        fs::write(output.path().join("private.model3.json"),"{}")?;
        meta["settings"]["runtime_model"]=serde_json::json!("../private.model3.json");
        fs::write(&file,serde_json::to_vec(&meta)?)?;
        assert!(open(&file).is_err());
        Ok(())
    }

    #[test]
    fn saves_and_reopens_self_contained_project() -> Result<()> {
        let input = tempfile::tempdir()?;
        let output = tempfile::tempdir()?;
        let source = input.path().join("a.png");
        let image = image::RgbaImage::from_pixel(2, 2, image::Rgba([44, 55, 66, 255]));
        image.save(&source)?;
        let mut layers = Segmentation::import_png_folder(input.path())?;
        layers.layers[0].opacity = 77;
        let saved = save(
            output.path(),
            Some(&source),
            Some(Arc::new(layers)),
            Settings {
                identity:None,
                stage: Stage::Layers,
                selected_layer: Some(0),
                show_source: false,
                zoom: 2.0,
                checkerboard: false,
                model_manifest: None,runtime_model:None,motion:Some(serde_json::json!({"Curves":[]})),bindings:Default::default(),
            },
        )?;
        input.close()?;
        let restored = open(&saved)?;
        assert_eq!(
            inference::open_image(&restored.source.unwrap())?.into_rgba8(),
            image
        );
        let layers = restored.layers.unwrap();
        assert_eq!(layers.layer_image(0), image);
        assert_eq!(layers.layers[0].opacity, 77);
        assert_eq!(restored.settings.selected_layer, Some(0));
        assert_eq!(restored.settings.zoom, 2.0);
        Ok(())
    }
}


type Rev=(u64,u64);
type Completion=std::sync::mpsc::Receiver<std::result::Result<(Rev,PathBuf),String>>;
#[derive(Default)]
pub(crate) struct Recovery {
    pub path:Option<PathBuf>,
    pub notice:String,
    pending:Option<Completion>,
    pub saved:Option<Rev>,
    pub manual:Option<Rev>,
    pub motion_rev:u64,
    due:Option<(Rev,f64)>,
    last_attempt:f64,
    checked:bool,
    // Only rotate private drafts created by this process, never user projects.
    owned:std::collections::VecDeque<PathBuf>,
}

fn recovery_dir()->Option<PathBuf>{
    crate::workspace_store::WorkspaceLayout::default_root().map(|p|p.join("cache").join("recovery"))
}

fn read_pointer(dir:&Path)->Option<PathBuf>{
    let name:String=crate::workspace_store::read_json(&dir.join("latest.json")).ok()?;
    if !name.starts_with("draft-")||!name.chars().all(|c|c.is_ascii_alphanumeric()||c=='-'){return None;}
    let path=dir.join(name).join("project.json");
    if path.is_file()&&path.canonicalize().ok()?.starts_with(dir.canonicalize().ok()?){Some(path)}else{None}
}

fn store_draft(root:&Path,src:Option<&Path>,layers:Option<Arc<Segmentation>>,settings:Settings)->Result<PathBuf>{
    fs::create_dir_all(root)?;
    let temp=tempfile::Builder::new().prefix("draft-").tempdir_in(root)?;
    let path=save(temp.path(),src,layers,settings)?;
    let folder=path.parent().ok_or("恢复目录无效")?;
    for f in fs::read_dir(folder)?{
        let item=f?;
        fs::rename(item.path(),temp.path().join(item.file_name()))?;
    }
    fs::remove_dir(folder)?;
    let name=temp.path().file_name().ok_or("无恢复文件")?.to_string_lossy().into_owned();
    let dest=temp.keep();
    crate::workspace_store::write_json_atomic(&root.join("latest.json"),&name)?;
    Ok(dest.join("project.json"))
}

impl crate::Studio {
    pub(crate) fn snapshot_settings(&self)->Settings{
        let runtime=PathBuf::from(&self.tools.model);
        let linked=runtime.to_string_lossy().ends_with(".model3.json")&&runtime.is_file()
            &&self.pipeline.delivery_ready()&&self.pipeline.active_model3_json.as_deref()==Some(runtime.as_path());
        let linked=linked || self.characters.active().is_some_and(|c|c.model.is_some()) && self.pipeline.last_build.is_none()
            &&runtime.to_string_lossy().ends_with(".model3.json") && runtime.is_file();
        let identity=self.characters.active().map(|c|Identity{name:c.name.clone(),description:c.description.clone()});
        Settings{identity,stage:self.stage,selected_layer:self.selected_layer,show_source:self.show_source,
            zoom:self.zoom,checkerboard:self.checkerboard,model_manifest:self.manifest.clone(),
            runtime_model:linked.then_some(runtime),motion:self.motion.snapshot(),bindings:self.live_preview.bindings.clone()}
    }
    pub(crate) fn edit_revision(&self)->Rev{(self.pipeline.layer_revision,self.motion.revision())}
    pub(crate) fn draft_tick(&mut self,ctx:&eframe::egui::Context){
        if !self.recovery.checked{
            self.recovery.checked=true;
            self.recovery.path=recovery_dir().and_then(|d|read_pointer(&d));
        }
        let rev=self.edit_revision();
        if self.recovery.motion_rev!=rev.1 {
            self.recovery.motion_rev=rev.1;
            if self.motion.has_document()&&(self.image.is_some()||self.segmentation.is_some()){self.has_unsaved_edits=true;}
        }
        if let Some(rx)=&self.recovery.pending{
            let result=match rx.try_recv(){
                Ok(v)=>v,Err(std::sync::mpsc::TryRecvError::Empty)=>return,
                Err(_)=>Err("恢复副本未写完，原工程仍保留".into()),
            };
            self.recovery.pending=None;
            match result {
                Ok((v,path))=>{
                    self.recovery.owned.push_back(path.clone());
                    if self.recovery.owned.len()>2 && let Some(old)=self.recovery.owned.pop_front()
                        && let Some(dir)=old.parent() && dir.parent()==recovery_dir().as_deref()
                        && old.file_name().is_some_and(|n|n=="project.json")
                        && dir.file_name().is_some_and(|n|n.to_string_lossy().starts_with("draft-"))
                        && !self.image.as_ref().is_some_and(|p|p.starts_with(dir))
                        && let (Ok(base),Ok(real))=(dir.parent().unwrap_or(dir).canonicalize(),dir.canonicalize())
                        && real.parent()==Some(base.as_path())&&real.file_name()==dir.file_name(){
                            std::thread::spawn(move||{let _=fs::remove_dir_all(real);});
                    }
                    self.recovery.path=Some(path);
                    self.recovery.saved=Some(v);
                    self.recovery.notice="已存本地恢复副本".into();
                }
                Err(e)=>self.recovery.notice=format!("恢复副本写入失败，请另存。{e}"),
            }
        }
        if !self.has_unsaved_edits||self.recovery.saved==Some(rev)||self.job.is_some()||self.pipeline.is_building()||
            (self.image.is_none()&&self.segmentation.is_none()){return;}
        let now=ctx.input(|i|i.time);
        if self.recovery.due.is_none_or(|(v,_)|v!=rev){
            self.recovery.due=Some((rev,now+5.));
        }
        let due=self.recovery.due.map_or(now,|(_,t)|t);
        let next=if self.recovery.last_attempt>0.{due.max(self.recovery.last_attempt+45.)}else{due};
        if now<next {
            ctx.request_repaint_after(std::time::Duration::from_secs_f64((next-now).min(45.)));return;
        }
        let Some(folder)=recovery_dir() else{return;};
        self.recovery.last_attempt=now;
        let (tx,rx)=std::sync::mpsc::channel();
        self.recovery.pending=Some(rx);
        self.recovery.notice="正在保存恢复副本".into();
        let settings=self.snapshot_settings();let layers=self.segmentation.clone();let source=self.image.clone();let cx=ctx.clone();
        std::thread::spawn(move||{
            let result=store_draft(&folder,source.as_deref(),layers,settings).map(|p|(rev,p)).map_err(|e|e.to_string());
            let _=tx.send(result);cx.request_repaint();
        });
    }
}
#[cfg(test)]
mod recovery_tests{
    use super::*;
    #[test]
    fn interrupted_draft_keeps_previous_and_roundtrips_motion()->Result<()>{
        let temp=tempfile::tempdir()?;let root=temp.path();
        let src=root.join("original.png");
        image::RgbaImage::from_pixel(32,24,image::Rgba([16,27,31,255])).save(&src)?;
        let sample=||Settings{identity:None,stage:Stage::Motion,selected_layer:None,show_source:true,zoom:1.,checkerboard:true,model_manifest:None,runtime_model:None,
            motion:Some(crate::motion::performance_document("dance",1.).expect("valid built-in dance")),bindings:Default::default()};
        let path=store_draft(root,Some(&src),None,sample())?;
        assert_eq!(read_pointer(root),Some(path.clone()));
        assert!(store_draft(root,Some(&root.join("absent.png")),None,sample()).is_err());
        assert_eq!(read_pointer(root),Some(path.clone()));
        let project=open(&path)?;
        assert_eq!(project.settings.motion,sample().motion);
        let mut legacy:serde_json::Value=serde_json::from_slice(&fs::read(&path)?)?;
        legacy["settings"].as_object_mut().ok_or("settings")?.remove("runtime_model");
        fs::write(&path,serde_json::to_vec(&legacy)?)?;
        assert!(open(&path)?.settings.runtime_model.is_none());
        Ok(())
    }
}
