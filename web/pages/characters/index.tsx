import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useRouter } from 'next/router';
import Link from 'next/link';
import { Plus, Search, Users, RefreshCw } from 'lucide-react';
import type { NextPage } from 'next';
import type { Character, CharacterCreate, ColorPalette, Project } from '../../types';
import { workDisplayName, workFromRecord, type Workpiece } from '../../lib/workbench';
import { apiClient } from '../../lib/api-client';
import CharacterCard from '../../components/CharacterCard';
import LoadingSpinner from '../../components/LoadingSpinner';
import Modal from '../../components/Modal';
import ColorPicker from '../../components/ColorPicker';

const PROJECT_STAGES: Record<Project['stage'], string> = {
  creation: '创作', layers: '分层', modeling: '建模', animation: '动画', debug: '调试',
};
const PROJECT_STATUSES: Record<Project['status'], string> = {
  draft: '草稿', in_progress: '进行中', blocked: '受阻', ready: '就绪',
};

const DEFAULT_PALETTE: ColorPalette = {
  primary: '#ec4899',
  secondary: '#8b5cf6',
  hair: '#1f2937',
  eyes: '#3b82f6',
  skin: '#fde2c4',
  accent: '#f472b6',
};

const CharactersPage: NextPage = () => {
  const router = useRouter();
  const fileInput = useRef<HTMLInputElement>(null);
  const [projects, setProjects] = useState<Project[]>([]);
  const [projectsLoading, setProjectsLoading] = useState(true);
  const [projectError, setProjectError] = useState<string | null>(null);
  const [projectName, setProjectName] = useState('');
  const [projectBusy, setProjectBusy] = useState(false);
  const [works, setWorks] = useState<Workpiece[]>([]);
  const [worksLoading, setWorksLoading] = useState(true);
  const [worksError, setWorksError] = useState<string | null>(null);

  const loadProjects = useCallback(async () => {
    setProjectsLoading(true);
    setProjectError(null);
    try {
      setProjects(await apiClient.listProjects());
    } catch (err) {
      setProjectError(err instanceof Error ? err.message : '项目列表加载失败');
    } finally {
      setProjectsLoading(false);
    }
  }, []);

  const loadWorks = useCallback(async () => {
    setWorksLoading(true);
    setWorksError(null);
    try {
      const records = await apiClient.listGenerations(48, { throwOnError: true });
      setWorks(records.map(workFromRecord).filter((work): work is Workpiece => Boolean(work)));
    } catch (err) {
      setWorksError(err instanceof Error ? err.message : '旧作品加载失败');
    } finally {
      setWorksLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadProjects();
    void loadWorks();
  }, [loadProjects, loadWorks]);

  const registerProject = async (name: string, workId?: string) => {
    const existing = workId ? projects.find((project) => project.links.work_ids.includes(workId)) : undefined;
    const project = existing || await apiClient.createProject({ name, ...(workId ? { work_id: workId } : {}) });
    setProjects((prev) => [project, ...prev.filter((item) => item.project_id !== project.project_id)]);
    await router.push(`/studio?project=${encodeURIComponent(project.project_id)}`);
  };

  const handleCreateProject = async () => {
    if (projectBusy || !projectName.trim()) return;
    setProjectBusy(true);
    setProjectError(null);
    try {
      await registerProject(projectName.trim());
      setProjectName('');
    } catch (err) {
      setProjectError(err instanceof Error ? err.message : '新建项目失败');
    } finally {
      setProjectBusy(false);
    }
  };

  const handleRegisterWork = async (work: Workpiece) => {
    if (projectBusy) return;
    setProjectBusy(true);
    setWorksError(null);
    try {
      await registerProject(workDisplayName(work), work.id);
    } catch (err) {
      setWorksError(err instanceof Error ? err.message : '旧作品登记失败');
    } finally {
      setProjectBusy(false);
    }
  };

  const handleImportImage = async (file?: File) => {
    if (!file || projectBusy) return;
    setProjectBusy(true);
    setProjectError(null);
    try {
      const uploaded = await apiClient.uploadImage(file);
      const work = await apiClient.createWork(uploaded.path);
      if (!work?.id) throw new Error('图片已上传，但作品登记失败');
      await loadWorks();
      await registerProject(file.name.replace(/\.[^.]+$/, '') || '导入作品', work.id);
    } catch (err) {
      setProjectError(err instanceof Error ? err.message : '图片导入失败');
    } finally {
      setProjectBusy(false);
      if (fileInput.current) fileInput.current.value = '';
    }
  };

  const [characters, setCharacters] = useState<Character[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [query, setQuery] = useState('');
  const [modalOpen, setModalOpen] = useState(false);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // create form state
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [personality, setPersonality] = useState('');
  const [appearance, setAppearance] = useState('');
  const [palette, setPalette] = useState<ColorPalette>(DEFAULT_PALETTE);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const list = await apiClient.getCharacters();
      setCharacters(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : '角色列表加载失败');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const filtered = useMemo(() => {
    if (!characters) return [];
    if (!query.trim()) return characters;
    const q = query.toLowerCase();
    return characters.filter(
      (c) =>
        c.name.toLowerCase().includes(q) ||
        (c.description || '').toLowerCase().includes(q),
    );
  }, [characters, query]);

  const resetForm = () => {
    setName('');
    setDescription('');
    setPersonality('');
    setAppearance('');
    setPalette(DEFAULT_PALETTE);
  };

  const handleCreate = async () => {
    if (!name.trim()) return;
    setCreating(true);
    setError(null);
    try {
      const data: CharacterCreate = {
        name: name.trim(),
        description: description.trim() || undefined,
        personality: personality.trim() || undefined,
        appearance: appearance.trim() || undefined,
        colorPalette: palette,
      };
      const created = await apiClient.createCharacter(data);
      setCharacters((prev) => [created, ...(prev || [])]);
      setModalOpen(false);
      resetForm();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create character');
    } finally {
      setCreating(false);
    }
  };

  const handleDelete = async (id: string) => {
    setError(null);
    try {
      await apiClient.deleteCharacter(id);
      setCharacters((prev) => (prev || []).filter((c) => c.id !== id));
    } catch (err) {
      // 不再静默吞错：删除失败时保留列表项并提示原因，避免「卡片消失但刷新又回来」。
      setError(err instanceof Error ? err.message : 'Failed to delete character');
    }
  };

  return (
    <div className="space-y-5 animate-fade-in">
      <section className="space-y-4" aria-labelledby="projects-heading">
        <div className="flex items-center justify-between gap-3">
          <div>
            <h1 id="projects-heading" className="text-2xl font-bold text-white">我的项目</h1>
            <p className="text-sm text-gray-500 mt-1">新建项目，或继续已有作品的制作。</p>
          </div>
          <button type="button" onClick={loadProjects} disabled={projectsLoading} className="p-2 rounded-lg bg-gray-800 text-gray-300 disabled:opacity-50" aria-label="刷新项目列表">
            <RefreshCw className="w-4 h-4" />
          </button>
        </div>
        <form onSubmit={(event) => { event.preventDefault(); void handleCreateProject(); }} className="flex flex-wrap gap-2">
          <input aria-label="项目名称" value={projectName} onChange={(event) => setProjectName(event.target.value)} placeholder="输入新项目名称" className="flex-1 min-w-40 px-3 py-2 rounded-lg bg-gray-900 border border-gray-700 text-white" />
          <button type="submit" disabled={projectBusy || !projectName.trim()} className="px-4 py-2 rounded-lg bg-pink-600 text-white disabled:opacity-50">新建项目</button>
          <button type="button" onClick={() => fileInput.current?.click()} disabled={projectBusy} className="px-4 py-2 rounded-lg bg-gray-800 text-gray-200 disabled:opacity-50">导入图片</button>
          <input ref={fileInput} type="file" accept="image/*" className="hidden" onChange={(event) => void handleImportImage(event.target.files?.[0])} />
        </form>
        {projectBusy && <LoadingSpinner label="正在登记并打开项目…" size={18} />}
        {projectError && <p role="alert" className="text-sm text-red-300">{projectError}</p>}
        {projectsLoading ? <LoadingSpinner label="正在加载项目…" /> : projects.length ? (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
            {projects.map((project) => (
              <Link key={project.project_id} href={`/studio?project=${encodeURIComponent(project.project_id)}`} className="block p-4 rounded-xl border border-gray-800 bg-[#1a1a23] hover:border-pink-500/50">
                <h2 className="font-semibold text-white break-words">{project.name}</h2>
                <p className="mt-2 text-xs text-gray-400">{PROJECT_STAGES[project.stage]} · {PROJECT_STATUSES[project.status]}</p>
                <p className="mt-2 text-xs text-gray-500 break-all">更新于 {project.updated_at || '—'}</p>
                <span className="mt-3 inline-block text-sm text-pink-400">打开项目 →</span>
              </Link>
            ))}
          </div>
        ) : !projectError && <p className="text-sm text-gray-500">还没有项目，可以新建项目或登记下方旧作品。</p>}
      </section>

      <section className="space-y-3 border-t border-gray-800 pt-5" aria-labelledby="legacy-heading">
        <div className="flex items-center justify-between">
          <h2 id="legacy-heading" className="text-lg font-semibold text-white">导入旧作品</h2>
          <button type="button" onClick={loadWorks} disabled={worksLoading} className="text-sm text-gray-400 disabled:opacity-50">刷新旧作品</button>
        </div>
        {worksError && <p role="alert" className="text-sm text-red-300">{worksError}</p>}
        {worksLoading ? <LoadingSpinner label="正在加载旧作品…" /> : works.length ? (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
            {works.map((work) => (
              <div key={work.id} className="flex items-center justify-between gap-3 p-3 rounded-lg border border-gray-800">
                <div className="min-w-0">
                  <p className="truncate text-sm text-gray-200">{workDisplayName(work)}</p>
                  <p className="truncate text-xs text-gray-500">{work.createdAt || work.id}</p>
                </div>
                <button type="button" disabled={projectBusy || projectsLoading} onClick={() => void handleRegisterWork(work)} className="shrink-0 text-sm text-pink-400 disabled:opacity-50">{projects.some((project) => project.links.work_ids.includes(work.id)) ? '打开项目' : '登记并打开'}</button>
              </div>
            ))}
          </div>
        ) : !worksError && <p className="text-sm text-gray-500">暂无旧作品。</p>}
      </section>

      <div className="border-t border-gray-800 pt-5 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h2 className="text-xl font-bold text-white">角色库</h2>
          <p className="text-sm text-gray-500 mt-0.5">
            管理角色名册、人设与参考图
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={load}
            className="p-2 rounded-lg bg-gray-800 border border-gray-700 text-gray-300 hover:text-white hover:bg-gray-700 transition-colors"
            aria-label="刷新角色列表"
          >
            <RefreshCw className="w-4 h-4" />
          </button>
          <button
            onClick={() => setModalOpen(true)}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-gradient-to-r from-pink-500 to-purple-600 text-white text-sm font-medium hover:shadow-lg hover:shadow-pink-500/30 transition-all hover-scale"
          >
            <Plus className="w-4 h-4" /> 新建角色
          </button>
        </div>
      </div>

      <div className="relative">
        <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-500" />
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="搜索角色…"
          className="w-full pl-9 pr-4 py-2.5 bg-[#1a1a23] border border-gray-800 rounded-lg text-sm text-white placeholder:text-gray-600 focus:outline-none focus:border-pink-500 transition-colors"
        />
      </div>

      {error && (
        <div className="p-3 rounded-lg bg-red-500/10 border border-red-500/30 text-sm text-red-300">
          {error}
        </div>
      )}

      {loading ? (
        <div className="py-24 flex justify-center">
          <LoadingSpinner label="正在加载角色…" size={28} />
        </div>
      ) : filtered.length === 0 ? (
        <div className="text-center py-20 rounded-xl bg-[#1a1a23] border border-dashed border-gray-800">
          <Users className="w-10 h-10 text-gray-700 mx-auto mb-3" />
          <p className="text-sm text-gray-500">
            {characters && characters.length === 0
              ? '还没有角色，先新建一个吧'
              : '没有匹配的角色'}
          </p>
          {(!characters || characters.length === 0) && (
            <button
              onClick={() => setModalOpen(true)}
              className="mt-4 inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-gray-800 text-sm text-gray-200 hover:bg-gray-700 transition-colors"
            >
              <Plus className="w-4 h-4" /> 新建角色
            </button>
          )}
        </div>
      ) : (
        <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6 gap-3">
          {filtered.map((c) => (
            <CharacterCard key={c.id} character={c} onDelete={handleDelete} />
          ))}
        </div>
      )}

      <Modal
        open={modalOpen}
        onClose={() => !creating && setModalOpen(false)}
        title="新建角色"
        size="lg"
        footer={
          <>
            <button
              onClick={() => setModalOpen(false)}
              disabled={creating}
              className="px-4 py-2 rounded-lg text-sm text-gray-300 hover:text-white hover:bg-gray-800 transition-colors"
            >
              取消
            </button>
            <button
              onClick={handleCreate}
              disabled={creating || !name.trim()}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-gradient-to-r from-pink-500 to-purple-600 text-white text-sm font-medium disabled:opacity-50 disabled:cursor-not-allowed hover:shadow-lg hover:shadow-pink-500/30 transition-all"
            >
              {creating ? <LoadingSpinner size={16} /> : <Plus className="w-4 h-4" />}
              {creating ? '正在创建…' : '创建'}
            </button>
          </>
        }
      >
        <div className="space-y-4">
          <Field label="名称 *">
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="例如：星野咲良"
              className="input"
            />
          </Field>
          <Field label="简介">
            <textarea
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              rows={2}
              placeholder="一句话说明这是个怎样的角色"
              className="input resize-none"
            />
          </Field>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Field label="性格">
              <textarea
                value={personality}
                onChange={(e) => setPersonality(e.target.value)}
                rows={3}
                placeholder="开朗、好奇、有点害羞…"
                className="input resize-none"
              />
            </Field>
            <Field label="外观">
              <textarea
                value={appearance}
                onChange={(e) => setAppearance(e.target.value)}
                rows={3}
                placeholder="粉色双马尾、蓝眼睛、水手服…"
                className="input resize-none"
              />
            </Field>
          </div>

          <div>
            <p className="text-xs font-medium text-gray-400 mb-2">配色</p>
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
              {(Object.keys(palette) as Array<keyof ColorPalette>).map((key) => (
                <ColorPicker
                  key={key}
                  label={key.charAt(0).toUpperCase() + key.slice(1)}
                  value={palette[key]}
                  onChange={(c) => setPalette((p) => ({ ...p, [key]: c }))}
                />
              ))}
            </div>
          </div>

          <p className="text-[11px] text-gray-500">
            参考图上传要等后端上传接口接通后开放。
          </p>
        </div>
      </Modal>

      <style jsx>{`
        :global(.input) {
          width: 100%;
          padding: 0.625rem 0.875rem;
          background: rgb(24 24 33);
          border: 1px solid rgb(39 39 48);
          border-radius: 0.5rem;
          color: white;
          font-size: 0.875rem;
          outline: none;
          transition: border-color 0.2s;
        }
        :global(.input:focus) {
          border-color: rgb(236 72 153);
        }
        :global(.input::placeholder) {
          color: rgb(75 85 99);
        }
      `}</style>
    </div>
  );
};

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="block">
      <span className="block text-xs font-medium text-gray-400 mb-1.5">{label}</span>
      {children}
    </label>
  );
}

export default CharactersPage;
