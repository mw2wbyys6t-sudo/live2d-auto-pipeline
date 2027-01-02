import numpy as np
import pytest

from scripts.audit_native_motion import components, evaluate


def test_eight_connectivity_and_alpha():
    p = np.zeros((16, 16), np.uint8)
    p[3:7, 3:7] = 128
    p[7, 7] = 255
    p[0:2, 12:14] = 254
    p[4:8, 9] = 127
    assert components(p) == dict(body=17, outside=4, largest=4, box=[12, 0, 2, 2], edge=True)
    assert components(p, 127)["outside"] == 8


def test_empty_static_and_threshold():
    p = np.zeros((32, 64), np.uint8)
    empty = dict(components(p), moved=True, clip=0)
    assert evaluate([empty], 1)["review"]["empty"] == 1
    p[1:20, 1:20] = 255
    p[12:20, 33:41] = 255
    row = dict(components(p), clip=0, moved=True)
    assert evaluate([row], 64)["review"]["large_island"] == 1
    assert not evaluate([row], 65)["review_required"]
    assert evaluate([row, dict(row, clip=1, moved=False)], 65)["review"]["static_clips"] == [1]
    with pytest.raises(ValueError):
        evaluate([], 1)

def test_hit_looks_up_actual_component_interior():
    from scripts.audit_native_motion import locate_parts
    a = np.zeros((60, 80), np.uint8)
    a[2:40, 3:31] = 255
    a[18:30, 61:73] = 255
    a[18:23, 65:73] = 0
    class Hit:
        def HitPart(self, x, y, top):
            assert a[int(y), int(x)] == 255 and x >= 61 and top is False
            return ["Part_hand_R", "Part_accessories", "Part_hand_R", "other"]
    assert locate_parts(Hit(), a, 64) == ["hand_R", "accessories"]
    assert not locate_parts(Hit(), a, 200)
    assert not locate_parts(object(), a, 64)


def test_worker_requires_three_complete_pose_sequences(tmp_path):
    import json
    from PIL import Image
    from drivers.live2d_runtime.motion_review import _summary
    folder = tmp_path / "frames"
    folder.mkdir()
    timeline = [["dance", 2, "a"], ["dance", 2, "a"], ["wave", 2, "b"]]
    rows = [dict(group=g, clip=i, frame=j, body=7000, outside=0, largest=0, moved=j > 0, edge=False)
            for i, (g, _, _) in enumerate(timeline) for j in range(2)]
    rows[3].update(outside=200, largest=100)
    samples = [dict(rows[idx], index=idx, parts=[]) for idx in (1, 3, 5)]
    for i in range(3):
        Image.new("RGBA", (556, 720)).save(folder / f"pose-{i}.png")
    name = tmp_path / "test.model3.json"
    data = dict(evaluate(rows, 64), rows=rows, model=name.name, clips=timeline, fps=60,
                viewport=[556,720], alpha=128, min_island=64, samples=samples, scale=.8, offset=[0,0])
    path = folder / "motion-check.json"
    path.write_text(json.dumps(data))
    result = _summary(folder, name, 2)
    assert result["state"] == "review" and result["large"] == 1
    with pytest.raises(ValueError):
        _summary(folder, name, 0)
    rows[3]["frame"] = 3
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        _summary(folder, name, 2)
    rows.pop()
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        _summary(folder, name, 2)
