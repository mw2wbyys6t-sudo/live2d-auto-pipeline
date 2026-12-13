import { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { audioLevel, summarizeFrames } from '../lib/voice-analysis';

type Frame = { level: number; mouth: number; delay: number };

export default function VoicePage() {
  const [text, setText] = useState('你好，很高兴见到你。');
  const [emotion, setEmotion] = useState('neutral');
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>([]);
  const [voice, setVoice] = useState('');
  const [status, setStatus] = useState('可播放内置原创问候、选择本地音频或启动麦克风。');
  const [level, setLevel] = useState(0);
  const [mouth, setMouth] = useState(0);
  const [summary, setSummary] = useState<ReturnType<typeof summarizeFrames>>(null);
  const [latency, setLatency] = useState<number | null>(null);
  const [active, setActive] = useState(false);
  const context = useRef<AudioContext | null>(null);
  const stream = useRef<MediaStream | null>(null);
  const audio = useRef<HTMLAudioElement | null>(null);
  const url = useRef<string | null>(null);
  const animation = useRef(0);
  const frames = useRef<Frame[]>([]);
  const pending = useRef(false);

  function stop() {
    cancelAnimationFrame(animation.current);
    stream.current?.getTracks().forEach((track) => track.stop());
    stream.current = null;
    audio.current?.pause();
    audio.current = null;
    if (url.current) URL.revokeObjectURL(url.current);
    url.current = null;
    if (context.current) void context.current.close();
    context.current = null;
    setActive(false);
    setLevel(0);
    setMouth(0);
    setSummary(summarizeFrames(frames.current));
  }

  useEffect(() => {
    if (!('speechSynthesis' in window)) return;
    const update = () => setVoices(window.speechSynthesis.getVoices());
    update();
    window.speechSynthesis.addEventListener('voiceschanged', update);
    return () => { window.speechSynthesis.removeEventListener('voiceschanged', update); window.speechSynthesis.cancel(); };
  }, []);
  useEffect(() => () => {
    cancelAnimationFrame(animation.current);
    stream.current?.getTracks().forEach((track) => track.stop());
    audio.current?.pause();
    if (url.current) URL.revokeObjectURL(url.current);
    if (context.current) void context.current.close();
    pending.current = false;
  }, []);

  function analyze(ctx: AudioContext, source: AudioNode, started: number) {
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 2048;
    source.connect(analyser);
    const data = new Float32Array(analyser.fftSize);
    frames.current = [];
    setSummary(null);
    setLatency(null);
    setActive(true);
    let first = false;
    const tick = () => {
      const sampledAt = performance.now();
      analyser.getFloatTimeDomainData(data);
      const value = audioLevel(data);
      const opening = Math.min(1, value * 4);
      setLevel(value);
      setMouth(opening);
      frames.current.push({ level: opening, mouth: opening, delay: performance.now() - sampledAt });
      if (!first && value > 0.01) { first = true; setLatency(performance.now() - started); }
      animation.current = requestAnimationFrame(tick);
    };
    tick();
  }

  async function startMic() {
    stop();
    if (!navigator.mediaDevices?.getUserMedia) { setStatus('当前环境不支持麦克风采集。'); return; }
    pending.current = true;
    const started = performance.now();
    try {
      const media = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (!pending.current) { media.getTracks().forEach((track) => track.stop()); return; }
      stream.current = media;
      const ctx = new AudioContext(); context.current = ctx;
      await ctx.resume();
      if (!pending.current) return;
      analyze(ctx, ctx.createMediaStreamSource(media), started);
      setStatus('麦克风音频仅在本页面本地分析，不上传。');
    } catch (error) { stop(); setStatus(`麦克风启动失败：${error instanceof Error ? error.message : String(error)}`); }
  }

  async function playFile(file: File | string) {
    pending.current = false;
    stop();
    window.speechSynthesis?.cancel();
    const started = performance.now();
    let ctx: AudioContext | null = null;
    try {
      ctx = new AudioContext(); context.current = ctx;
      const element = new Audio(); audio.current = element;
      if (typeof file === 'string') element.src = file;
      else { url.current = URL.createObjectURL(file); element.src = url.current; }
      const source = ctx.createMediaElementSource(element);
      source.connect(ctx.destination);
      element.onended = () => { if (context.current === ctx) { stop(); setStatus('音频播放结束，已汇总采样结果。'); } };
      setActive(true);
      await ctx.resume();
      if (context.current !== ctx) return;
      await element.play();
      if (context.current !== ctx) return;
      analyze(ctx, source, started);
      setStatus(typeof file === 'string' ? '正在播放内置原创合成问候，并分析音量口型。' : '正在本地播放并分析音频。');
    } catch (error) { if (context.current === ctx) { stop(); setStatus(`音频播放失败：${error instanceof Error ? error.message : String(error)}`); } }
  }

  function speak() {
    if (!('speechSynthesis' in window)) { setStatus('当前浏览器不支持朗读。'); return; }
    if (!text.trim()) { setStatus('请输入朗读文本。'); return; }
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.voice = voices.find((item) => item.voiceURI === voice) || null;
    utterance.rate = emotion === 'excited' ? 1.15 : emotion === 'sad' ? 0.85 : 1;
    utterance.pitch = emotion === 'happy' || emotion === 'excited' ? 1.2 : emotion === 'sad' ? 0.85 : 1;
    const started = performance.now();
    utterance.onstart = () => { setLatency(performance.now() - started); setStatus('朗读已开始。此接口不暴露音频，无法驱动音量口型。'); };
    utterance.onerror = (event) => setStatus(`朗读失败：${event.error}`);
    window.speechSynthesis.speak(utterance);
  }

  return <div className="mx-auto max-w-4xl space-y-6 p-6">
    <header><h1 className="text-2xl font-semibold text-haze-100">语音工作室</h1><p className="mt-2 text-sm text-haze-500">本地音频分析与口型参数预览</p></header>
    <section className="panel space-y-3 p-5"><h2 className="font-medium">语音输入</h2><p className="text-sm text-haze-400">麦克风只用于本地音量分析。浏览器语音识别可能上传录音，本页为遵守不外发要求未启用识别。可手动输入文本。</p><button className="btn-primary" onClick={startMic} disabled={active}>启动麦克风</button> <button className="btn-ghost" onClick={() => { pending.current = false; stop(); setStatus('已停止分析。'); }}>停止</button></section>
    <section className="panel space-y-3 p-5"><h2 className="font-medium">内置少女风合成问候</h2><p className="text-sm text-haze-400">问候内容「你好，很高兴见到你」。原创程序以高音区共振峰近似合成清亮音色，具有电子合成质感，中文可懂度有限。未使用真人录音、声音克隆、系统语音导出或模型权重。</p><div className="flex flex-wrap gap-3"><button className="btn-primary" onClick={() => void playFile('/audio/original-greeting.wav')} disabled={active}>播放内置问候并预览口型</button><a className="btn-ghost" href="/audio/original-greeting.wav" download="original-greeting.wav">下载原创 WAV</a></div><p className="text-sm text-haze-400">音频采用 CC0-1.0，可复制、修改与再分发。许可与生成来源已写入 WAV 元数据。本地播放复用下方音量分析，不向第三方服务发送音频。停止按钮位于语音输入区域。</p></section>
    <section className="panel space-y-3 p-5"><h2 className="font-medium">语音合成与情绪</h2><textarea className="w-full rounded bg-black/20 p-2" rows={3} value={text} onChange={(event) => setText(event.target.value)} aria-label="朗读文本" /><div className="flex flex-wrap gap-3"><label>情绪 <select className="bg-gray-800" value={emotion} onChange={(event) => setEmotion(event.target.value)}><option value="neutral">平静</option><option value="happy">开心</option><option value="sad">悲伤</option><option value="excited">兴奋</option></select></label><label>音色 <select className="bg-gray-800" value={voice} onChange={(event) => setVoice(event.target.value)}><option value="">系统默认</option>{voices.filter((item) => item.localService).map((item) => <option key={item.voiceURI} value={item.voiceURI}>{item.name} ({item.lang})</option>)}</select></label><button className="btn-primary" onClick={speak} disabled={!voice}>朗读</button><button className="btn-ghost" onClick={() => window.speechSynthesis?.cancel()}>停止朗读</button></div><p className="text-sm text-haze-400">请选择标记为本地的系统音色。情绪通过语速和音高近似表达，并非情绪识别或情感语音模型。</p></section>
    <section className="panel space-y-3 p-5"><h2 className="font-medium">音频分析与口型预览</h2><label className="block">选择本地音频 <input type="file" accept="audio/*" onChange={(event) => { const file = event.target.files?.[0]; if (file) void playFile(file); event.currentTarget.value = ''; }} /></label><div className="flex items-center gap-5"><div aria-label="口型预览" className="flex h-24 w-24 items-center justify-center rounded-full bg-gray-700"><div className="w-10 rounded-full bg-pink-400" style={{ height: `${Math.max(3, mouth * 45)}px` }} /></div><div className="text-sm">RMS 音量 {level.toFixed(3)}<br />ParamMouthOpenY {mouth.toFixed(3)}</div></div><p className="text-sm text-haze-400">示意口型根据音量驱动，未连接 Live2D 模型。对比值使用同一采样计算，不能证明真实模型同步。</p><p className="text-sm">{summary ? `采样帧 ${summary.count}，参数平均绝对误差 ${summary.meanError}，采样计算平均耗时 ${summary.meanDelay} ms` : '停止或播放结束后显示采样汇总。'}</p><p className="text-sm">{latency === null ? '首个有效声音或朗读启动延迟尚未测得。' : `本次首个有效声音或朗读启动延迟 ${latency.toFixed(1)} ms（含启动及权限等待，不是端到端口型延迟）`}</p></section>
    <p role="status" className="text-sm text-haze-400">{status}</p><Link href="/chat" className="btn-ghost">进入对话</Link>
  </div>;
}
