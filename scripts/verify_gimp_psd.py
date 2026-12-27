"""Import each exported PSD in an installed GIMP 3 and read its live layer tree."""
from gi.repository import Gimp, Gio
from pathlib import Path
import json,os

def collect(layers):
    entries=[]
    for layer in layers:
        children=layer.get_children() if layer.is_group() else []
        entries.append(dict(name=layer.get_name(),visible=bool(layer.get_visible()),
            alpha=bool(layer.has_alpha()),opacity=float(layer.get_opacity()),
            size=[layer.get_width(),layer.get_height()],
            offsets=list(layer.get_offsets())[-2:],group=bool(layer.is_group())))
        if children:
            entries.extend(collect(children))
    return entries

root=Path(os.environ['STUDIO_PSD_CHECK'])
result={"host":"GIMP "+Gimp.version(),"imports":[]}
for path in sorted(root.glob("*/layers/character.psd")):
    image=Gimp.file_load(Gimp.RunMode.NONINTERACTIVE,Gio.File.new_for_path(str(path)))
    if not image:
        raise RuntimeError("Could not import "+str(path))
    rows=collect(image.get_layers())
    count=sum(not l["group"] for l in rows)
    result["imports"].append({"model":path.parents[1].name,
        "canvas":[image.get_width(),image.get_height()],"editable":count,"items":rows})
    print(path.parents[1].name,count,flush=True)
    image.delete()
if not result['imports']:
    raise RuntimeError('No input files')
(root/'gimp-import.json').write_text(json.dumps(result,indent=2,ensure_ascii=False),'utf8')
