import copy
import json
import math

import pytest

from scripts.studio_smooth_motion import resample, save_motion


def fixture():
    return {
        "Version": 3,
        "Meta": {"Duration": 1.2, "Fps": 10, "Loop": False},
        "Curves": [
            {"Target":"Parameter", "Id":"ParamArmRB",
             "Segments":[0,0, 0,.13,30, 0,.5,-17, 0,.6,-17, 0,.84,41, 0,1.2,50]},
            {"Target":"Parameter", "Id":"ParamEyeLOpen",
             "Segments":[0,1, 0,.3,0, 0,.4,0, 0,.5,1, 0,1.2,1]},
            {"Target":"Parameter", "Id":"ParamAngleX","Segments":[0,2]},
        ],
        "UserData": [{"Time":0.13, "Value":"motion cue"}],
    }


def pairs(curve):
    a=curve["Segments"]
    return dict(zip(a[::3], a[1::3]))


def test_monotone_irregular_ticks_preserve_extrema_and_blink_hold():
    raw=fixture()
    baseline=copy.deepcopy(raw)
    out=resample(raw)
    assert raw==baseline and out["UserData"]==baseline["UserData"]
    assert out["Meta"]["Fps"]==50 and not out["Meta"]["Loop"]
    n=0
    for a,b in zip(raw["Curves"],out["Curves"]):
        keys, samples=pairs(a),pairs(b)
        assert keys.items() <= samples.items()
        assert len(samples)==len(b["Segments"][::3])
        assert list(samples)==sorted(samples)
        n+=len(samples)
        for (x,y),(t,z) in zip(keys.items(),list(keys.items())[1:]):
            interval=[v for u,v in samples.items() if x<=u<=t]
            assert interval==sorted(interval,reverse=z<y)
    assert out["Meta"]["TotalPointCount"]==n
    assert out["Meta"]["TotalSegmentCount"]==n-3
    assert pairs(out["Curves"][1])[.36]==0


@pytest.mark.parametrize("segments", [
    [0,0,1,.5,1], [0,0,0,0,1], [0,0,0,1.3,1], [0,0,0,math.inf,4],
    [0,0,0,.1,math.nan], [0,0,0], [0,0,0,.1,"1"], [],
])
def test_refuses_unsupported_or_malformed_curves(segments):
    data=fixture()
    data["Curves"][0]["Segments"]=segments
    with pytest.raises(ValueError):
        resample(data)


def test_limits_and_repeated_ids():
    d=fixture()
    with pytest.raises(ValueError):
        resample(d,10)
    d["Curves"].append(d["Curves"][0])
    with pytest.raises(ValueError):
        resample(d)
    d["Curves"]*=100
    d["Meta"]["Duration"]=600
    with pytest.raises(ValueError):
        resample(d,60)


def test_companion_file_never_replaces_an_existing_project(tmp_path):
    f=tmp_path/"原始动作.motion3.json"
    f.write_text(json.dumps(fixture()),encoding="utf-8")
    buf=f.read_bytes()
    result=save_motion(f,50)
    assert result.name=="原始动作-smooth-50.motion3.json"
    assert json.loads(result.read_text())==resample(fixture())
    with pytest.raises(FileExistsError):
        save_motion(f,50)
    assert f.read_bytes()==buf
