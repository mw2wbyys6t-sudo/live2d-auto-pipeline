import { useEffect, useState } from 'react';
import Link from 'next/link';
import dynamic from 'next/dynamic';
import { useRouter } from 'next/router';
import { defaultPetSettings, desktopInvoke, type PetSettings } from '../lib/pet-runtime';
const PetRuntime = dynamic(() => import('../components/pet/PetRuntime'), { ssr: false });
import { apiClient } from '../lib/api-client';

export default function PetPage() {
  const router = useRouter();
  const [modelUrl, setModelUrl] = useState('');
  const [modelFile, setModelFile] = useState('');
  const [instance, setInstance] = useState(0);
  const [settings, setSettings] = useState<PetSettings>(defaultPetSettings);
  useEffect(() => { try { setSettings({ ...defaultPetSettings, ...JSON.parse(localStorage.getItem('pet-settings') || '{}') }); } catch {} }, []);
  const runDesktop = async (command: string, args: Record<string, unknown> = {}) => {
    setBusy(true); setError(''); setMessage('');
    try { const result = await desktopInvoke(command, args); setMessage(command === 'pet_package' ? `桌宠包已生成 ${result}` : command === 'pet_stop' ? '桌宠窗口已关闭' : `已创建窗口 ${result}，模型加载状态以桌面窗口为准`); }
    catch (e) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setBusy(false); }
  };
  const [modelDir, setModelDir] = useState('');
  const [status, setStatus] = useState<Awaited<ReturnType<typeof apiClient.desktopStatus>> | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');

  const refresh = async () => {
    setBusy(true);
    setError('');
    setStatus(null);
    try {
      setStatus(await apiClient.desktopStatus());
    } catch (e) {
      setError(e instanceof Error ? e.message : '桌宠状态查询失败');
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => { if (router.isReady && router.query.runtime !== '1') void refresh(); }, [router.isReady, router.query.runtime]);

  const deploy = async () => {
    if (!modelDir.trim()) return;
    setBusy(true);
    setError('');
    setMessage('');
    setStatus(null);
    try {
      const result = await apiClient.deployDesktop(modelDir.trim());
      if (result.deployed !== true) {
        throw new Error(typeof result.blocker === 'string' ? result.blocker : '后端未确认桌宠启动成功');
      }
      setMessage(`后端已确认启动。运行时验收${result.runtime_verified === true ? '通过' : '未确认'}。`);
      setStatus(await apiClient.desktopStatus());
    } catch (e) {
      setError(e instanceof Error ? e.message : '桌宠启动失败');
    } finally {
      setBusy(false);
    }
  };

  if (router.query.runtime === '1') return <PetRuntime model={typeof router.query.model === 'string' ? router.query.model : ''} />;

  return (
    <div className="mx-auto max-w-4xl space-y-6 p-6">
      <header><h1 className="text-2xl font-semibold text-haze-100">桌宠</h1><p className="mt-2 text-sm text-haze-500">使用已有 Live2D 模型启动原生透明窗口，需要后端运行在 Windows 且安装 live2d-py。</p></header>
      <section className="panel space-y-4 p-5">
        <h2 className="font-medium text-haze-200">运行状态</h2>
        <p aria-live="polite" className="text-sm text-haze-400">{status ? `后端报告${status.deployed ? '已部署' : '未部署'} · ${status.deployment_status || '未返回状态详情'}` : busy ? '正在查询或启动…' : '尚未获得有效状态'}</p>
        <p className="text-xs text-haze-500">部署状态来自后端记录，不代表当前桌面窗口持续存活。可在本机桌面确认窗口。</p>
        <button className="btn-ghost" disabled={busy} onClick={() => void refresh()}>刷新状态</button>
      </section>
      <section className="panel space-y-4 p-5">
        <h2 className="font-medium text-haze-200">启动已有模型</h2>
        <label className="block text-sm text-haze-400" htmlFor="pet-model-dir">后端本机模型目录，目录内应包含 model3.json</label>
        <input id="pet-model-dir" className="field w-full" value={modelDir} onChange={(e) => setModelDir(e.target.value)} placeholder="粘贴资源中心展示的模型目录" />
        <button className="btn-primary" disabled={busy || !modelDir.trim()} onClick={() => void deploy()}>{busy ? '处理中…' : '启动桌宠'}</button>
        <p className="text-xs text-haze-500">启动会调用已有桌宠部署接口并执行运行时验收。完整桌宠管理、停止接口与语音联动尚未接入本页面。</p>
      </section>
      <section className="panel space-y-4 p-5">
        <h2 className="font-medium">Tauri Live2D 桌宠</h2>
        <p className="text-sm">复用现有网页播放器，透明置顶窗口支持最多八个角色。双击跳跃并触发头部或身体分区互动，拖动后可抛掷。</p>
        <label className="block">模型网页地址<input className="field w-full" value={modelUrl} onChange={e => setModelUrl(e.target.value)} placeholder="/outputs/角色/model3.json" /></label>
        <label className="block">角色窗口编号<select className="field" value={instance} onChange={e => setInstance(Number(e.target.value))}>{Array.from({ length: 8 }, (_, i) => <option key={i} value={i}>{i + 1}</option>)}</select></label>
        <div className="flex flex-wrap gap-4">{(['tracking', 'touch', 'gravity', 'passThrough', 'followMouse', 'windowDock'] as const).map((key, i) => <label key={key}><input type="checkbox" checked={settings[key]} onChange={e => { const next = { ...settings, [key]: e.target.checked }; setSettings(next); localStorage.setItem('pet-settings', JSON.stringify(next)); }} /> {['视线追踪', '分区互动', '重力与反弹', '空白区域穿透', '跟随鼠标', '窗口顶部停靠（Windows）'][i]}</label>)}</div>
        <div className="flex gap-3"><button className="btn-primary" disabled={busy || !modelUrl} onClick={() => void runDesktop('pet_launch', { modelUrl, instance })}>启动透明窗口</button><button className="btn-ghost" disabled={busy} onClick={() => void runDesktop('pet_stop')}>停止全部桌宠</button></div>
        <label className="block">打包源 model3.json 绝对路径<input className="field w-full" value={modelFile} onChange={e => setModelFile(e.target.value)} placeholder="F:\\角色\\model3.json" /></label>
        <button className="btn-ghost" disabled={busy || !modelFile} onClick={() => void runDesktop('pet_package', { modelFile, settings })}>生成本机桌宠包目录</button>
        <p className="text-xs">包包含模型目录及 pet.json 行为设置，不会上传。窗口与包生成需要桌面应用。跟随时暂停重力和停靠，跳跃结束后恢复跟随。停靠可独立开启，按桌宠窗口底边落在其他可见窗口顶部。混合 DPI、窗口遮挡及真实桌面效果仍需实测。</p>
      </section>
      {error && <p role="alert" className="text-sm text-rose-600">{error}</p>}
      {message && <p role="status" className="text-sm text-haze-300">{message}</p>}
      <nav className="flex flex-wrap gap-4 text-sm"><Link className="btn-ghost" href="/resources">查找模型目录</Link><Link className="btn-ghost" href="/live2d">Live2D 预览</Link><Link className="btn-ghost" href="/health">环境自检</Link></nav>
    </div>
  );
}
