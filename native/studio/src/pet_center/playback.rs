//! Windows PCM playback. The transport follows rendered sample position, not an egui timer.
use std::path::Path;

pub(super) struct Wave {
    pub samples: Vec<i16>,
    pub rate: u32,
    pub channels: u16,
}

impl Wave {
    pub fn read(path: &Path) -> Result<Self, String> {
        let mut file = std::fs::File::open(path).map_err(|_| "无法打开语音文件")?;
        use std::io::Read;
        let mut bytes = Vec::new();
        file.by_ref().take(64*1024*1024 + 1).read_to_end(&mut bytes).map_err(|_| "语音文件读取失败")?;
        if bytes.len() > 64*1024*1024 { return Err("试听 WAV 请控制在 64 MB 内".into()); }
        Self::decode(&bytes).ok_or_else(|| "需要 8–96 kHz 的单声道或双声道 16 位 PCM WAV".to_owned())
    }
    fn decode(bytes: &[u8]) -> Option<Self> {
        fn u32_at(slice: &[u8], idx: usize) -> Option<u32> {
            Some(u32::from_le_bytes(slice.get(idx..idx+4)?.try_into().ok()?))
        }
        if bytes.get(0..4)? != b"RIFF" || bytes.get(8..12)? != b"WAVE" {return None;}
        let data = bytes.get(..(u32_at(bytes,4)? as usize).checked_add(8)?)?;
        let mut i = 12;
        let mut pcm = None;
        let mut fmt = None;
        while i + 8 <= data.len() {
            let id = &data[i..i+4];
            let len = u32_at(data, i+4)? as usize;
            let end = (i+8).checked_add(len)?;
            let chunk = data.get(i+8..end)?;
            if id == b"fmt " {
                if fmt.is_some() || chunk.len() < 16 || chunk[0..2] != [1,0] || chunk[14..16] != [16,0] {return None;}
                let channels = u16::from_le_bytes([chunk[2],chunk[3]]);
                let rate = u32_at(chunk,4)?;
                if !matches!(channels, 1|2) || !(8000..=96000).contains(&rate)
                    || u16::from_le_bytes([chunk[12],chunk[13]]) != channels*2
                    || u32_at(chunk,8)? != rate*u32::from(channels)*2 {return None;}
                fmt = Some((channels,rate));
            } else if id == b"data" && pcm.replace(chunk).is_some() {return None;}
            i = end + (len & 1);
        }
        let (channels,rate) = fmt?;
        let raw = pcm?;
        if raw.is_empty() || raw.len() % (usize::from(channels)*2) != 0 {return None;}
        let samples = raw.chunks_exact(2).map(|s| i16::from_le_bytes([s[0],s[1]])).collect();
        Some(Self {samples, rate, channels})
    }
    pub fn frames(&self) -> usize {self.samples.len()/usize::from(self.channels)}
    pub fn seconds(&self) -> f32 {self.frames() as f32/self.rate as f32}
    pub fn waveform(&self, bins: usize) -> Vec<(f32, f32)> {
        self.samples.chunks(self.samples.len().div_ceil(bins.max(1)))
            .map(|chunk| {
                let (lo,hi) = chunk.iter().fold((0_i16, 0_i16), |(lo,hi), &v|(lo.min(v),hi.max(v)));
                (lo as f32/32768.,hi as f32/32768.)
            }).collect()
    }
    pub fn rms(&self, seconds: f32) -> f32 {
        let center = ((seconds.max(0.)*self.rate as f32) as usize).min(self.frames());
        let half = (self.rate/100) as usize;
        let ch = usize::from(self.channels);
        let region = &self.samples[center.saturating_sub(half)*ch..(center+half).min(self.frames())*ch];
        (region.iter().map(|&v| (v as f32 / 32768.).powi(2)).sum::<f32>()
            /region.len().max(1) as f32).sqrt()
    }
}

#[cfg(windows)]
mod windows {
    use super::*;
    use std::{mem::size_of, ptr::null_mut};
    use windows_sys::Win32::{
        Foundation::{CloseHandle, HANDLE, WAIT_OBJECT_0},
        Media::{Audio::*, MMTIME, TIME_BYTES, TIME_MS, TIME_SAMPLES},
        System::Threading::{CreateEventW, ResetEvent, WaitForSingleObject},
    };
    const HEADER: u32 = size_of::<WAVEHDR>() as u32;

    // The device holds both pointers until waveOutReset/UnprepareHeader. Do not
    // resize the buffer while it is queued, or put the header on the stack.
    pub struct Device {
        handle: HWAVEOUT,
        done: HANDLE,
        packet: Option<(Box<WAVEHDR>, Vec<i16>)>,
        first: usize,
        rate: u32,
        channels: u16,
        previous: usize,
        length: usize,
    }
    impl Device {
        pub fn play(wave: &Wave, first: usize, volume: f32, paused: bool) -> Result<Self, String> {
            let ch = wave.channels;
            let fmt = WAVEFORMATEX {
                wFormatTag: 1, nChannels:ch, nSamplesPerSec:wave.rate,
                nAvgBytesPerSec:wave.rate*u32::from(ch)*2,
                nBlockAlign:ch*2, wBitsPerSample:16, cbSize:0,
            };
            if first >= wave.frames() { return Err("播放位置超出音频范围".into()); }
            let mut data = wave.samples[first*usize::from(ch)..].iter()
                .map(|s| (*s as f32*volume.clamp(0.,1.)).round() as i16).collect::<Vec<_>>();
            let mut header = Box::new(WAVEHDR {lpData:data.as_mut_ptr().cast(),
                dwBufferLength:(data.len()*2) as u32, ..Default::default()});
            let mut handle = null_mut();
            unsafe {
                let done = CreateEventW(null_mut(),1,0,std::ptr::null());
                if done.is_null() {return Err("无法创建音频播放事件".into());}
                let rc = waveOutOpen(&mut handle, WAVE_MAPPER, &fmt, done as usize, 0, CALLBACK_EVENT);
                if rc != 0 {
                    CloseHandle(done);
                    return Err(format!("无法打开声音设备（{rc}）"));
                }
                let mut result = Self {handle,done,packet:None,first,rate:wave.rate,
                    channels:ch,previous:first,length:wave.frames()};
                if waveOutPrepareHeader(handle, header.as_mut(), HEADER) != 0 {
                    return Err("音频设备无法准备播放缓冲".into());
                }
                let ptr = header.as_mut() as *mut _;
                result.packet = Some((header,data));
                if paused {result.pause(true)?;}
                if ResetEvent(done) == 0 || waveOutWrite(handle, ptr, HEADER) != 0 {
                    return Err("无法向声音设备写入音频".into());
                }
                Ok(result)
            }
        }
        pub fn pause(&self, paused: bool) -> Result<(),String> {
            let rc = unsafe { if paused {waveOutPause(self.handle)} else {waveOutRestart(self.handle)} };
            if rc != 0 {Err(format!("不能改变播放状态（{rc}）"))} else {Ok(())}
        }
        pub fn frame(&mut self) -> Result<usize,String> {
            let mut pos = MMTIME {wType:TIME_SAMPLES,..Default::default()};
            let count = unsafe {
                if WaitForSingleObject(self.done,0) == WAIT_OBJECT_0 {
                    return Ok(self.length);
                }
                if waveOutGetPosition(self.handle, &mut pos, size_of::<MMTIME>() as u32) != 0 {
                    return Err("设备未能报告实际播放位置".into());
                }
                match pos.wType {
                    TIME_SAMPLES => pos.u.sample as usize,
                    TIME_BYTES => pos.u.cb as usize/(usize::from(self.channels)*2),
                    TIME_MS => (u64::from(pos.u.ms)*u64::from(self.rate)/1000) as usize,
                    _ => return Err("设备返回了不支持的时间单位".into()),
                }
            };
            self.previous = (self.first+count).clamp(self.previous, self.length);
            Ok(self.previous)
        }
    }
    impl Drop for Device {
        fn drop(&mut self) {
            unsafe {
                waveOutReset(self.handle);
                if let Some((mut header, data)) = self.packet.take() {
                    let rc = waveOutUnprepareHeader(self.handle, header.as_mut(), HEADER);
                    if rc == WAVERR_STILLPLAYING {
                        // Driver still owns memory. Retain it in this exceptional path.
                        std::mem::forget((header,data));
                    }
                }
                if waveOutClose(self.handle)==0 {CloseHandle(self.done);}
            }
        }
    }
}
#[cfg(windows)]
pub(super) use windows::Device;

#[cfg(test)]
mod tests {
    use super::*;
    fn sample() -> Vec<u8> {
        let mut bytes = b"RIFF\x2e\0\0\0WAVEfmt \x10\0\0\0\x01\0\x01\0\x40\x1f\0\0\x80\x3e\0\0\x02\0\x10\0data\x0a\0\0\0".to_vec();
        for v in [-32768i16, 20000, 0, 0, 0] {bytes.extend(v.to_le_bytes());}
        bytes
    }
    #[test]
    fn reads_normalized_pcm_not_an_envelope_substitute() {
        let bytes = sample();
        let wave = Wave::decode(&bytes).unwrap();
        assert_eq!(wave.frames(),5);
        assert!(wave.rms(0.)>0.5);
        assert_eq!(wave.waveform(5)[0].0,-1.);
        for i in 0..bytes.len() {
            assert!(Wave::decode(&bytes[..i]).is_none());
        }
        let mut bad = bytes;
        bad[20]=3;
        assert!(Wave::decode(&bad).is_none());
    }

    #[cfg(windows)]
    #[test]
    fn measured_device_samples_pause_resume_seek_and_end() {
        let Some(path) = std::env::var_os("STUDIO_TEST_WAV") else {return};
        use std::time::{Duration,Instant};
        let wave = Wave::read(Path::new(&path)).unwrap();
        let mut dev = Device::play(&wave,0,0.,false).unwrap();
        let start = Instant::now();
        std::thread::sleep(Duration::from_millis(270));
        let at = dev.frame().unwrap();
        assert!(at>0 && at < wave.frames()/2,"unexpected position {at}");
        dev.pause(true).unwrap();
        std::thread::sleep(Duration::from_millis(80));
        let frozen = dev.frame().unwrap();
        std::thread::sleep(Duration::from_millis(160));
        let paused = dev.frame().unwrap();
        assert!(paused.abs_diff(frozen) < wave.rate as usize/50, "pause drift {frozen} {paused}");
        dev.pause(false).unwrap();
        std::thread::sleep(Duration::from_millis(190));
        let resumed = dev.frame().unwrap();
        assert!(resumed>paused);
        drop(dev);
        let tail = wave.frames()-wave.rate as usize/4;
        let mut dev = Device::play(&wave,tail,0.,false).unwrap();
        assert!(dev.frame().unwrap()>=tail);
        while dev.frame().unwrap()<wave.frames() && start.elapsed().as_secs_f32() < 3. {
            std::thread::sleep(Duration::from_millis(10));
        }
        assert_eq!(dev.frame().unwrap(),wave.frames());
        println!("Output frames · rate={} at={at} frozen={frozen} paused={paused} resumed={resumed} seek={tail} end={}",
            wave.rate, wave.frames());
    }
}
