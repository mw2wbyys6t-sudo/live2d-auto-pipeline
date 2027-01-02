"""Desktop integration geometry, action and pixel-format regressions."""
from types import SimpleNamespace
from unittest.mock import Mock
import ctypes

import numpy as np
import pytest

from drivers.desktop_pet.desktop_controls import constrain
from drivers.desktop_pet.native_window import NativePetWindow
from drivers.desktop_pet.pet_session import PetSession, _find, _fresh, _number, _put, _read, fit_view, hit


@pytest.mark.parametrize("mode", [0x80E1, 0x1908])
def test_gl_reads_new_pixels_every_frame(mode):
    dib = np.zeros((2,2,4),np.uint8)
    raw=(ctypes.c_ubyte*16)()
    gl=SimpleNamespace(GL_BGRA=0x80E1,GL_RGBA=0x1908,GL_UNSIGNED_BYTE=1,
                       glGetError=lambda:0 if mode==0x80E1 else 1)
    win=SimpleNamespace(_gl=gl,width=2,height=2,_read_buf=raw,_read_format=None,
                        _read_np=np.frombuffer(raw,np.uint8).reshape(2,2,4),_dib_np=dib)
    def read(x,y,w,h,fmt,dtype,buffer):
        if fmt==mode:
            raw[0]+=1
    gl.glReadPixels=Mock(side_effect=read)
    channel=0 if mode==0x80E1 else 2
    for n in range(1,5):
        # Same buffer, new pixels, vertical flip in both supported pixel formats.
        if mode==0x1908:raw[0]=n-1
        assert NativePetWindow.read_frame(win)[1,0,channel]==n


def test_bounds_and_per_pixel_hit():
    scale,dx,dy=fit_view((218,158,312,337),400,500,.4)
    assert .96<scale<1.05 and -.70<dx<-.60 and abs(dy)<.1
    assert constrain((-2200,650),(400,500),(-1920,0,0,1040))==(-1920,540)
    alpha=np.array([[0,255],[10,255]])
    assert not hit(alpha,(0,0)) and hit(alpha,(1,1))
    assert not hit(alpha,(-1,1)) and not hit(alpha,(1,2))


def test_channel_validation_and_optional_model_features(tmp_path):
    path=tmp_path/"state.json"
    assert not _fresh(path,10)
    assert _put(path,{"scale":.8}) and _read(path)=={"scale":.8}
    assert _find(["HELLO","Wave"],["wave"])=="Wave"
    assert _find([],["blink"])==""
    assert _number(float("nan"),0.,1.,.4)==.4
    assert _number(True,0.,1.,.4)==.4
    path.write_bytes(b"bad")
    assert _read(path)=={}


def test_explicit_settings_persist_but_transient_commands_do_not(tmp_path):
    pet = PetSession(tmp_path, 'demo.model3.json', True)
    pet.desktop = SimpleNamespace(tray=True, configure=Mock())
    pet._fit = (1., 0., 0.)
    window = SimpleNamespace(_dragging=True)
    renderer = SimpleNamespace(_model=Mock())
    pet._apply({'scale': .75, 'fps': 18, 'height': 410, 'click_through': True,
                'visible': False, 'mouth': .8, 'seq': 'req'}, window, renderer)
    stored = _read(tmp_path / 'options.json')
    assert stored['scale'] == .75 and stored['click_through']
    assert stored['height'] == 410 and stored['fps'] == 18
    assert not {'visible', 'mouth', 'seq'} & stored.keys()
    assert not window._dragging
    assert PetSession(tmp_path, 'demo.model3.json', True).visible
    pet.desktop.tray = False
    pet._apply({'visible': False, 'click_through': True}, window, renderer)
    assert not pet.through and pet.visible


def test_motion_camera_validates_rig_and_retains_zoom(tmp_path):
    from drivers.desktop_pet.pet_session import motion_view, save_motion_view
    manifest = tmp_path / "hero.model3.json"
    rig = tmp_path / "hero.moc3"
    rig.write_bytes(b"test only")
    rest = (1., 0., 0.)
    check = dict(scale=.82, offset=[.01, -.03], state="review")
    assert motion_view(manifest, 400, 500, rest) == rest
    assert not save_motion_view(manifest, check)
    check["state"] = "passed"
    assert save_motion_view(manifest, check)
    assert not save_motion_view(manifest, check)
    assert motion_view(manifest, 400, 500, rest) == (.82, .01, -.03)
    assert motion_view(manifest, 300, 500, rest)[0] < .82
    rig.write_bytes(b"revised")
    assert motion_view(manifest, 400, 500, rest) == rest
    rig.write_bytes(b"test only")
    view = tmp_path / "hero.studio-view.json"
    view.write_text(view.read_text().replace("0.82", "999.0"))
    assert motion_view(manifest, 400, 500, rest) == rest
