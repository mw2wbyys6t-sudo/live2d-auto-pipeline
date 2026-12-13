import { useCallback, useEffect, useRef, useState } from 'react';
import {
  Send,
  Mic,
  MicOff,
  Trash2,
  Volume2,
  VolumeX,
  Bot,
  Sparkles,
  Settings2,
  HelpCircle,
} from 'lucide-react';
import type { NextPage } from 'next';
import type { Character, ChatMessage, Emotion } from '../types';
import { apiClient } from '../lib/api-client';
import ChatBubble from '../components/ChatBubble';
import Modal from '../components/Modal';

const SUGGESTED_EMOTIONS: Emotion[] = [
  'neutral',
  'happy',
  'sad',
  'angry',
  'surprised',
  'shy',
  'thinking',
  'excited',
];

function uid(): string {
  return `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

const ChatPage: NextPage = () => {
  const [messages, setMessages] = useState<ChatMessage[]>([
    {
      id: 'welcome',
      role: 'assistant',
      content:
        "Hi there! I'm your Live2D companion. Ask me anything — I can help with character design, pipeline tips, or just chat. ✨",
      emotion: 'happy',
      timestamp: new Date().toISOString(),
    },
  ]);
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const [listening, setListening] = useState(false);
  const [tts, setTts] = useState(false);
  const [characters, setCharacters] = useState<Character[]>([]);
  const [characterId, setCharacterId] = useState<string | undefined>();
  const defaultPersonality = 'Cheerful, curious, and helpful. Uses casual anime expressions.';
  const [personality, setPersonality] = useState(defaultPersonality);
  const personaKey = `live2d.persona:${JSON.stringify(characterId ?? null)}`;
  const activeCharacterRef = useRef(characterId);
  activeCharacterRef.current = characterId;
  const [pageActive, setPageActive] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const memoryKey = `live2d.memory:${JSON.stringify(characterId ?? null)}`;
  const [memories, setMemories] = useState<string[]>([]);
  const [draft, setDraft] = useState('');
  const [memoryError, setMemoryError] = useState('');
  const [shareMemory, setShareMemory] = useState(false);
  const [proactive, setProactive] = useState(false);
  const [lastReminder, setLastReminder] = useState('');
  function saveMemories(next: string[]) {
    try {
      if (next.length) localStorage.setItem(memoryKey, JSON.stringify(next));
      else localStorage.removeItem(memoryKey);
      setMemories(next);
      setDraft('');
      setMemoryError('');
    } catch { setMemoryError('保存失败，请检查本地存储权限和剩余空间。'); }
  }
  useEffect(() => {
    chatAbortRef.current?.abort();
    chatAbortRef.current = null;
    setSending(false);
    setProactive(false);
    setInput('');
    setShareMemory(false);
    setDraft('');
    setMemoryError('');
    setLastReminder('');
    setMessages(prev => prev.filter(m => m.id === 'welcome'));
    try {
      const saved = JSON.parse(localStorage.getItem(memoryKey) || '[]');
      if (!Array.isArray(saved) || !saved.every(item => typeof item === 'string')) throw new Error();
      setMemories(saved);
    } catch { setMemories([]); setMemoryError('角色记忆读取失败。'); }
  }, [memoryKey]);
  useEffect(() => {
    const update = () => setPageActive(document.visibilityState === 'visible' && document.hasFocus());
    update();
    document.addEventListener('visibilitychange', update);
    window.addEventListener('focus', update);
    window.addEventListener('blur', update);
    return () => {
      document.removeEventListener('visibilitychange', update);
      window.removeEventListener('focus', update);
      window.removeEventListener('blur', update);
    };
  }, []);
  const [currentEmotion, setCurrentEmotion] = useState<Emotion>('happy');
  const recognitionRef = useRef<any>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  // 进行中的对话 SSE 流的中断句柄：离开页面时 abort，避免向已卸载组件 setState
  // 并持续占用后端连接。
  const chatAbortRef = useRef<AbortController | null>(null);

  // 卸载清理：中断未完成的 SSE 流 + 停止正在监听的语音识别，二者此前都会
  // 在页面切走后继续运行（识别器的 onresult 仍会 setState input）。
  useEffect(() => {
    return () => {
      chatAbortRef.current?.abort();
      chatAbortRef.current = null;
      try {
        recognitionRef.current?.stop();
      } catch {
        /* 识别器已停止或不支持 stop */
      }
      recognitionRef.current = null;
    };
  }, []);

  useEffect(() => {
    apiClient
      .getCharacters()
      .then((c) => {
        setCharacters(c);
        if (c.length > 0) setCharacterId(c[0].id);
      })
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    try {
      const saved = window.localStorage.getItem(personaKey);
      const legacy = characterId === undefined ? window.localStorage.getItem('live2d.persona') : null;
      setPersonality(saved ?? legacy ?? defaultPersonality);
    } catch {
      setPersonality(defaultPersonality);
    }
  }, [personaKey, characterId]);

  useEffect(() => {
    const el = scrollRef.current as (HTMLDivElement & { scrollTo?: (opts: ScrollToOptions) => void }) | null;
    if (el && typeof el.scrollTo === 'function') {
      el.scrollTo({ top: el.scrollHeight, behavior: 'smooth' });
    } else if (el) {
      // Fallback for environments without Element.scrollTo
      el.scrollTop = el.scrollHeight;
    }
  }, [messages, sending]);

  const speak = useCallback(
    (text: string) => {
      if (!tts || typeof window === 'undefined' || !('speechSynthesis' in window)) return;
      window.speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(text);
      u.rate = 1.05;
      u.pitch = 1.2;
      window.speechSynthesis.speak(u);
    },
    [tts],
  );

  const send = useCallback(async (greeting = false) => {
    const content = greeting ? '请根据当前人格和对话上下文，主动向用户发起一次简短、自然的问候。不要声称知道用户未提供的近况。' : input.trim();
    if (!content || chatAbortRef.current || (greeting && (!proactive || !pageActive || listening || input.trim() || document.visibilityState !== 'visible' || !document.hasFocus()))) return;
    const userMsg: ChatMessage = {
      id: uid(),
      role: 'user',
      content,
      timestamp: new Date().toISOString(),
    };
    const assistantId = greeting ? `reminder-${uid()}` : uid();
    const assistantMsg: ChatMessage = {
      id: assistantId,
      role: 'assistant',
      content: '',
      emotion: 'thinking',
      timestamp: new Date().toISOString(),
    };
    setMessages((prev) => greeting ? [...prev, assistantMsg] : [...prev, userMsg, assistantMsg]);
    if (greeting) setLastReminder(new Date().toLocaleString());
    setInput('');
    setSending(true);

    const controller = new AbortController();
    chatAbortRef.current = controller;

    let full = '';
    let degraded = false;
    const isCurrent = () => !controller.signal.aborted && activeCharacterRef.current === characterId;
    const onChunk = (chunk: string) => {
      full += chunk;
      // 已中断（离开页面 / 主动取消）时不再向组件写状态。
      if (!isCurrent()) return;
      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantId ? { ...m, content: full, emotion: 'thinking' } : m,
        ),
      );
    };

    try {
      const history: ChatMessage[] = [...messages, userMsg];
      const prompt = shareMemory && memories.length ? `${personality}\n用户确认的角色记忆：${JSON.stringify(memories)}` : personality;
      try {
        await apiClient.chat(history, onChunk, characterId, prompt, controller.signal);
        if (!full.trim()) throw new Error('Empty response');
      } catch {
        if (!isCurrent()) return;
        degraded = true;
        const notice = greeting
          ? '【主动问候降级】对话服务请求失败或未返回内容。可稍后手动重试，本次未生成完整 AI 问候。'
          : '【对话降级】对话服务请求失败或未返回内容。你的消息已记录，可稍后重新发送。';
        onChunk(`${full ? '\n\n' : ''}${notice}`);
      }
      if (!isCurrent()) return;
      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantId
            ? { ...m, emotion: degraded ? 'sad' : detectEmotion(full) || 'happy' }
            : m,
        ),
      );
      setCurrentEmotion(degraded ? 'sad' : detectEmotion(full) || 'happy');
      if (!degraded) speak(full);
    } catch (err) {
      if (!isCurrent()) return;
      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantId
            ? {
                ...m,
                content: err instanceof Error ? err.message : 'Something went wrong',
                emotion: 'sad',
              }
            : m,
        ),
      );
    } finally {
      if (chatAbortRef.current === controller) {
        chatAbortRef.current = null;
        if (isCurrent()) setSending(false);
      }
    }
  }, [input, messages, characterId, personality, speak, shareMemory, memories, proactive, pageActive, listening]);

  useEffect(() => {
    if (!proactive || !pageActive || sending || listening || settingsOpen || input || messages.at(-1)?.id.startsWith('reminder-')) return;
    const timer = window.setTimeout(() => { void send(true); }, 300000);
    return () => window.clearTimeout(timer);
  }, [proactive, pageActive, sending, listening, settingsOpen, input, messages, send]);

  const onKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      send();
    }
  };

  const toggleVoice = () => {
    const SR =
      (typeof window !== 'undefined' &&
        ((window as any).SpeechRecognition || (window as any).webkitSpeechRecognition)) ||
      null;
    if (!SR) {
      alert('Speech recognition not supported in this browser');
      return;
    }
    if (listening) {
      recognitionRef.current?.stop();
      setListening(false);
      return;
    }
    const rec = new SR();
    rec.continuous = false;
    rec.interimResults = false;
    rec.lang = 'en-US';
    rec.onresult = (event: any) => {
      const text = event.results[0][0].transcript;
      setInput((prev) => (prev ? prev + ' ' : '') + text);
    };
    rec.onend = () => setListening(false);
    rec.onerror = () => setListening(false);
    rec.start();
    recognitionRef.current = rec;
    setListening(true);
  };

  const clearChat = () => {
    chatAbortRef.current?.abort();
    chatAbortRef.current = null;
    setSending(false);
    setMessages([
      {
        id: uid(),
        role: 'assistant',
        content: 'Conversation cleared. What would you like to talk about?',
        emotion: 'happy',
        timestamp: new Date().toISOString(),
      },
    ]);
  };

  const currentCharacter = Array.isArray(characters) ? characters.find((c) => c.id === characterId) : undefined;

  return (
    <div className="animate-fade-in">
      <div className="flex items-center justify-between mb-4 flex-wrap gap-2">
        <div>
          <h1 className="text-2xl font-bold text-white flex items-center gap-2">
            <Sparkles className="w-6 h-6 text-pink-400" /> AI Chat
          </h1>
          <p className="text-sm text-gray-500 mt-0.5">
            Conversation with emotion-aware responses and TTS
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={() => setTts((t) => !t)}
            className={`inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs border transition-colors ${
              tts
                ? 'bg-emerald-500/10 border-emerald-500/40 text-emerald-300'
                : 'bg-gray-800 border-gray-700 text-gray-300'
            }`}
          >
            {tts ? <Volume2 className="w-3.5 h-3.5" /> : <VolumeX className="w-3.5 h-3.5" />}
            TTS
          </button>
          <button
            onClick={() => setSettingsOpen(true)}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs bg-gray-800 border border-gray-700 text-gray-300 hover:bg-gray-700"
          >
            <Settings2 className="w-3.5 h-3.5" /> Persona
          </button>
          <button
            onClick={clearChat}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs bg-red-500/10 border border-red-500/30 text-red-300 hover:bg-red-500/20"
          >
            <Trash2 className="w-3.5 h-3.5" /> Clear
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-[1fr_280px] gap-4">
        {/* Chat */}
        <div className="bg-[#1a1a23] border border-gray-800 rounded-xl flex flex-col h-[calc(100vh-220px)] min-h-[500px] overflow-hidden">
          {/* Character header */}
          <div className="px-4 py-3 border-b border-gray-800 flex items-center gap-3">
            <div className="relative">
              {currentCharacter?.thumbnailUrl ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img
                  src={currentCharacter.thumbnailUrl}
                  alt=""
                  className="w-10 h-10 rounded-full object-cover border-2 border-pink-500/40"
                />
              ) : (
                <div className="w-10 h-10 rounded-full bg-gradient-to-br from-pink-500 to-purple-600 flex items-center justify-center">
                  <Bot className="w-5 h-5 text-white" />
                </div>
              )}
              <span
                className={`absolute -bottom-0.5 -right-0.5 w-3 h-3 rounded-full border-2 border-[#1a1a23] ${emotionDotColor(
                  currentEmotion,
                )}`}
              />
            </div>
            <div className="flex-1 min-w-0">
              <p className="text-sm font-semibold text-white truncate">
                {currentCharacter?.name || 'Assistant'}
              </p>
              <p className="text-[11px] text-gray-500 capitalize flex items-center gap-1">
                <span className={`w-1.5 h-1.5 rounded-full ${emotionDotColor(currentEmotion)}`} />
                Feeling {currentEmotion}
              </p>
            </div>
            <select
              value={characterId || ''}
              disabled={sending || listening}
              onChange={(e) => setCharacterId(e.target.value || undefined)}
              className="px-2.5 py-1.5 bg-gray-900 border border-gray-700 rounded-md text-xs text-white focus:outline-none focus:border-pink-500"
            >
              <option value="">Default assistant</option>
              {characters.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </div>

          {/* Messages */}
          <div ref={scrollRef} className="flex-1 overflow-y-auto p-4 space-y-4">
            {messages.map((m) => (
              <ChatBubble
                key={m.id}
                message={m}
                characterName={currentCharacter?.name || 'Assistant'}
                avatarUrl={currentCharacter?.thumbnailUrl}
              />
            ))}
          </div>

          {/* Emotion quick-select */}
          <div className="px-4 py-2 border-t border-gray-800 flex gap-1 overflow-x-auto">
            {SUGGESTED_EMOTIONS.map((em) => (
              <button
                key={em}
                onClick={() => setCurrentEmotion(em)}
                className={`shrink-0 px-2.5 py-1 rounded-full text-[10px] border capitalize transition-colors ${
                  currentEmotion === em
                    ? 'bg-pink-500/20 border-pink-500/50 text-pink-300'
                    : 'bg-gray-900 border-gray-800 text-gray-500 hover:text-gray-300'
                }`}
              >
                {em}
              </button>
            ))}
          </div>

          {/* Input */}
          <div className="p-3 border-t border-gray-800 flex items-end gap-2">
            <button
              onClick={toggleVoice}
              className={`p-2.5 rounded-lg transition-colors ${
                listening
                  ? 'bg-red-500/20 text-red-300 animate-pulse'
                  : 'bg-gray-800 text-gray-400 hover:text-white hover:bg-gray-700'
              }`}
              aria-label="Voice input"
            >
              {listening ? <MicOff className="w-4 h-4" /> : <Mic className="w-4 h-4" />}
            </button>
            <textarea
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={onKeyDown}
              rows={1}
              placeholder="Type a message…  (Enter to send, Shift+Enter for newline)"
              className="flex-1 resize-none px-3 py-2.5 bg-gray-900 border border-gray-700 rounded-lg text-sm text-white placeholder:text-gray-600 focus:outline-none focus:border-pink-500 max-h-32"
            />
            <button
              onClick={() => { void send(); }}
              disabled={!input.trim() || sending}
              className="p-2.5 rounded-lg bg-gradient-to-r from-pink-500 to-purple-600 text-white disabled:opacity-50 disabled:cursor-not-allowed hover:shadow-lg hover:shadow-pink-500/30 transition-all"
              aria-label="Send"
            >
              <Send className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Side panel */}
        <div className="space-y-3">
          <div className="bg-[#1a1a23] border border-gray-800 rounded-xl p-4">
            <p className="text-xs font-medium text-gray-400 mb-3 flex items-center gap-1.5">
              <HelpCircle className="w-3.5 h-3.5" /> Voice commands
            </p>
            <ul className="space-y-1.5 text-[11px] text-gray-500">
              <li>• Tap mic and speak — we transcribe for you</li>
              <li>• TTS reads responses aloud</li>
              <li>• Emotions are detected & shown on avatar</li>
              <li>• Switch characters via the dropdown</li>
            </ul>
          </div>

          <div className="bg-[#1a1a23] border border-gray-800 rounded-xl p-4">
            <p className="text-xs font-medium text-gray-400 mb-3">Mood log</p>
            <div className="space-y-1.5">
              {SUGGESTED_EMOTIONS.slice(0, 5).map((em) => (
                <div key={em} className="flex items-center justify-between text-xs">
                  <span className="text-gray-400 capitalize flex items-center gap-2">
                    <span className={`w-2 h-2 rounded-full ${emotionDotColor(em)}`} />
                    {em}
                  </span>
                  <span className="text-gray-600 font-mono">
                    {em === currentEmotion ? 'now' : '—'}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>

      <Modal
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        title="Persona settings"
        size="md"
        footer={
          <button
            onClick={() => setSettingsOpen(false)}
            className="px-4 py-2 rounded-lg bg-gradient-to-r from-pink-500 to-purple-600 text-white text-sm font-medium"
          >
            Done
          </button>
        }
      >
        <label className="block">
          <span className="block text-xs font-medium text-gray-400 mb-2">Personality prompt</span>
          <textarea
            value={personality}
            onChange={(e) => {
              const next = e.target.value;
              setPersonality(next);
              try {
                window.localStorage.setItem(personaKey, next);
              } catch {
                /* 存不下时仅当前会话生效 */
              }
            }}
            rows={5}
            className="w-full px-3 py-2 bg-gray-900 border border-gray-700 rounded-lg text-sm text-white focus:outline-none focus:border-pink-500 resize-none"
          />
          <p className="mt-2 text-[11px] text-gray-500">
            This system prompt shapes how the assistant responds.
          </p>
        </label>
        <section className="mt-4 space-y-2 text-sm">
          <h3>本机角色记忆（{memories.length}/20）</h3>
          <div className="max-h-32 overflow-auto">{memories.map((text, i) => <div className="flex justify-between gap-2" key={i}><span className="break-all">{text}</span><button className="shrink-0" onClick={() => saveMemories(memories.filter((_, n) => i !== n))}>删除</button></div>)}</div>
          <input className="field w-full" aria-label="新增记忆" maxLength={200} value={draft} onChange={e => setDraft(e.target.value)} />
          <button className="btn-soft" disabled={!draft.trim() || memories.length >= 20} onClick={() => saveMemories([...memories, draft.trim()])}>添加记忆</button>
          {memoryError && <p role="alert">{memoryError}</p>}
          <label className="block"><input type="checkbox" checked={shareMemory} onChange={e => setShareMemory(e.target.checked)} /> 本次会话将记忆随消息发送给对话服务</label>
          <label className="block"><input type="checkbox" checked={proactive} onChange={e => setProactive(e.target.checked)} /> 空闲 5 分钟主动问候一次（调用 AI 对话服务，默认关闭，切换角色后需重新开启）</label>
          <p className="text-xs text-gray-500">开启后会发送当前人格和对话上下文，仅在本页前台空闲时自动请求。角色记忆仍需上方单独同意。</p>
          <button className="btn-soft" disabled={!proactive || sending || listening || !!input.trim() || !pageActive} onClick={() => { void send(true); }}>立即问候</button>
          {lastReminder && <p>最近问候 {lastReminder}</p>}
        </section>
      </Modal>
    </div>
  );
};

function emotionDotColor(emotion: Emotion): string {
  switch (emotion) {
    case 'happy':
    case 'excited':
      return 'bg-emerald-400';
    case 'sad':
      return 'bg-blue-400';
    case 'angry':
      return 'bg-red-400';
    case 'surprised':
      return 'bg-amber-400';
    case 'shy':
      return 'bg-pink-400';
    case 'thinking':
      return 'bg-purple-400';
    default:
      return 'bg-gray-400';
  }
}

function detectEmotion(text: string): Emotion | null {
  const lower = text.toLowerCase();
  if (/haha|lol|yay|!{2,}|\bhap|great|awesome|love/.test(lower)) return 'happy';
  if (/\?{2,}|whoa|wow|really\?/.test(lower)) return 'surprised';
  if (/sad|sorry|unfortunately|can't/.test(lower)) return 'sad';
  if (/angry|mad|hate|frustrat/.test(lower)) return 'angry';
  if (/blush|shy|embarrass/.test(lower)) return 'shy';
  if (/maybe|think|consider|perhaps/.test(lower)) return 'thinking';
  return null;
}

export default ChatPage;
