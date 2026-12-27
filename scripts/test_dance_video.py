"""Run the shipped browser pose tracker on a local silent clip without a server."""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
TRANSPILE = """
const fs=require("node:fs"), {stripTypeScriptTypes}=require("node:module");
const modules={};
for(const file of process.argv.slice(1)){
 const result=stripTypeScriptTypes(fs.readFileSync("lib/"+file+".ts","utf8"));
 modules["/"+file]=result.replaceAll("@mediapipe/tasks-vision","/vision_bundle.mjs");
}
process.stdout.write(JSON.stringify(modules));
"""

def check(video, models, output, trace=False):
    output.mkdir(parents=True,exist_ok=True)
    if not video.is_file() or not models or any(not p.is_file() for p in models):
        raise ValueError("The video and every bindings document must exist")
    os.environ.setdefault("PLAYWRIGHT_NODEJS_PATH",shutil.which("node"))
    modules=json.loads(subprocess.check_output(["node","-e",TRANSPILE,
        "live2d-motion","live2d-bindings","studio-tools","animation-editor","video-face","video-retarget"],
        cwd=WEB,encoding="utf8"))
    resources={"/vision/"+p.name:p for p in (WEB/"public/vision").glob("*") if p.is_file()}
    resources["/vision_bundle.mjs"]=WEB/"node_modules/@mediapipe/tasks-vision/vision_bundle.mjs"
    for root in [*(Path(p) for p in os.environ.get("LIVE2D_MODELS_DIR","").split(os.pathsep) if p),
                 ROOT/".cache/desktop-bundle", ROOT/"models"]:
        model=root/"face_landmarker.task"
        if model.is_file() and hashlib.sha256(model.read_bytes()).hexdigest()=="64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff":
            resources["/api/tracking/face.task"]=model
            break
    def route(req):
        key=urlparse(req.request.url).path
        if key=="/":
            return req.fulfill(status=200,content_type="text/html",body="<input type=file>")
        if key in modules:
            return req.fulfill(status=200,content_type="text/javascript",body=modules[key])
        if key in resources:
            t={".js":"text/javascript",".mjs":"text/javascript",".wasm":"application/wasm"}.get(
                resources[key].suffix,"application/octet-stream")
            return req.fulfill(status=200,path=resources[key],content_type=t)
        req.abort()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="chrome",headless=True)
        page=browser.new_page()
        page.on("pageerror",lambda e:print("Browser",e))
        page.route("**/*",route)
        page.goto("http://localhost/")
        page.locator("input").set_input_files(video)
        if trace:
            data=page.evaluate("""async()=>{
             const {FilesetResolver,PoseLandmarker}=await import('/vision_bundle.mjs');
             const vision=await FilesetResolver.forVisionTasks('/vision');
             const tracker=await PoseLandmarker.createFromOptions(vision,
                {baseOptions:{modelAssetPath:'/vision/pose.task'},runningMode:'VIDEO',numPoses:1});
             const video=document.createElement('video');video.muted=true;
             const ready=new Promise(resolve=>video.onloadeddata=resolve);
             video.src=URL.createObjectURL(document.querySelector('input').files[0]);await ready;
             const poses=[];
             for(let i=0;i<video.duration*15;i++){
                if(i)await new Promise(resolve=>{video.onseeked=resolve;video.currentTime=i/15});
                const result=tracker.detectForVideo(video,Math.round(i*1000/15));
                poses.push(result.landmarks[0]||null);
             }
             tracker.close();return {poses,width:video.videoWidth,height:video.videoHeight};
            }""")
            (output/"poses.json").write_text(json.dumps(data),"utf8")
            print("VIDEO",data["width"],data["height"],"detections",sum(bool(x) for x in data["poses"]),len(data["poses"]),flush=True)
        results=[]
        for model in models:
            doc=json.loads(model.read_text("utf8"))
            result=page.evaluate("""async doc=>{
             const mod=await import('/video-retarget');
             const {encodeClip}=await import('/animation-editor');
             let evidence;
             const clip=await mod.extractMotion(document.querySelector('input').files[0],
                doc.parameters.map(p=>p.id),()=>{},new AbortController().signal,mod.retargetRig?.(doc),e=>evidence=e);
             return {motion:encodeClip(clip),evidence};
            }""",doc)
            evidence=result["evidence"]
            result=result["motion"]
            print("Pose and expression observations",evidence,flush=True)
            if isinstance(result,str):
                result=json.loads(result)
            key=model.parent.name+"-"+model.name.removesuffix(".bindings.json")
            out=output/(key+".motion3.json")
            out.write_text(json.dumps(result,ensure_ascii=False,indent=2),"utf8")
            results.append({"model":model.name,"observations":evidence,"bindings_sha256":hashlib.sha256(model.read_bytes()).hexdigest(),
                            "motion":out.name,"motion_sha256":hashlib.sha256(out.read_bytes()).hexdigest(),
                            "curves":len(result["Curves"]),"duration":result["Meta"]["Duration"]})
            print(out.name,len(result["Curves"]),result["Meta"]["Duration"],flush=True)
        (output/"retarget-report.json").write_text(json.dumps({"video_sha256":hashlib.sha256(video.read_bytes()).hexdigest(),
            "video":video.name,"models":results,"scope":"local_pose_extraction_and_editable_motion_export",
            "visual_naturalness":"not_reviewed"},ensure_ascii=False,indent=2),"utf8")
        browser.close()

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("video",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("models",nargs="+",type=Path)
    parser.add_argument("--trace",action="store_true",help="Write local landmark samples for measurement")
    args=parser.parse_args()
    check(args.video.resolve(),args.models,args.output,args.trace)
