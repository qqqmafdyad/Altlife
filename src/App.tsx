import { CSSProperties, FormEvent, ReactNode, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Archive, BookOpen, ChevronRight, Clipboard, Copy, Download, FileSearch, HeartPulse, Link2, Lock, LogOut, Mail, PenLine, RefreshCw, RotateCcw, Search, Send, Settings, Share2, Shield, Swords, Trash2, User, UserCog, X } from 'lucide-react';
import { archiveAdminLife, bindEmail, commitCustomChoiceStream, createAdminUser, createLifeShare, createLifeStream, createRoom, deleteAdminLife, deleteAdminUser, getActiveRoom, getAdminLife, getAdminModelUsage, getAdminRequestLogs, getAdminSettings, getCaptcha, getLife, getLifeShare, getMe, getModelTier, getMyStats, getReport, getRoom, getSharedLife, getSharedReport, getSharedTimeline, getTimeline, guestLogin, joinRoom, leaveRoom, listAdminLives, listAdminModels, listAdminUsers, listMyLives, login, logout, parseCustomChoice, register, renameLife, resendActivation, reviveAdminLife, revokeLifeShare, setModelTier as saveModelTier, setRoomReady, submitChoiceStream, unarchiveAdminLife, updateAdminLife, updateAdminModel, updateAdminSettings, updateAdminUser, updateUsername } from './api';
import type { AdminLifeSummary, AdminLifeUpdate, AdminModelConfig, AdminModelConfigUpdate, AdminModelUsageSummary, AdminUser, AdminUserCreate, AdminUserUpdate, AnnualTurn, CaptchaData, Choice, CustomChoicePreview, DeliveredFutureLetter, Life, LifeCreate, LifeReport, LifeShareInfo, LifeSnapshot, LifeSummary, MeStats, ModelTier, ModelTierStatus, PublicAnnualTurn, PublicLifeSnapshot, PublicTimelineResponse, RenameResult, RequestLogsResponse, RoomMemberInfo, RoomState, SealedFutureLetterNotice, SiteSettings, SiteSettingsUpdate, TimelineResponse, UserProfile } from './types';

const attrLabels: Record<string, string> = {
  health: '健康',
  mental: '精神',
  wealth: '财富',
  education: '教育',
  career: '事业',
  social: '社交',
  family: '家庭',
  reputation: '声誉',
  creativity: '创造力',
  discipline: '纪律',
  freedom: '自由',
  regret: '遗憾',
  risk: '风险'
};

const categoryLabels: Record<Choice['category'], string> = {
  stable: '稳定',
  adventure: '冒险',
  avoidance: '逃避',
  relationship: '关系',
  self: '自我',
  black_swan: '黑天鹅'
};

const tierLabels: Record<ModelTier, string> = {
  low: '低级',
  mid: '中级',
  high: '高级',
  diffusion: '⚡️快速⚡️',
  ultra: '超高级',
  router: '智能路由'
};

const quotaTierSet = new Set<ModelTier>(['high', 'ultra']);
const betaTierSet = new Set<ModelTier>(['diffusion', 'ultra', 'router']);

const defaultProfile: LifeCreate = {
  name: '眠帆',
  birth_year: 2005,
  birth_place: '普通小城市',
  gender: 'unspecified',
  family_structure: 'original',
  family_economy: 'ordinary',
  family_relationship: 'average',
  personality: ['稳妥'],
  talents: ['想象力'],
  weaknesses: ['拖延'],
  world_style: 'realistic',
  difficulty: 'normal'
};

const chips = {
  personality: ['稳妥', '好奇', '敏感', '理性', '乐观', '孤僻'],
  talents: ['想象力', '逻辑', '学习', '运动', '表达', '耐力'],
  weaknesses: ['拖延', '冲动', '孤独', '敏感', '社交迟钝', '摇摆']
};

type View = 'create' | 'year' | 'timeline' | 'death' | 'report' | 'admin' | 'room';
type SharedView = 'year' | 'timeline' | 'death' | 'report';
type ChoiceTransitionPhase = 'fading' | 'centering' | 'waiting' | 'docking';
type ChoiceTransitionRect = { left: number; top: number; width: number; height: number };
type ChoiceTransition = { choice: Choice; phase: ChoiceTransitionPhase; sourceRect: ChoiceTransitionRect; targetRect: ChoiceTransitionRect | null };
type ChoiceTransitionView = { selectedId: string; phase: ChoiceTransitionPhase } | null;

const choiceFadeMs = 190;
const choiceCenterMs = 560;
const choiceMinimumWaitMs = 320;
const choiceDockMs = 620;

function rectFromElement(element: HTMLElement): ChoiceTransitionRect {
  const rect = element.getBoundingClientRect();
  return { left: rect.left, top: rect.top, width: rect.width, height: rect.height };
}

function wait(ms: number) {
  return new Promise((resolve) => window.setTimeout(resolve, ms));
}

type GenerationDraft = {
  news: { category?: string; title?: string; summary?: string }[];
  localChange?: { title?: string; description?: string };
  personalEvent?: string;
  yearJournal?: string;
  choices: { category?: Choice['category']; title?: string; description?: string; gain?: string; cost?: string }[];
};

function extractStringValue(source: string, key: string, startAt = 0): { value: string; end: number } | null {
  const keyIndex = source.indexOf(`"${key}"`, startAt);
  if (keyIndex < 0) return null;
  const colonIndex = source.indexOf(':', keyIndex);
  if (colonIndex < 0) return null;
  const quoteIndex = source.indexOf('"', colonIndex + 1);
  if (quoteIndex < 0) return null;
  let value = '';
  let escaping = false;
  for (let index = quoteIndex + 1; index < source.length; index += 1) {
    const char = source[index];
    if (escaping) {
      value += char === 'n' ? ' ' : char;
      escaping = false;
      continue;
    }
    if (char === '\\') {
      escaping = true;
      continue;
    }
    if (char === '"') return { value, end: index + 1 };
    value += char;
  }
  return value ? { value, end: source.length } : null;
}

function extractObjects(source: string, arrayKey: string, limit: number) {
  const arrayIndex = source.indexOf(`"${arrayKey}"`);
  if (arrayIndex < 0) return [];
  const arrayStart = source.indexOf('[', arrayIndex);
  if (arrayStart < 0) return [];
  const objects: string[] = [];
  let depth = 0;
  let objectStart = -1;
  let inString = false;
  let escaping = false;
  for (let index = arrayStart + 1; index < source.length && objects.length < limit; index += 1) {
    const char = source[index];
    if (escaping) {
      escaping = false;
      continue;
    }
    if (char === '\\') {
      escaping = true;
      continue;
    }
    if (char === '"') {
      inString = !inString;
      continue;
    }
    if (inString) continue;
    if (char === '{') {
      if (depth === 0) objectStart = index;
      depth += 1;
    }
    if (char === '}') {
      depth -= 1;
      if (depth === 0 && objectStart >= 0) objects.push(source.slice(objectStart, index + 1));
    }
    if (char === ']' && depth === 0) break;
  }
  if (depth > 0 && objectStart >= 0 && objects.length < limit) objects.push(source.slice(objectStart));
  return objects;
}

function extractGenerationDraft(buffer: string): GenerationDraft {
  const news = extractObjects(buffer, 'world_news', 3).map((item) => ({
    category: extractStringValue(item, 'category')?.value,
    title: extractStringValue(item, 'title')?.value,
    summary: extractStringValue(item, 'summary')?.value
  }));
  const localIndex = buffer.indexOf('"local_change"');
  const localSource = localIndex >= 0 ? buffer.slice(localIndex) : '';
  const choices = extractObjects(buffer, 'choices', 6).map((item) => ({
    category: extractStringValue(item, 'category')?.value as Choice['category'] | undefined,
    title: extractStringValue(item, 'title')?.value,
    description: extractStringValue(item, 'description')?.value,
    gain: extractStringValue(item, 'potential_gain')?.value,
    cost: extractStringValue(item, 'potential_cost')?.value
  }));
  return {
    news,
    localChange: localSource ? {
      title: extractStringValue(localSource, 'title')?.value,
      description: extractStringValue(localSource, 'description')?.value
    } : undefined,
    personalEvent: extractStringValue(buffer, 'personal_event')?.value,
    yearJournal: extractStringValue(buffer, 'year_journal')?.value,
    choices
  };
}

function App() {
  const shareToken = window.location.pathname.match(/^\/share\/([^/]+)$/)?.[1] ?? null;
  const [user, setUser] = useState<UserProfile | null>(null);
  const [savedLives, setSavedLives] = useState<LifeSummary[]>([]);
  const [authLoading, setAuthLoading] = useState(true);
  const [snapshot, setSnapshot] = useState<LifeSnapshot | null>(null);
  const [view, setView] = useState<View>('create');
  const [timeline, setTimeline] = useState<TimelineResponse | null>(null);
  const [report, setReport] = useState<LifeReport | null>(null);
  const [sharedSnapshot, setSharedSnapshot] = useState<PublicLifeSnapshot | null>(null);
  const [sharedTimeline, setSharedTimeline] = useState<PublicTimelineResponse | null>(null);
  const [sharedReport, setSharedReport] = useState<LifeReport | null>(null);
  const [sharedView, setSharedView] = useState<SharedView>('year');
  const [shareLinks, setShareLinks] = useState<Record<string, LifeShareInfo | null>>({});
  const [modelTier, setModelTier] = useState<ModelTierStatus | null>(null);
  const [adminUsers, setAdminUsers] = useState<AdminUser[] | null>(null);
  const [adminLives, setAdminLives] = useState<AdminLifeSummary[] | null>(null);
  const [adminModels, setAdminModels] = useState<AdminModelConfig[] | null>(null);
  const [adminModelUsage, setAdminModelUsage] = useState<AdminModelUsageSummary | null>(null);
  const [adminLifeDetail, setAdminLifeDetail] = useState<LifeSnapshot | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [streamStatus, setStreamStatus] = useState('');
  const [streamBuffer, setStreamBuffer] = useState('');
  const [streamDiffusing, setStreamDiffusing] = useState(false);
  const [sealedNotice, setSealedNotice] = useState<SealedFutureLetterNotice | null>(null);
  const [deliveredLetters, setDeliveredLetters] = useState<DeliveredFutureLetter[]>([]);
  const [choiceTransition, setChoiceTransition] = useState<ChoiceTransition | null>(null);
  const [activationPending, setActivationPending] = useState<string | null>(null);
  const [activationSuccess, setActivationSuccess] = useState(false);
  const [adminSettings, setAdminSettings] = useState<SiteSettings | null>(null);
  const [loginPromptOpen, setLoginPromptOpen] = useState(false);
  const [accountOpen, setAccountOpen] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [activeRoom, setActiveRoom] = useState<RoomState | null>(null);
  const [roomOpponentSnapshot, setRoomOpponentSnapshot] = useState<PublicLifeSnapshot | null>(null);
  const [sessionToken, setSessionToken] = useState<string | null>(null);
  const [roomInviteCode, setRoomInviteCode] = useState('');
  const roomWsRef = useRef<WebSocket | null>(null);
  const dossierRef = useRef<HTMLDivElement | null>(null);
  const mobileDossierRef = useRef<HTMLDivElement | null>(null);
  const busyCountRef = useRef(0);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    if (params.get('activated') === '1') {
      setActivationSuccess(true);
      window.history.replaceState({}, '', window.location.pathname);
    }
    const roomInviteParam = params.get('room');
    if (shareToken) {
      getSharedLife(shareToken)
        .then((result) => {
          setSharedSnapshot(result);
          setSharedView(result.life.is_alive ? 'year' : 'death');
        })
        .catch((err) => setError(err instanceof Error ? err.message : '分享链接无法打开'))
        .finally(() => setAuthLoading(false));
      return;
    }
    getMe()
      .then(async (result) => {
        if (result.session_token) setSessionToken(result.session_token);
        setUser(result.user);
        const promises: Promise<unknown>[] = [refreshLives(), refreshModelTier()];
        if (roomInviteParam && !result.user.is_guest) {
          promises.push(
            joinRoom(roomInviteParam)
              .then((room) => {
                setActiveRoom(room);
                setView('room');
              })
              .catch(() => undefined)
          );
          window.history.replaceState({}, '', window.location.pathname);
        }
        return Promise.all(promises);
      })
      .catch(() => setUser(null))
      .finally(() => setAuthLoading(false));
  }, [shareToken]);

  function resetStream(status = '') {
    setStreamStatus(status);
    setStreamBuffer('');
    setStreamDiffusing(false);
  }

  const activeRoomIdRef = useRef<string | null>(null);
  const activeRoomStatusRef = useRef<string | null>(null);
  const sessionTokenRef = useRef<string | null>(null);
  activeRoomIdRef.current = activeRoom?.id ?? null;
  activeRoomStatusRef.current = activeRoom?.status ?? null;
  sessionTokenRef.current = sessionToken;

  useEffect(() => {
    if (!activeRoom || activeRoom.status === 'finished') {
      if (roomWsRef.current) {
        roomWsRef.current.close();
        roomWsRef.current = null;
      }
      return;
    }
    let destroyed = false;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;

    function connect() {
      if (destroyed) return;
      const roomId = activeRoomIdRef.current;
      const status = activeRoomStatusRef.current;
      const token = sessionTokenRef.current;
      if (!roomId || status === 'finished') return;
      const proto = window.location.protocol === 'https:' ? 'wss' : 'ws';
      const host = window.location.host;
      const tokenParam = token ? `?token=${encodeURIComponent(token)}` : '';
      const wsUrl = `${proto}://${host}/api/rooms/${roomId}/ws${tokenParam}`;
      const ws = new WebSocket(wsUrl);
      roomWsRef.current = ws;
      ws.onmessage = (e) => {
        try {
          const evt = JSON.parse(e.data as string);
          if (evt.type === 'room_update') setActiveRoom(evt.payload as RoomState);
          if (evt.type === 'opponent_turn') setRoomOpponentSnapshot(evt.payload as PublicLifeSnapshot);
        } catch { /* ignore */ }
      };
      ws.onclose = () => {
        roomWsRef.current = null;
        if (!destroyed && activeRoomStatusRef.current !== 'finished') {
          // Reconnect and refresh state so we don't miss broadcasts that arrived while disconnected
          reconnectTimer = setTimeout(() => {
            getRoom(activeRoomIdRef.current!).then(r => setActiveRoom(r)).catch(() => {});
            connect();
          }, 2000);
        }
      };
    }

    connect();
    return () => {
      destroyed = true;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      if (roomWsRef.current) {
        roomWsRef.current.close();
        roomWsRef.current = null;
      }
    };
  }, [activeRoom?.id, activeRoom?.status, sessionToken]);

  useEffect(() => {
    if (!activeRoom || activeRoom.status !== 'in_progress' || !user) return;
    const myMember = activeRoom.members.find(m => m.user_id === user.id);
    if (!myMember?.life_id) return;
    if (snapshot?.life.id === myMember.life_id) return;
    getLife(myMember.life_id).then(snap => absorbSnapshot(snap)).catch(() => {});
  }, [activeRoom?.status, activeRoom?.id, snapshot?.life.id, user?.id]);

  function streamHandlers() {
    return {
      onStatus: setStreamStatus,
      onChunk: (chunk: string) => setStreamBuffer((prev) => `${prev}${chunk}`),
      onDiffusion: (content: string) => {
        setStreamDiffusing(true);
        setStreamBuffer(content);
      }
    };
  }

  function absorbSnapshot(result: LifeSnapshot) {
    setSnapshot(result);
    setSealedNotice(result.new_letter_notice ?? null);
    setDeliveredLetters(result.due_letters ?? []);
  }

  async function refreshLives() {
    const lives = await listMyLives();
    setSavedLives(lives);
    const entries = await Promise.all(lives.map(async (life) => {
      try {
        return [life.id, await getLifeShare(life.id)] as const;
      } catch {
        return [life.id, null] as const;
      }
    }));
    setShareLinks(Object.fromEntries(entries));
    return lives;
  }

  async function refreshModelTier() {
    const status = await getModelTier();
    setModelTier(status);
    return status;
  }

  async function onModelTierChange(tier: ModelTier) {
    const status = await guarded(() => saveModelTier(tier));
    if (status) setModelTier(status);
  }

  async function refreshAfterGeneration() {
    await Promise.all([refreshLives(), refreshModelTier()]);
  }

  async function guarded<T>(action: () => Promise<T>): Promise<T | undefined> {
    busyCountRef.current += 1;
    setBusy(true);
    setError(null);
    try {
      return await action();
    } catch (err) {
      setError(err instanceof Error ? err.message : '未知错误');
    } finally {
      busyCountRef.current -= 1;
      if (busyCountRef.current === 0) {
        setBusy(false);
      }
    }
  }

  async function onAuth(action: 'login' | 'register', fields: { identifier?: string; username?: string; password: string; email?: string; captcha_id?: string; captcha_answer?: string }) {
    const result = await guarded(() => {
      if (action === 'login') {
        return login(fields.identifier ?? fields.username ?? '', fields.password);
      }
      return register(fields.username ?? '', fields.password, fields.email ?? '', fields.captcha_id ?? '', fields.captcha_answer ?? '');
    });
    if (result) {
      if (result.session_token) setSessionToken(result.session_token);
      setUser(result.user);
      setLoginPromptOpen(false);
      setActivationPending(null);
      setActivationSuccess(false);
      setSnapshot(null);
      setTimeline(null);
      setReport(null);
      setView('create');
      await refreshAfterGeneration();
    }
  }

  async function onGuestLogin() {
    const result = await guarded(() => guestLogin());
    if (result) {
      if (result.session_token) setSessionToken(result.session_token);
      setUser(result.user);
      setLoginPromptOpen(false);
      await refreshAfterGeneration();
    }
  }

  async function onLogout() {
    await guarded(async () => {
      await logout();
      setUser(null);
      setSavedLives([]);
      setAdminUsers(null);
      setAdminLives(null);
      setAdminModels(null);
      setSnapshot(null);
      setTimeline(null);
      setReport(null);
      setModelTier(null);
      setView('create');
    });
  }

  async function onLoadLife(lifeId: string) {
    const result = await guarded(() => getLife(lifeId));
    if (result) {
      absorbSnapshot(result);
      setTimeline(null);
      setReport(null);
      setView(result.life.is_alive ? 'year' : 'death');
      resetStream();
      if (shareLinks[lifeId] === undefined) {
        getLifeShare(lifeId)
          .then((share) => setShareLinks((prev) => ({ ...prev, [lifeId]: share })))
          .catch(() => undefined);
      }
    }
  }

  async function onCreateShare(lifeId: string) {
    const result = await guarded(() => createLifeShare(lifeId));
    if (result) setShareLinks((prev) => ({ ...prev, [lifeId]: result }));
  }

  async function onRevokeShare(lifeId: string) {
    const result = await guarded(() => revokeLifeShare(lifeId));
    if (result) setShareLinks((prev) => ({ ...prev, [lifeId]: null }));
  }

  async function copyShareLink(share: LifeShareInfo) {
    const url = new URL(share.share_path, window.location.origin).toString();
    await navigator.clipboard.writeText(url);
  }

  async function openSharedTimeline() {
    if (!shareToken) return;
    const result = await guarded(() => getSharedTimeline(shareToken));
    if (result) {
      setSharedTimeline(result);
      setSharedView('timeline');
    }
  }

  async function openSharedReport() {
    if (!shareToken) return;
    const result = await guarded(() => getSharedReport(shareToken));
    if (result) {
      setSharedReport(result);
      setSharedView('report');
    }
  }

  async function onCreated(profile: LifeCreate) {
    const result = await guarded(() => createLifeStream(profile, streamHandlers()));
    if (result) {
      absorbSnapshot(result);
      setTimeline(null);
      setReport(null);
      setView('year');
      resetStream();
      await refreshAfterGeneration();
    }
  }

  function getDossierRect() {
    const visibleDossier = dossierRef.current && window.getComputedStyle(dossierRef.current).display !== 'none' ? dossierRef.current : null;
    const target = visibleDossier ?? mobileDossierRef.current;
    return target ? rectFromElement(target) : null;
  }

  async function finishChoiceTransition(result: LifeSnapshot) {
    const targetRect = getDossierRect();
    setChoiceTransition((prev) => prev ? { ...prev, phase: 'docking', targetRect } : prev);
    await wait(choiceDockMs);
    absorbSnapshot(result);
    setTimeline(null);
    setView(result.life.is_alive ? 'year' : 'death');
    resetStream();
    setChoiceTransition(null);
    await refreshAfterGeneration();
  }

  async function runChoiceTransition(choice: Choice, source: HTMLElement | null, action: () => Promise<LifeSnapshot>) {
    if (choiceTransition || !snapshot) return;
    const fallbackWidth = Math.min(window.innerWidth - 32, 340);
    const sourceRect = source ? rectFromElement(source) : { left: (window.innerWidth - fallbackWidth) / 2, top: window.innerHeight * 0.28, width: fallbackWidth, height: 270 };
    const startedAt = performance.now();
    setChoiceTransition({ choice, phase: 'fading', sourceRect, targetRect: null });
    const resultPromise = guarded(action);
    await wait(choiceFadeMs);
    setChoiceTransition((prev) => prev ? { ...prev, phase: 'centering' } : prev);
    const result = await resultPromise;
    if (!result) {
      setChoiceTransition(null);
      resetStream();
      return;
    }
    const elapsed = performance.now() - startedAt;
    await wait(Math.max(0, choiceFadeMs + choiceCenterMs + choiceMinimumWaitMs - elapsed));
    setChoiceTransition((prev) => prev ? { ...prev, phase: 'waiting' } : prev);
    await finishChoiceTransition(result);
  }

  async function onChoice(choice: Choice, source: HTMLElement | null) {
    if (!snapshot) return;
    resetStream(`正在推演“${choice.title}”之后的一年...`);
    const lifeId = snapshot.life.id;
    await runChoiceTransition(choice, source, () => submitChoiceStream(lifeId, choice.id, streamHandlers()));
  }

  async function onCustomCommit(choice: Choice, source: HTMLElement | null) {
    if (!snapshot) return;
    resetStream(`正在推演自定义选择“${choice.title}”...`);
    const lifeId = snapshot.life.id;
    await runChoiceTransition(choice, source, () => commitCustomChoiceStream(lifeId, choice, streamHandlers()));
  }

  async function onRename(newName: string) {
    if (!snapshot) return null;
    const lifeId = snapshot.life.id;
    const result = await guarded(() => renameLife(lifeId, newName));
    if (result) {
      absorbSnapshot(result.snapshot);
      setTimeline(null);
      await refreshModelTier();
    }
    return result ?? null;
  }

  async function openTimeline() {
    if (!snapshot) return;
    const result = await guarded(() => getTimeline(snapshot.life.id));
    if (result) {
      setTimeline(result);
      setView('timeline');
    }
  }

  async function openAdmin() {
    const result = await guarded(() => Promise.all([listAdminUsers(), listAdminLives(), listAdminModels(), getAdminModelUsage(), getAdminSettings()]));
    if (result) {
      const [users, lives, models, usage, settings] = result;
      setAdminUsers(users);
      setAdminLives(lives);
      setAdminModels(models);
      setAdminModelUsage(usage);
      setAdminSettings(settings);
      setView('admin');
    }
  }

  async function loadAdminLives(userId?: string, includeArchived = true) {
    const result = await guarded(() => listAdminLives(userId, includeArchived));
    if (result) setAdminLives(result);
  }

  async function syncAdminLife(snapshotResult: LifeSnapshot) {
    const life = snapshotResult.life;
    const target = adminLives?.find((item) => item.id === life.id);
    setAdminLifeDetail(snapshotResult);
    setAdminLives((prev) => prev?.map((item) => item.id === life.id ? { ...item, name: life.profile.name, birth_year: life.profile.birth_year, current_year: life.current_year, age: life.age, is_alive: life.is_alive } : item) ?? null);
    if (target?.user_id === user?.id) {
      const refreshed = await guarded(() => listMyLives());
      if (refreshed) setSavedLives(refreshed);
    }
    if (snapshot?.life.id === life.id) {
      absorbSnapshot(snapshotResult);
      setTimeline(null);
      setReport(null);
      if (life.is_alive && view === 'death') setView('year');
    }
  }

  async function onAdminLifeOpen(lifeId: string) {
    const result = await guarded(() => getAdminLife(lifeId));
    if (result) setAdminLifeDetail(result);
  }

  async function onAdminLifeUpdate(lifeId: string, payload: AdminLifeUpdate) {
    const result = await guarded(() => updateAdminLife(lifeId, payload));
    if (result) await syncAdminLife(result);
  }

  async function onAdminLifeRevive(lifeId: string) {
    const result = await guarded(() => reviveAdminLife(lifeId));
    if (result) await syncAdminLife(result);
  }

  async function onAdminLifeArchive(lifeId: string, archived: boolean) {
    const result = await guarded(() => archived ? archiveAdminLife(lifeId) : unarchiveAdminLife(lifeId));
    if (result) {
      setAdminLives((prev) => prev?.map((item) => item.id === result.id ? result : item) ?? [result]);
      if (result.user_id === user?.id) {
        const refreshed = await guarded(() => listMyLives());
        if (refreshed) setSavedLives(refreshed);
      }
    }
  }

  async function onAdminLifeDelete(lifeId: string) {
    if (!window.confirm('确认永久删除这个人生档案？')) return;
    const target = adminLives?.find((item) => item.id === lifeId);
    const result = await guarded(() => deleteAdminLife(lifeId));
    if (result) {
      setAdminLives((prev) => prev?.filter((item) => item.id !== lifeId) ?? null);
      if (target?.user_id) {
        setAdminUsers((prev) => prev?.map((item) => item.id === target.user_id ? { ...item, lives_count: Math.max(0, item.lives_count - 1) } : item) ?? null);
      }
      if (target?.user_id === user?.id) {
        const refreshed = await guarded(() => listMyLives());
        if (refreshed) setSavedLives(refreshed);
      }
      if (snapshot?.life.id === lifeId) {
        setSnapshot(null);
        setTimeline(null);
        setReport(null);
        setView('create');
      }
      if (adminLifeDetail?.life.id === lifeId) setAdminLifeDetail(null);
    }
  }

  async function onAdminUserCreate(payload: AdminUserCreate) {
    const result = await guarded(() => createAdminUser(payload));
    if (result) setAdminUsers((prev) => [result, ...(prev ?? [])]);
  }

  async function onAdminUserUpdate(userId: string, payload: AdminUserUpdate) {
    const result = await guarded(() => updateAdminUser(userId, payload));
    if (result) {
      setAdminUsers((prev) => prev?.map((item) => item.id === result.id ? result : item) ?? [result]);
      if (user?.id === result.id) setUser({ ...user, username: result.username, is_admin: result.is_admin, beta_enabled: result.beta_enabled, is_banned: result.is_banned });
      await refreshModelTier();
    }
  }

  async function onAdminUserDelete(userId: string) {
    if (!window.confirm('确认删除这个用户及其所有人生档案？')) return;
    const result = await guarded(() => deleteAdminUser(userId));
    if (result) {
      setAdminUsers((prev) => prev?.filter((item) => item.id !== userId) ?? null);
      setAdminLives((prev) => prev?.filter((item) => item.user_id !== userId) ?? null);
    }
  }

  async function onAdminModelUpdate(tier: ModelTier, payload: AdminModelConfigUpdate) {
    const result = await guarded(() => updateAdminModel(tier, payload));
    if (result) {
      setAdminModels((prev) => prev?.map((item) => item.tier === result.tier ? result : item) ?? [result]);
      const usage = await guarded(() => getAdminModelUsage());
      if (usage) setAdminModelUsage(usage);
      await refreshModelTier();
    }
  }

  async function onAdminSettingsUpdate(payload: SiteSettingsUpdate) {
    const result = await guarded(() => updateAdminSettings(payload));
    if (result) setAdminSettings(result);
  }

  async function openReport() {
    if (!snapshot) return;
    const result = await guarded(() => getReport(snapshot.life.id));
    if (result) {
      setReport(result);
      setView('report');
    }
  }

  async function onRoomCreate(mode: 'identical' | 'same_world', lifeCreate: LifeCreate) {
    const result = await guarded(() => createRoom(mode, lifeCreate));
    if (result) {
      setActiveRoom(result);
      setView('room');
    }
  }

  async function onRoomJoin(token: string) {
    const result = await guarded(() => joinRoom(token));
    if (result) {
      setActiveRoom(result);
      setView('room');
    }
  }

  async function onRoomReady(characterName: string, lifeCreateOverride?: LifeCreate) {
    if (!activeRoom) return;
    const result = await guarded(() => setRoomReady(activeRoom.id, { character_name: characterName, life_create_override: lifeCreateOverride }));
    if (result) {
      setActiveRoom(result);
      if (result.status === 'in_progress') {
        const myMember = result.members.find(m => m.user_id === user!.id);
        if (myMember?.life_id) {
          const lifeSnap = await guarded(() => getLife(myMember.life_id!));
          if (lifeSnap) absorbSnapshot(lifeSnap);
        }
      }
    }
  }

  async function onRoomLeave() {
    if (!activeRoom) return;
    await guarded(() => leaveRoom(activeRoom.id));
    setActiveRoom(null);
    setRoomOpponentSnapshot(null);
    setView('create');
  }

  const navDisabled = !snapshot;
  const choiceTransitionView: ChoiceTransitionView = choiceTransition ? { selectedId: choiceTransition.choice.id, phase: choiceTransition.phase } : null;
  const ghostWidth = choiceTransition ? Math.min(choiceTransition.sourceRect.width, window.innerWidth - 32) : 0;
  const ghostHeight = choiceTransition ? choiceTransition.sourceRect.height : 0;
  const ghostCenterX = choiceTransition ? Math.max(16, (window.innerWidth - ghostWidth) / 2) : 0;
  const ghostCenterY = choiceTransition ? Math.max(18, (window.innerHeight - Math.min(ghostHeight, window.innerHeight - 56)) / 2) : 0;
  const ghostTarget = choiceTransition?.targetRect ?? choiceTransition?.sourceRect;
  const choiceTransitionStyle = choiceTransition ? {
    '--choice-from-x': `${choiceTransition.sourceRect.left}px`,
    '--choice-from-y': `${choiceTransition.sourceRect.top}px`,
    '--choice-width': `${ghostWidth}px`,
    '--choice-center-x': `${ghostCenterX}px`,
    '--choice-center-y': `${ghostCenterY}px`,
    '--choice-dossier-x': `${(ghostTarget?.left ?? 0) + (ghostTarget?.width ?? ghostWidth) / 2 - ghostWidth / 2}px`,
    '--choice-dossier-y': `${(ghostTarget?.top ?? 0) + (ghostTarget?.height ?? ghostHeight) / 2 - ghostHeight / 2}px`
  } as CSSProperties : undefined;
  const shellClassName = choiceTransition ? `shell choice-transition-${choiceTransition.phase}` : sidebarCollapsed ? 'shell sidebar-collapsed' : 'shell';

  if (shareToken) {
    return (
      <main className="shell shared-shell">
        <aside className="sidebar">
          <div className="brand">
            <h1>AltLife</h1>
            <p>共享人生档案</p>
            <span>{sharedSnapshot ? `${sharedSnapshot.life.profile.name} · ${sharedSnapshot.life.profile.birth_year}` : '正在读取分享链接'}</span>
          </div>
          <nav>
            <NavButton number="01" active={sharedView === 'year'} disabled={!sharedSnapshot?.current_turn} onClick={() => setSharedView('year')}>当前年份</NavButton>
            <NavButton number="02" active={sharedView === 'timeline'} disabled={!sharedSnapshot} onClick={openSharedTimeline}>时间线</NavButton>
            <NavButton number="03" active={sharedView === 'death'} disabled={!sharedSnapshot || sharedSnapshot.life.is_alive} onClick={() => setSharedView('death')}>死亡结算</NavButton>
            <NavButton number="04" active={sharedView === 'report'} disabled={!sharedSnapshot || sharedSnapshot.life.is_alive} onClick={openSharedReport}>报告</NavButton>
          </nav>
          <div className="folder-card">
            <Share2 size={28} />
            <strong>SHARED DOSSIER</strong>
            <small>{sharedSnapshot ? sharedSnapshot.life.id.slice(0, 8).toUpperCase() : '读取中'}</small>
          </div>
        </aside>
        <section className="workspace">
          {error && <div className="error-banner">{error}</div>}
          {authLoading && <EmptyState icon={<Archive />} text="正在读取分享档案" action="等待" onAction={() => undefined} />}
          {!authLoading && !sharedSnapshot && !error && <EmptyState icon={<Archive />} text="分享档案不存在" action="返回首页" onAction={() => { window.location.href = '/'; }} />}
          {sharedView === 'year' && sharedSnapshot?.current_turn && <SharedAnnualView turn={sharedSnapshot.current_turn} onTimeline={openSharedTimeline} />}
          {sharedView === 'timeline' && <PublicTimelinePanel timeline={sharedTimeline} onLoad={openSharedTimeline} />}
          {sharedView === 'death' && sharedSnapshot && <SharedDeathPanel snapshot={sharedSnapshot} onReport={openSharedReport} />}
          {sharedView === 'report' && <ReportPanel report={sharedReport} onLoad={openSharedReport} />}
        </section>
      </main>
    );
  }

  return (
    <main className={shellClassName}>
      <aside className="sidebar">
        <div className="brand">
          <h1>AltLife</h1>
          <p>平行人生模拟器</p>
          {user && !user.is_guest ? (
            <span className="brand-user">
              账户 {user.username}
              <button className="account-icon-btn" title="账户管理" onClick={() => setAccountOpen(true)}><UserCog size={14} /></button>
            </span>
          ) : (
            <span>{user ? '游客模式' : '每一次选择，都会杀死一些你。'}</span>
          )}
        </div>
        <button className="sidebar-collapse-btn" title={sidebarCollapsed ? '展开侧边栏' : '收起侧边栏'} onClick={() => setSidebarCollapsed(c => !c)}>
          {sidebarCollapsed ? <ChevronRight size={16} /> : <ChevronRight size={16} style={{ transform: 'rotate(180deg)' }} />}
        </button>
        <nav>
          <NavButton number="01" active={view === 'create'} disabled={!user} onClick={() => setView('create')}>创建人生</NavButton>
          <NavButton number="02" active={view === 'year'} disabled={navDisabled} onClick={() => setView('year')}>年度选择</NavButton>
          <NavButton number="03" active={view === 'timeline'} disabled={navDisabled} onClick={openTimeline}>时间线</NavButton>
          <NavButton number="04" active={view === 'death'} disabled={!snapshot || snapshot.life.is_alive} onClick={() => setView('death')}>死亡结算</NavButton>
          <NavButton number="05" active={view === 'report'} disabled={!snapshot || snapshot.life.is_alive} onClick={openReport}>报告</NavButton>
          {user?.is_admin && <NavButton number="06" active={view === 'admin'} onClick={openAdmin}>后台管理</NavButton>}
        </nav>
        {user && !user.is_guest && (
          <div className="room-section">
            <div className="room-section-head"><Swords size={13} /><span>联机对战</span></div>
            {!activeRoom ? (
              <div className="room-section-actions">
                <button className="small primary" onClick={() => setView('room')} disabled={busy}>创建对局</button>
                <div className="room-join-row">
                  <input placeholder="邀请码" value={roomInviteCode} onChange={(e) => setRoomInviteCode(e.target.value)} maxLength={32} />
                  <button className="small" onClick={() => { if (roomInviteCode.trim()) onRoomJoin(roomInviteCode.trim()); }} disabled={busy || !roomInviteCode.trim()}>加入</button>
                </div>
              </div>
            ) : (
              <button className={`room-active-badge${view === 'room' ? ' active' : ''}`} onClick={() => setView('room')}>
                <span className={`room-status-badge ${activeRoom.status}`}>{activeRoom.status === 'waiting' ? '等待中' : activeRoom.status === 'in_progress' ? '对战中' : '已结束'}</span>
                <span>{activeRoom.members.find((m) => m.user_id !== user.id)?.username ?? '等待对手'}</span>
              </button>
            )}
          </div>
        )}
        {user?.is_guest && (
          <div className="room-section">
            <div className="room-section-head"><Swords size={13} /><span>联机对战</span></div>
            <button className="small" onClick={() => setLoginPromptOpen(true)}>登录后可参与</button>
          </div>
        )}
        <div ref={dossierRef} className={choiceTransition?.phase === 'docking' ? 'folder-card is-receiving' : 'folder-card'}>
          <Archive size={28} />
          <strong>ALT-LIFE DOSSIER</strong>
          <small>{snapshot ? snapshot.life.id.slice(0, 8).toUpperCase() : '未建档'}</small>
          {user && snapshot && <ShareMiniControls lifeId={snapshot.life.id} share={shareLinks[snapshot.life.id]} busy={busy} onCreate={onCreateShare} onRevoke={onRevokeShare} onCopy={copyShareLink} />}
          {user && !user.is_guest && <button onClick={onLogout} disabled={busy}><LogOut size={16} />退出账户</button>}
          {user?.is_guest && <button onClick={() => setLoginPromptOpen(true)} disabled={busy}><User size={16} />登录 / 注册</button>}
        </div>
      </aside>

      <section className="workspace">
        {error && <div className="error-banner">{error}</div>}
        {activationSuccess && <div className="success-banner">账户激活成功！已解锁完整功能。</div>}
        {user && !user.is_active && !user.is_guest && <div className="info-banner"><Mail size={14} />邮箱未激活 — 当前仅可使用低级模型。<button className="inline-link" onClick={async () => { await guarded(() => resendActivation(user.email ?? '')); }}>重发激活邮件</button></div>}
        {user && <ModelTierSwitcher status={modelTier} busy={busy} onChange={onModelTierChange} isGuest={user.is_guest} onGuestTierClick={() => setLoginPromptOpen(true)} />}
        {authLoading && <EmptyState icon={<Archive />} text="正在读取账户档案" action="等待" onAction={() => undefined} />}
        {!authLoading && !user && <LandingPanel busy={busy} onSubmit={onAuth} onGuest={onGuestLogin} activationSuccess={activationSuccess} />}
        {!authLoading && user && view === 'create' && <CreateLife onSubmit={onCreated} busy={busy} streamStatus={streamStatus} streamBuffer={streamBuffer} streamDiffusing={streamDiffusing} savedLives={savedLives} shareLinks={shareLinks} onLoadLife={onLoadLife} onCreateShare={onCreateShare} onRevokeShare={onRevokeShare} onCopyShare={copyShareLink} />}
        {user && view === 'year' && snapshot?.current_turn && (
          <AnnualChoice turn={snapshot.current_turn} life={snapshot.life} busy={busy} transition={choiceTransitionView} streamStatus={streamStatus} streamBuffer={streamBuffer} streamDiffusing={streamDiffusing} onChoice={onChoice} onParseCustom={async (text) => {
            const preview = await parseCustomChoice(snapshot.life.id, text);
            if (preview.rename_opportunity) {
              absorbSnapshot({ ...snapshot, current_turn: { ...snapshot.current_turn!, rename_opportunity: preview.rename_opportunity } });
            }
            await refreshModelTier();
            return preview;
          }} onCustomCommit={onCustomCommit} onRename={onRename} onTimeline={openTimeline} />
        )}
        {user && view === 'timeline' && <TimelinePanel timeline={timeline} onLoad={openTimeline} />}
        {user && view === 'death' && snapshot && <DeathPanel snapshot={snapshot} onReport={openReport} onRestart={() => setView('create')} />}
        {user && view === 'report' && <ReportPanel report={report} onLoad={openReport} />}
        {user && view === 'admin' && <AdminPanel users={adminUsers} lives={adminLives} models={adminModels} modelUsage={adminModelUsage} settings={adminSettings} currentUserId={user.id} busy={busy} onLoad={openAdmin} onCreate={onAdminUserCreate} onUpdate={onAdminUserUpdate} onDelete={onAdminUserDelete} onLoadLives={loadAdminLives} onOpenLife={onAdminLifeOpen} onArchiveLife={onAdminLifeArchive} onDeleteLife={onAdminLifeDelete} onReviveLife={onAdminLifeRevive} onSaveModel={onAdminModelUpdate} onSaveSettings={onAdminSettingsUpdate} />}
        {user && view === 'room' && (
          !activeRoom
            ? <RoomCreatePanel busy={busy} onCreate={onRoomCreate} />
            : activeRoom.status === 'waiting'
              ? <RoomLobbyPanel room={activeRoom} user={user} busy={busy} onReady={onRoomReady} onLeave={onRoomLeave} />
              : <RoomGamePanel room={activeRoom} user={user} mySnapshot={snapshot} opponentSnapshot={roomOpponentSnapshot} busy={busy} onChoice={onChoice} onCustomCommit={onCustomCommit} transition={choiceTransitionView} streamStatus={streamStatus} streamBuffer={streamBuffer} streamDiffusing={streamDiffusing} />
        )}
      </section>
      {sealedNotice && <SealedFutureLetterModal notice={sealedNotice} onClose={() => setSealedNotice(null)} />}
      {deliveredLetters.length > 0 && <DeliveredFutureLettersModal letters={deliveredLetters} onClose={() => setDeliveredLetters([])} />}
      {adminLifeDetail && <AdminLifeEditorModal snapshot={adminLifeDetail} busy={busy} onClose={() => setAdminLifeDetail(null)} onSave={onAdminLifeUpdate} onRevive={onAdminLifeRevive} />}
      {loginPromptOpen && <LoginPromptModal busy={busy} onSubmit={onAuth} onGuest={() => setLoginPromptOpen(false)} onClose={() => setLoginPromptOpen(false)} />}
      {accountOpen && user && !user.is_guest && <AccountModal user={user} busy={busy} onClose={() => setAccountOpen(false)} onUsernameChange={async (username) => { const r = await guarded(() => updateUsername(username)); if (r) setUser(r.user); }} onEmailChange={async (email, captchaId, captchaAnswer) => { const r = await guarded(() => bindEmail(email, captchaId, captchaAnswer)); if (r) setUser(r.user); }} onResendActivation={async () => { if (user.email) await guarded(() => resendActivation(user.email!)); }} />}
      {choiceTransition && <div ref={mobileDossierRef} className={choiceTransition.phase === 'docking' ? 'mobile-dossier-dock is-receiving' : 'mobile-dossier-dock'}><Archive size={18} /><span>DOSSIER</span></div>}
      {choiceTransition && choiceTransitionStyle && <ChoiceTransitionCard transition={choiceTransition} style={choiceTransitionStyle} />}
    </main>
  );
}

function NavButton({ number, active, disabled, onClick, children }: { number: string; active: boolean; disabled?: boolean; onClick: () => void; children: string }) {
  return <button className={active ? 'nav-item active' : 'nav-item'} disabled={disabled} onClick={onClick}><span>{number}</span>{children}</button>;
}

function ModelTierSwitcher({ status, busy, onChange, isGuest, onGuestTierClick }: { status: ModelTierStatus | null; busy: boolean; onChange: (tier: ModelTier) => void; isGuest?: boolean; onGuestTierClick?: () => void }) {
  const selected = status?.selected_tier ?? 'low';
  const options = status?.available_tiers ?? ['low'];
  const allVisibleTiers: ModelTier[] = isGuest ? ['low', 'mid', 'high'] : options;
  const remainingText = status ? `高级额度今日剩余 ${status.high_remaining}/${status.high_daily_limit}` : '正在读取模型级别';
  const betaText = status?.beta_enabled ? 'Beta 已开启' : '标准模式';
  const notice = isGuest ? '登录后可使用更强模型' : (status?.high_exhausted ? `高级额度已用完，已自动使用中级。${betaText}` : `${remainingText} · ${betaText}`);
  return (
    <section className="model-switcher" aria-label="模型级别">
      <div className="model-switcher-head">
        <span>模型级别</span>
        <small>{notice}</small>
      </div>
      <div className="model-tier-options">
        {allVisibleTiers.map((tier) => {
          const active = selected === tier;
          const isLocked = isGuest && tier !== 'low';
          const disabled = !isLocked && (busy || !status || (quotaTierSet.has(tier) && (status?.high_exhausted ?? false)));
          return (
            <button key={tier} type="button" className={active ? 'model-tier active' : 'model-tier'} disabled={isLocked ? false : disabled} onClick={() => { if (isLocked) { onGuestTierClick?.(); return; } onChange(tier); }}>
              <strong>{tierLabels[tier]}</strong>
              {isLocked && <span><Lock size={10} /></span>}
              {!isLocked && tier === 'mid' && !isGuest && <span>推荐</span>}
              {!isLocked && betaTierSet.has(tier) && <span>Beta</span>}
            </button>
          );
        })}
      </div>
    </section>
  );
}

function AuthPanel({ busy, onSubmit, onGuest, compact }: { busy: boolean; onSubmit: (action: 'login' | 'register', fields: { identifier?: string; username?: string; password: string; email?: string; captcha_id?: string; captcha_answer?: string }) => Promise<void>; onGuest?: () => void; compact?: boolean }) {
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [identifier, setIdentifier] = useState('');
  const [username, setUsername] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [captcha, setCaptcha] = useState<CaptchaData | null>(null);
  const [captchaAnswer, setCaptchaAnswer] = useState('');

  const loadCaptcha = useCallback(() => {
    getCaptcha().then(setCaptcha).catch(() => setCaptcha(null));
    setCaptchaAnswer('');
  }, []);

  useEffect(() => {
    if (mode === 'register') loadCaptcha();
  }, [mode, loadCaptcha]);

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (mode === 'login') {
      onSubmit('login', { identifier: identifier.trim(), password });
    } else {
      onSubmit('register', { username: username.trim(), password, email: email.trim(), captcha_id: captcha?.captcha_id ?? '', captcha_answer: captchaAnswer.trim() });
    }
  }

  return (
    compact ? (
      <form className="auth-form" onSubmit={handleSubmit}>
        <div className="auth-tabs" aria-label="账户操作">
          <button type="button" className={mode === 'login' ? 'active' : ''} onClick={() => setMode('login')}>登录</button>
          <button type="button" className={mode === 'register' ? 'active' : ''} onClick={() => setMode('register')}>注册</button>
        </div>
        {mode === 'login' ? (
          <>
            <label>账户名或邮箱<input value={identifier} onChange={(event) => setIdentifier(event.target.value)} autoComplete="username" maxLength={254} required /></label>
            <label>密码<input type="password" value={password} onChange={(event) => setPassword(event.target.value)} autoComplete="current-password" maxLength={128} required /></label>
          </>
        ) : (
          <>
            <label>账户名<input value={username} onChange={(event) => setUsername(event.target.value)} autoComplete="username" minLength={2} maxLength={32} pattern="^[A-Za-z0-9_\-一-鿿]+$" required /></label>
            <label>邮箱<input type="email" value={email} onChange={(event) => setEmail(event.target.value)} placeholder="仅支持 QQ 邮箱和 Gmail" autoComplete="email" maxLength={254} required /></label>
            <label>密码<input type="password" value={password} onChange={(event) => setPassword(event.target.value)} autoComplete="new-password" minLength={8} maxLength={128} required /></label>
            <div className="captcha-row">
              {captcha ? <img src={captcha.image} alt="验证码" title="点击刷新" onClick={loadCaptcha} /> : <button type="button" className="small" onClick={loadCaptcha}>加载验证码</button>}
              <input value={captchaAnswer} onChange={(event) => setCaptchaAnswer(event.target.value)} placeholder="输入验证码" maxLength={8} required />
            </div>
          </>
        )}
        <button className="primary" disabled={busy}>{busy ? '处理中...' : mode === 'login' ? '登录档案库' : '创建账户'}</button>
      </form>
    ) : (
    <Panel eyebrow="账户" title={mode === 'login' ? '档案库登录' : '注册新账户'} subtitle={mode === 'login' ? '登录后继续你保存过的人生档案。' : '创建账户，开始你的第一段人生。'}>
      <form className="auth-form" onSubmit={handleSubmit}>
        <div className="auth-tabs" aria-label="账户操作">
          <button type="button" className={mode === 'login' ? 'active' : ''} onClick={() => setMode('login')}>登录</button>
          <button type="button" className={mode === 'register' ? 'active' : ''} onClick={() => setMode('register')}>注册</button>
        </div>
        {mode === 'login' ? (
          <>
            <label>账户名或邮箱<input value={identifier} onChange={(event) => setIdentifier(event.target.value)} autoComplete="username" maxLength={254} required /></label>
            <label>密码<input type="password" value={password} onChange={(event) => setPassword(event.target.value)} autoComplete="current-password" maxLength={128} required /></label>
          </>
        ) : (
          <>
            <label>账户名<input value={username} onChange={(event) => setUsername(event.target.value)} autoComplete="username" minLength={2} maxLength={32} pattern="^[A-Za-z0-9_\-一-鿿]+$" required /></label>
            <label>邮箱<input type="email" value={email} onChange={(event) => setEmail(event.target.value)} placeholder="仅支持 QQ 邮箱和 Gmail" autoComplete="email" maxLength={254} required /></label>
            <label>密码<input type="password" value={password} onChange={(event) => setPassword(event.target.value)} autoComplete="new-password" minLength={8} maxLength={128} required /></label>
            <div className="captcha-row">
              {captcha ? <img src={captcha.image} alt="验证码" title="点击刷新" onClick={loadCaptcha} /> : <button type="button" className="small" onClick={loadCaptcha}>加载验证码</button>}
              <input value={captchaAnswer} onChange={(event) => setCaptchaAnswer(event.target.value)} placeholder="输入验证码" maxLength={8} required />
            </div>
          </>
        )}
        <button className="primary" disabled={busy}>{busy ? '处理中...' : mode === 'login' ? '登录档案库' : '创建账户'}</button>
        {onGuest && <button type="button" className="guest-link" onClick={onGuest} disabled={busy}>继续以游客身份体验</button>}
      </form>
    </Panel>
    )
  );
}

function ActivationPendingPanel({ email, busy, onResend, onBack }: { email: string; busy: boolean; onResend: () => void; onBack: () => void }) {
  return (
    <Panel eyebrow="账户" title="激活你的账户" subtitle="注册成功，还差最后一步。">
      <div className="activation-info">
        <Mail size={40} />
        <p>激活邮件已发送至</p>
        <p><strong>{email}</strong></p>
        <p>请查收邮件并点击激活链接。</p>
        <div className="activation-actions">
          <button className="primary" disabled={busy} onClick={onResend}><RefreshCw size={14} /> 重新发送</button>
          <button disabled={busy} onClick={onBack}>返回登录</button>
        </div>
      </div>
    </Panel>
  );
}

function BindEmailPanel({ busy, onBind }: { busy: boolean; onBind: (email: string, captchaId: string, captchaAnswer: string) => Promise<void> }) {
  const [email, setEmail] = useState('');
  const [captcha, setCaptcha] = useState<CaptchaData | null>(null);
  const [captchaAnswer, setCaptchaAnswer] = useState('');

  const loadCaptcha = useCallback(() => {
    getCaptcha().then(setCaptcha).catch(() => setCaptcha(null));
    setCaptchaAnswer('');
  }, []);

  useEffect(() => { loadCaptcha(); }, [loadCaptcha]);

  return (
    <Panel eyebrow="账户" title="绑定邮箱" subtitle="为了账户安全，请绑定一个邮箱地址后继续。">
      <form className="auth-form" onSubmit={(event) => { event.preventDefault(); onBind(email.trim(), captcha?.captcha_id ?? '', captchaAnswer.trim()); }}>
        <label>邮箱<input type="email" value={email} onChange={(event) => setEmail(event.target.value)} placeholder="仅支持 QQ 邮箱和 Gmail" autoComplete="email" maxLength={254} required /></label>
        <div className="captcha-row">
          {captcha ? <img src={captcha.image} alt="验证码" title="点击刷新" onClick={loadCaptcha} /> : <button type="button" className="small" onClick={loadCaptcha}>加载验证码</button>}
          <input value={captchaAnswer} onChange={(event) => setCaptchaAnswer(event.target.value)} placeholder="输入验证码" maxLength={8} required />
        </div>
        <button className="primary" disabled={busy}>{busy ? '处理中...' : '绑定邮箱'}</button>
      </form>
    </Panel>
  );
}

function LandingPanel({ busy, onSubmit, onGuest, activationSuccess }: { busy: boolean; onSubmit: (action: 'login' | 'register', fields: { identifier?: string; username?: string; password: string; email?: string; captcha_id?: string; captcha_answer?: string }) => Promise<void>; onGuest: () => void; activationSuccess: boolean }) {
  const [showAuth, setShowAuth] = useState(false);

  if (showAuth) {
    return <AuthPanel busy={busy} onSubmit={onSubmit} onGuest={onGuest} />;
  }

  return (
    <Panel eyebrow="AltLife" title="平行人生模拟器" subtitle="每一次选择，都会杀死一些你。">
      {activationSuccess && <div className="success-banner">账户激活成功，请登录。</div>}
      <div className="landing-actions">
        <button className="primary" onClick={() => setShowAuth(true)} disabled={busy}><User size={16} />登录 / 注册</button>
        <button onClick={onGuest} disabled={busy}><ChevronRight size={16} />以游客身份体验</button>
        <p className="landing-guest-note">游客档案在登录时会自动合并到你的账户。</p>
      </div>
    </Panel>
  );
}

function LoginPromptModal({ busy, onSubmit, onGuest, onClose }: { busy: boolean; onSubmit: (action: 'login' | 'register', fields: { identifier?: string; username?: string; password: string; email?: string; captcha_id?: string; captcha_answer?: string }) => Promise<void>; onGuest: () => void; onClose: () => void }) {
  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal-box" onClick={(e) => e.stopPropagation()}>
        <button className="modal-close" onClick={onClose}><X size={18} /></button>
        <div className="modal-header">
          <Lock size={24} />
          <h2>解锁更强模型</h2>
          <p>登录或注册账户后，即可使用中级和高级模型。</p>
        </div>
        <AuthPanel busy={busy} onSubmit={onSubmit} onGuest={onGuest} compact />
      </div>
    </div>
  );
}

function AccountModal({ user, busy, onClose, onUsernameChange, onEmailChange, onResendActivation }: { user: UserProfile; busy: boolean; onClose: () => void; onUsernameChange: (username: string) => Promise<void>; onEmailChange: (email: string, captchaId: string, captchaAnswer: string) => Promise<void>; onResendActivation: () => Promise<void> }) {
  const [tab, setTab] = useState<'profile' | 'stats'>('profile');
  const [stats, setStats] = useState<MeStats | null>(null);
  const [newUsername, setNewUsername] = useState(user.username);
  const [newEmail, setNewEmail] = useState(user.email ?? '');
  const [captcha, setCaptcha] = useState<CaptchaData | null>(null);
  const [captchaAnswer, setCaptchaAnswer] = useState('');
  const [emailEditing, setEmailEditing] = useState(false);
  const [localBusy, setLocalBusy] = useState(false);

  const loadCaptcha = useCallback(() => {
    getCaptcha().then(setCaptcha).catch(() => setCaptcha(null));
    setCaptchaAnswer('');
  }, []);

  useEffect(() => {
    if (tab === 'stats') {
      getMyStats().then(setStats).catch(() => setStats(null));
    }
  }, [tab]);

  useEffect(() => {
    if (emailEditing) loadCaptcha();
  }, [emailEditing, loadCaptcha]);

  async function handleUsername(event: FormEvent) {
    event.preventDefault();
    if (newUsername.trim() === user.username) return;
    setLocalBusy(true);
    try { await onUsernameChange(newUsername.trim()); } finally { setLocalBusy(false); }
  }

  async function handleEmail(event: FormEvent) {
    event.preventDefault();
    setLocalBusy(true);
    try { await onEmailChange(newEmail.trim(), captcha?.captcha_id ?? '', captchaAnswer.trim()); setEmailEditing(false); } finally { setLocalBusy(false); }
  }

  const isBusy = busy || localBusy;

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal-box account-modal" onClick={(e) => e.stopPropagation()}>
        <button className="modal-close" onClick={onClose}><X size={18} /></button>
        <div className="modal-header">
          <UserCog size={24} />
          <h2>账户管理</h2>
        </div>
        <div className="modal-tabs">
          <button className={tab === 'profile' ? 'active' : ''} onClick={() => setTab('profile')}>资料</button>
          <button className={tab === 'stats' ? 'active' : ''} onClick={() => setTab('stats')}>统计</button>
        </div>
        {tab === 'profile' && (
          <div className="account-section">
            <form className="auth-form" onSubmit={handleUsername}>
              <label>用户名
                <input value={newUsername} onChange={(e) => setNewUsername(e.target.value)} minLength={2} maxLength={32} pattern="^[A-Za-z0-9_\-一-鿿]+$" required />
              </label>
              <button type="submit" disabled={isBusy || newUsername.trim() === user.username}>{isBusy ? '保存中...' : '修改用户名'}</button>
            </form>
            <hr className="section-divider" />
            <div className="account-email-row">
              <span className="account-label">邮箱</span>
              {!emailEditing ? (
                <div className="account-email-display">
                  <span>{user.email ?? '未绑定'}</span>
                  {!user.is_active && user.email && <span className="badge-warning">未激活</span>}
                  <button className="small" onClick={() => setEmailEditing(true)}>修改</button>
                  {!user.is_active && user.email && <button className="small" onClick={onResendActivation} disabled={isBusy}>重发激活邮件</button>}
                </div>
              ) : (
                <form className="auth-form" onSubmit={handleEmail}>
                  <label>新邮箱<input type="email" value={newEmail} onChange={(e) => setNewEmail(e.target.value)} placeholder="仅支持 QQ 邮箱和 Gmail" maxLength={254} required /></label>
                  <div className="captcha-row">
                    {captcha ? <img src={captcha.image} alt="验证码" title="点击刷新" onClick={loadCaptcha} /> : <button type="button" className="small" onClick={loadCaptcha}>加载验证码</button>}
                    <input value={captchaAnswer} onChange={(e) => setCaptchaAnswer(e.target.value)} placeholder="输入验证码" maxLength={8} required />
                  </div>
                  <div style={{ display: 'flex', gap: '8px' }}>
                    <button type="submit" className="primary" disabled={isBusy}>{isBusy ? '保存中...' : '确认修改'}</button>
                    <button type="button" onClick={() => setEmailEditing(false)}>取消</button>
                  </div>
                  <small className="form-note">修改邮箱后账户将变为未激活状态，需重新验证。</small>
                </form>
              )}
            </div>
          </div>
        )}
        {tab === 'stats' && (
          <div className="account-section account-stats">
            {!stats ? <p className="muted">加载中...</p> : (
              <>
                <div className="stat-row"><span>注册时间</span><strong>{stats.created_at.slice(0, 10)}</strong></div>
                <div className="stat-row"><span>人生档案数</span><strong>{stats.lives_count}</strong></div>
                <div className="stat-row"><span>今日高级额度</span><strong>{stats.high_used_today} / {stats.high_daily_limit}</strong></div>
                <div className="stat-row"><span>账户状态</span><strong>{stats.is_active ? '已激活' : '未激活'}</strong></div>
              </>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

function CreateLife({ onSubmit, busy, streamStatus, streamBuffer, streamDiffusing, savedLives, shareLinks, onLoadLife, onCreateShare, onRevokeShare, onCopyShare }: { onSubmit: (profile: LifeCreate) => void; busy: boolean; streamStatus: string; streamBuffer: string; streamDiffusing: boolean; savedLives: LifeSummary[]; shareLinks: Record<string, LifeShareInfo | null>; onLoadLife: (lifeId: string) => void; onCreateShare: (lifeId: string) => void; onRevokeShare: (lifeId: string) => void; onCopyShare: (share: LifeShareInfo) => void }) {
  const [profile, setProfile] = useState<LifeCreate>(defaultProfile);
  function set<K extends keyof LifeCreate>(key: K, value: LifeCreate[K]) {
    setProfile((prev) => ({ ...prev, [key]: value }));
  }
  function toggle(key: 'personality' | 'talents' | 'weaknesses', value: string) {
    setProfile((prev) => {
      const exists = prev[key].includes(value);
      const next = exists ? prev[key].filter((item) => item !== value) : [...prev[key], value].slice(0, 4);
      return { ...prev, [key]: next.length ? next : [value] };
    });
  }

  return (
    <Panel eyebrow="01 创建人生" title="新建人生档案" subtitle="设定初始参数，生成你的第一年人生。">
      <div className="create-layout">
        <form className="dossier-form" onSubmit={(event) => { event.preventDefault(); onSubmit(profile); }}>
          <label>档案姓名<input value={profile.name} onChange={(event) => set('name', event.target.value)} /></label>
          <label>出生年份<input type="number" value={profile.birth_year} onChange={(event) => set('birth_year', Number(event.target.value))} /></label>
          <label className="wide">出生地<input value={profile.birth_place} onChange={(event) => set('birth_place', event.target.value)} /></label>
          <Select label="性别" value={profile.gender} onChange={(value) => set('gender', value as LifeCreate['gender'])} options={[["unspecified", "不预设"], ["female", "女性"], ["male", "男性"], ["nonbinary", "非二元"], ["fluid", "流动"]]} />
          <Select label="父母/家庭结构" value={profile.family_structure} onChange={(value) => set('family_structure', value as LifeCreate['family_structure'])} options={[["original", "原生家庭"], ["single_father", "单父"], ["single_mother", "单母"], ["father_stepmother", "父亲 + 继母"], ["mother_stepfather", "母亲 + 继父"], ["two_fathers", "双父"], ["two_mothers", "双母"], ["orphan", "孤儿"], ["guardians", "监护人家庭"]]} />
          <Select label="家庭经济状况" value={profile.family_economy} onChange={(value) => set('family_economy', value as LifeCreate['family_economy'])} options={[["poor", "贫困"], ["ordinary", "普通"], ["comfortable", "富裕"], ["wealthy", "非常富裕"]]} />
          <Select label="家庭关系" value={profile.family_relationship} onChange={(value) => set('family_relationship', value as LifeCreate['family_relationship'])} options={[["distant", "疏远"], ["average", "一般"], ["warm", "和谐"], ["tense", "紧张"]]} />
          <ChipGroup title="初始性格" values={chips.personality} selected={profile.personality} onToggle={(value) => toggle('personality', value)} />
          <ChipGroup title="天赋" values={chips.talents} selected={profile.talents} onToggle={(value) => toggle('talents', value)} />
          <ChipGroup title="弱点" values={chips.weaknesses} selected={profile.weaknesses} onToggle={(value) => toggle('weaknesses', value)} />
          <Select label="世界风格" value={profile.world_style} onChange={(value) => set('world_style', value as LifeCreate['world_style'])} options={[['realistic', '现实主义'], ['accelerated', '加速时代'], ['turbulent', '动荡时代'], ['gentle', '温和世界']]} />
          <Select label="人生难度" value={profile.difficulty} onChange={(value) => set('difficulty', value as LifeCreate['difficulty'])} options={[['easy', '低'], ['normal', '普通'], ['hard', '高']]} />
          <button className="primary wide" disabled={busy}>{busy ? '建档中...' : '开始人生'}</button>
        </form>
        <SavedLives lives={savedLives} busy={busy} shareLinks={shareLinks} onLoadLife={onLoadLife} onCreateShare={onCreateShare} onRevokeShare={onRevokeShare} onCopyShare={onCopyShare} />
      </div>
      <GenerationStream status={streamStatus} buffer={streamBuffer} active={busy} mode="create" diffusing={streamDiffusing} />
    </Panel>
  );
}

function SavedLives({ lives, busy, shareLinks, onLoadLife, onCreateShare, onRevokeShare, onCopyShare }: { lives: LifeSummary[]; busy: boolean; shareLinks: Record<string, LifeShareInfo | null>; onLoadLife: (lifeId: string) => void; onCreateShare: (lifeId: string) => void; onRevokeShare: (lifeId: string) => void; onCopyShare: (share: LifeShareInfo) => void }) {
  return (
    <aside className="saved-lives">
      <div>
        <strong>已保存档案</strong>
        <span>{lives.length} 份</span>
      </div>
      {lives.length === 0 && <p>暂无保存的人生档案。</p>}
      {lives.map((life) => (
        <article key={life.id} className="saved-life-card">
          <button type="button" className="saved-life" disabled={busy} onClick={() => onLoadLife(life.id)}>
            <span>{life.id.slice(0, 8).toUpperCase()}</span>
            <strong>{life.name}</strong>
            <small>{life.birth_year} - {life.current_year} · {life.age}岁 · {life.is_alive ? '进行中' : '已结案'}</small>
          </button>
          <ShareMiniControls lifeId={life.id} share={shareLinks[life.id]} busy={busy} onCreate={onCreateShare} onRevoke={onRevokeShare} onCopy={onCopyShare} />
        </article>
      ))}
    </aside>
  );
}

function ShareMiniControls({ lifeId, share, busy, onCreate, onRevoke, onCopy }: { lifeId: string; share?: LifeShareInfo | null; busy: boolean; onCreate: (lifeId: string) => void; onRevoke: (lifeId: string) => void; onCopy: (share: LifeShareInfo) => void }) {
  const hasShare = Boolean(share?.is_active);
  return (
    <div className="share-mini">
      <button type="button" title={hasShare ? '复制分享链接' : '生成分享链接'} disabled={busy} onClick={() => hasShare && share ? onCopy(share) : onCreate(lifeId)}>
        {hasShare ? <Clipboard size={15} /> : <Link2 size={15} />}
        <span>{hasShare ? '复制链接' : '生成分享'}</span>
      </button>
      {hasShare && <button type="button" title="撤销分享链接" disabled={busy} onClick={() => onRevoke(lifeId)}><Trash2 size={15} /><span>撤销</span></button>}
    </div>
  );
}

function Select({ label, value, onChange, options }: { label: string; value: string; onChange: (value: string) => void; options: [string, string][] }) {
  return <label>{label}<select value={value} onChange={(event) => onChange(event.target.value)}>{options.map(([key, text]) => <option key={key} value={key}>{text}</option>)}</select></label>;
}

function ChipGroup({ title, values, selected, onToggle }: { title: string; values: string[]; selected: string[]; onToggle: (value: string) => void }) {
  return <div className="chip-group wide"><span>{title}</span><div>{values.map((value) => <button type="button" className={selected.includes(value) ? 'chip selected' : 'chip'} key={value} onClick={() => onToggle(value)}>{value}</button>)}</div></div>;
}

function AnnualChoice({ turn, life, busy, transition, streamStatus, streamBuffer, streamDiffusing, onChoice, onParseCustom, onCustomCommit, onRename, onTimeline }: { turn: AnnualTurn; life: Life; busy: boolean; transition: ChoiceTransitionView; streamStatus: string; streamBuffer: string; streamDiffusing: boolean; onChoice: (choice: Choice, source: HTMLElement | null) => void; onParseCustom: (text: string) => Promise<CustomChoicePreview>; onCustomCommit: (choice: Choice, source: HTMLElement | null) => void; onRename: (newName: string) => Promise<RenameResult | null>; onTimeline: () => void }) {
  const [customText, setCustomText] = useState('');
  const [preview, setPreview] = useState<CustomChoicePreview | null>(null);
  const [customBusy, setCustomBusy] = useState(false);
  const [showStats, setShowStats] = useState(false);
  const [renameOpen, setRenameOpen] = useState(false);
  const sortedStats = useMemo(() => Object.entries(turn.public_state), [turn.public_state]);
  const renameDisabled = busy || life.rename_count >= 3;
  const transitionActive = Boolean(transition);

  useEffect(() => {
    setCustomText('');
    setPreview(null);
    setRenameOpen(false);
  }, [turn.id]);

  async function parse() {
    if (!customText.trim()) return;
    setCustomBusy(true);
    try {
      setPreview(await onParseCustom(customText));
    } catch (err) {
      setPreview({ accepted: false, reason: err instanceof Error ? err.message : '解析失败', choice: null });
    } finally {
      setCustomBusy(false);
    }
  }

  return (
    <div className="year-grid">
      <section className="year-aside paper">
        <div className="year-mark"><strong>{turn.year}年</strong><span>{turn.age}岁</span></div>
        <div className="stats-list">{sortedStats.map(([key, value]) => <Stat key={key} label={attrLabels[key] ?? key} value={value} />)}</div>
        <button className="ghost" onClick={onTimeline}><BookOpen size={16} />查看时间线</button>
      </section>
      <section className="paper year-main">
        <div className="mobile-year-top"><button className="icon-back" aria-label="返回时间线" onClick={onTimeline}><ChevronRight size={20} /></button><div><strong>{turn.year}年 · 第{turn.age + 1}年</strong><span>{turn.age}岁</span></div><button className="icon-back" aria-label="查看属性" onClick={() => setShowStats(true)}><Settings size={18} /></button></div>
        <header className="section-header"><span>今年发生的事</span><Search size={18} /></header>
        <div className="news-list">{turn.world_news.map((news) => <article key={news.id} className="news"><b>{news.category}</b><strong>{news.title}</strong><p>{news.summary}</p></article>)}</div>
        <article className="local-change"><h3>{turn.local_change.title}</h3><p>{turn.local_change.description}</p></article>
        {turn.premonition && <div className="premonition"><HeartPulse size={18} />{turn.premonition}</div>}
        <p className="personal-event">{turn.personal_event}</p>
        {turn.rename_opportunity && (
          <article className={renameDisabled ? 'rename-prompt locked' : 'rename-prompt'}>
            <div><PenLine size={18} /><p>{turn.rename_opportunity.reason}</p></div>
            <button type="button" disabled={renameDisabled} onClick={() => setRenameOpen(true)}>{life.rename_count >= 3 ? '改名次数已用完' : '改名'}</button>
          </article>
        )}
        <GenerationStream status={streamStatus} buffer={streamBuffer} active={busy} mode="year" diffusing={streamDiffusing} />
        <h2>你的选择</h2>
        <div className={transitionActive ? 'choices-grid transition-active' : 'choices-grid'}>
          {turn.choices.map((choice) => {
            const selected = transition?.selectedId === choice.id;
            const className = transitionActive ? selected ? 'is-selected-shell' : 'is-fading' : undefined;
            return <ChoiceCard key={choice.id} choice={choice} disabled={busy || transitionActive} className={className} onChoose={(source) => onChoice(choice, source)} />;
          })}
        </div>
        <div className="custom-box">
          <FileSearch size={18} />
          <input value={customText} onChange={(event) => setCustomText(event.target.value)} placeholder="输入自定义选择，例如：离开家乡去学习电影剪辑" />
          <button onClick={parse} disabled={customBusy}>{customBusy ? '解析中' : '解析'}</button>
        </div>
        {preview && <div className="preview"><strong>{preview.accepted ? '可执行' : '不可执行'}</strong><p>{preview.reason}</p>{preview.choice && <ChoiceCard choice={preview.choice} disabled={busy || transitionActive} className={transition?.selectedId === preview.choice.id ? 'is-selected-shell' : undefined} onChoose={(source) => onCustomCommit(preview.choice!, source)} />}</div>}
        {showStats && <StatsSheet stats={sortedStats} onClose={() => setShowStats(false)} />}
        {renameOpen && <RenameModal currentName={life.profile.name} age={life.age} onSubmit={onRename} onClose={() => setRenameOpen(false)} />}
      </section>
    </div>
  );
}

function SharedAnnualView({ turn, onTimeline }: { turn: PublicAnnualTurn; onTimeline: () => void }) {
  const [showStats, setShowStats] = useState(false);
  const sortedStats = useMemo(() => Object.entries(turn.public_state), [turn.public_state]);

  return (
    <div className="year-grid shared-year-grid">
      <section className="year-aside paper">
        <div className="year-mark"><strong>{turn.year}年</strong><span>{turn.age}岁</span></div>
        <div className="stats-list">{sortedStats.map(([key, value]) => <Stat key={key} label={attrLabels[key] ?? key} value={value} />)}</div>
        <button className="ghost" onClick={onTimeline}><BookOpen size={16} />查看时间线</button>
      </section>
      <section className="paper year-main">
        <div className="mobile-year-top"><button className="icon-back" aria-label="返回时间线" onClick={onTimeline}><ChevronRight size={20} /></button><div><strong>{turn.year}年 · 第{turn.age + 1}年</strong><span>{turn.age}岁</span></div><button className="icon-back" aria-label="查看属性" onClick={() => setShowStats(true)}><Settings size={18} /></button></div>
        <header className="section-header"><span>共享档案</span><Share2 size={18} /></header>
        <div className="news-list">{turn.world_news.map((news) => <article key={news.id} className="news"><b>{news.category}</b><strong>{news.title}</strong><p>{news.summary}</p></article>)}</div>
        <article className="local-change"><h3>{turn.local_change.title}</h3><p>{turn.local_change.description}</p></article>
        {turn.premonition && <div className="premonition"><HeartPulse size={18} />{turn.premonition}</div>}
        <p className="personal-event">{turn.personal_event}</p>
        {turn.selected_choice && <article className="selected-choice"><span>已选择</span><strong>{turn.selected_choice.title}</strong><p>{turn.selected_choice.description}</p><EffectList effect={turn.applied_effect} /></article>}
        <h2>当年可选路径</h2>
        <div className="choices-grid shared-choices">{turn.choices.map((choice) => <ChoiceCard key={choice.id} choice={choice} disabled onChoose={() => undefined} />)}</div>
        {showStats && <StatsSheet stats={sortedStats} onClose={() => setShowStats(false)} />}
      </section>
    </div>
  );
}

function PublicTimelinePanel({ timeline, onLoad }: { timeline: PublicTimelineResponse | null; onLoad: () => void }) {
  if (!timeline) return <EmptyState icon={<BookOpen />} text="共享时间线尚未载入" action="读取时间线" onAction={onLoad} />;
  return <Panel eyebrow="02 时间线" title="共享人生时间线" subtitle="查看这份档案已经走过的年份。"><div className="timeline">{timeline.turns.map((turn) => <TimelineRow key={turn.id} turn={turn} />)}</div></Panel>;
}

function SharedDeathPanel({ snapshot, onReport }: { snapshot: PublicLifeSnapshot; onReport: () => void }) {
  return <Panel eyebrow="03 死亡结算" title="共享人生结案" subtitle="这份人生档案已经抵达终点。"><div className="death-card"><div className="photo-stub" /><dl><dt>姓名</dt><dd>{snapshot.life.profile.name}</dd><dt>出生年份</dt><dd>{snapshot.life.profile.birth_year}</dd><dt>死亡年份</dt><dd>{snapshot.life.death_year}</dd><dt>享年</dt><dd>{snapshot.life.age}</dd><dt>死亡原因</dt><dd>{snapshot.life.death_cause}</dd></dl><blockquote>{snapshot.life.epitaph}</blockquote><div className="actions"><button className="primary" onClick={onReport}>查看完整报告</button></div></div></Panel>;
}

function GenerationStream({ status, buffer, active, mode, diffusing }: { status: string; buffer: string; active: boolean; mode: 'create' | 'year'; diffusing: boolean }) {
  if (!active) return null;
  const draft = extractGenerationDraft(buffer);
  const news = draft.news.length ? draft.news : [{}, {}, {}];
  const choices = draft.choices.length ? draft.choices : [{}, {}, {}];
  return (
    <section className={diffusing ? 'generation-stream diffusing' : 'generation-stream'}>
      <div className="generation-head"><span>{diffusing ? '扩散去噪' : '生成中'}</span><strong>{status || (diffusing ? '正在从噪声中还原人生档案...' : '正在整理人生档案...')}</strong></div>
      {diffusing && <div className="diffusion-meter" aria-hidden="true"><span /><span /><span /></div>}
      <header className="section-header"><span>{mode === 'create' ? '第一年正在形成' : '下一年正在形成'}</span><Search size={18} /></header>
      <div className="news-list generation-news">
        {news.slice(0, 3).map((item, index) => (
          <article key={`draft-news-${index}`} className="news growing-card">
            <b>{item.category || '新闻'}</b>
            <strong>{item.title || '正在生成新闻标题...'}</strong>
            <p>{item.summary || '世界线索正在写入档案。'}</p>
          </article>
        ))}
      </div>
      <article className="local-change growing-card"><h3>{draft.localChange?.title || '本地环境正在变化...'}</h3><p>{draft.localChange?.description || '城市、家庭和时代的压力正在汇入这一年。'}</p></article>
      <p className="personal-event growing-card">{draft.personalEvent || '个人事件正在生成...'}</p>
      <JournalEntry text={draft.yearJournal || '这一年的自述正在写入档案。'} growing />
      <h2>你的选择正在展开</h2>
      <div className="choices-grid">
        {choices.slice(0, 6).map((choice, index) => (
          <article key={`draft-choice-${index}`} className={`choice-card growing-card ${choice.category ?? 'stable'}`}>
            <div><span>{choice.category ? categoryLabels[choice.category] : '选择'}</span><strong>{choice.title || '正在生成选择标题...'}</strong></div>
            <p>{choice.description || '这条人生路径的描述正在写入。'}</p>
            <dl><dt>收益</dt><dd>{choice.gain || '待生成'}</dd><dt>代价</dt><dd>{choice.cost || '待生成'}</dd></dl>
            <button disabled>等待生成完成</button>
          </article>
        ))}
      </div>
    </section>
  );
}

function JournalEntry({ text, growing = false }: { text: string; growing?: boolean }) {
  return <article className={growing ? 'journal-entry growing-card' : 'journal-entry'}><span>年记</span><p>{text}</p></article>;
}

function TimelineRow({ turn }: { turn: AnnualTurn | PublicAnnualTurn }) {
  const [journalOpen, setJournalOpen] = useState(false);
  return (
    <article className={turn.selected_choice ? 'timeline-row done' : 'timeline-row'}>
      <time>{turn.year}<small>{turn.age}岁</small></time>
      <div>
        <p>{turn.personal_event}</p>
        {turn.year_journal && <button type="button" className="timeline-journal-button" onClick={() => setJournalOpen(true)}><BookOpen size={14} />年记</button>}
        {turn.selected_choice && <strong>选择：{turn.selected_choice.title}</strong>}
        {turn.collapsed_branches.length > 0 && <span>{turn.collapsed_branches.length} 条坍缩分支</span>}
      </div>
      {journalOpen && turn.year_journal && <JournalModal year={turn.year} age={turn.age} text={turn.year_journal} onClose={() => setJournalOpen(false)} />}
    </article>
  );
}

function RenameModal({ currentName, age, onSubmit, onClose }: { currentName: string; age: number; onSubmit: (newName: string) => Promise<RenameResult | null>; onClose: () => void }) {
  const [newName, setNewName] = useState(currentName);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<RenameResult | null>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!newName.trim()) return;
    setBusy(true);
    try {
      setResult(await onSubmit(newName.trim()));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="letter-overlay" role="dialog" aria-modal="true" aria-labelledby="rename-modal-title">
      <button className="letter-scrim" aria-label="关闭改名" onClick={onClose} />
      <section className="future-letter-modal rename-modal">
        <header>
          <span>{age >= 18 ? 'SELF RENAMING' : 'GUARDIAN APPROVAL'}</span>
          <button aria-label="关闭改名" onClick={onClose}><X size={18} /></button>
        </header>
        <div className="rename-modal-mark"><PenLine size={30} /></div>
        <h2 id="rename-modal-title">改名</h2>
        <form onSubmit={submit}>
          <label>新的名字<input value={newName} onChange={(event) => setNewName(event.target.value)} minLength={1} maxLength={32} autoFocus /></label>
          <button className="primary" disabled={busy || !newName.trim()}>{busy ? '等待回应' : age >= 18 ? '确认改名' : '提交给父母/监护人'}</button>
        </form>
        {result && <article className={result.approved ? 'rename-result approved' : 'rename-result rejected'}><strong>{result.approved ? '已批准' : '被拒绝'}</strong><p>{result.reason}</p></article>}
      </section>
    </div>
  );
}

function JournalModal({ year, age, text, onClose }: { year: number; age: number; text: string; onClose: () => void }) {
  return (
    <div className="letter-overlay" role="dialog" aria-modal="true" aria-labelledby="journal-modal-title">
      <button className="letter-scrim" aria-label="关闭年记" onClick={onClose} />
      <section className="future-letter-modal journal-modal">
        <header>
          <span>{year} 年 · {age} 岁</span>
          <button aria-label="关闭年记" onClick={onClose}><X size={18} /></button>
        </header>
        <article className="journal-entry">
          <span id="journal-modal-title">年记</span>
          <p>{text}</p>
        </article>
      </section>
    </div>
  );
}

function SealedFutureLetterModal({ notice, onClose }: { notice: SealedFutureLetterNotice; onClose: () => void }) {
  return (
    <div className="letter-overlay" role="dialog" aria-modal="true" aria-labelledby="sealed-letter-title">
      <button className="letter-scrim" aria-label="稍后再说" onClick={onClose} />
      <section className="future-letter-modal sealed">
        <header>
          <span>FUTURE LETTER GENERATED</span>
          <button aria-label="关闭未来信件提示" onClick={onClose}><X size={18} /></button>
        </header>
        <div className="future-letter-envelope"><Mail size={42} /><Lock size={18} /></div>
        <h2 id="sealed-letter-title">未来信件已生成</h2>
        <p>你写了一封信，但是现在似乎还不知道是什么内容。这封信已经被密封，将在未来的某个时刻自动送达。</p>
        <dl>
          <dt>写信时间</dt><dd>{notice.created_age} 岁 / {notice.created_year} 年</dd>
          <dt>送达时间</dt><dd>{notice.deliver_age} 岁 / {notice.deliver_year} 年</dd>
          <dt>封面提示</dt><dd>{notice.teaser}</dd>
        </dl>
        <div className="letter-actions"><button onClick={onClose}>稍后再说</button><button className="primary" onClick={onClose}><Send size={16} />锁定并寄往未来</button></div>
      </section>
    </div>
  );
}

function DeliveredFutureLettersModal({ letters, onClose }: { letters: DeliveredFutureLetter[]; onClose: () => void }) {
  const [index, setIndex] = useState(0);
  const letter = letters[Math.min(index, letters.length - 1)];
  const hasMore = index < letters.length - 1;

  return (
    <div className="letter-overlay" role="dialog" aria-modal="true" aria-labelledby="delivered-letter-title">
      <button className="letter-scrim" aria-label="关闭来自过去的信" onClick={onClose} />
      <section className="future-letter-modal delivered">
        <header>
          <span>PAST LETTER UNSEALED</span>
          <button aria-label="关闭来自过去的信" onClick={onClose}><X size={18} /></button>
        </header>
        <div className="delivered-letter-meta"><Mail size={20} /><span>{letter.created_age} 岁的你写给 {letter.deliver_age} 岁的你</span></div>
        <h2 id="delivered-letter-title">{letter.title}</h2>
        <article className="delivered-letter-body">{letter.sealed_body.split('\n').map((line, lineIndex) => <p key={`${letter.id}-${lineIndex}`}>{line || ' '}</p>)}</article>
        <dl>
          <dt>写于</dt><dd>{letter.created_year} 年</dd>
          <dt>送达</dt><dd>{letter.deliver_year} 年</dd>
        </dl>
        <div className="letter-actions">{hasMore ? <button className="primary" onClick={() => setIndex(index + 1)}>读下一封</button> : <button className="primary" onClick={onClose}>收进档案</button>}</div>
      </section>
    </div>
  );
}

function AdminLifeEditorModal({ snapshot, busy, onClose, onSave, onRevive }: { snapshot: LifeSnapshot; busy: boolean; onClose: () => void; onSave: (lifeId: string, payload: AdminLifeUpdate) => Promise<void>; onRevive: (lifeId: string) => Promise<void> }) {
  const life = snapshot.life;
  const [currentYear, setCurrentYear] = useState(life.current_year);
  const [age, setAge] = useState(life.age);
  const [isAlive, setIsAlive] = useState(life.is_alive);
  const [renameCount, setRenameCount] = useState(life.rename_count);
  const [deathYear, setDeathYear] = useState(life.death_year?.toString() ?? '');
  const [deathCause, setDeathCause] = useState(life.death_cause ?? '');
  const [epitaph, setEpitaph] = useState(life.epitaph ?? '');
  const [publicState, setPublicState] = useState<Record<string, number>>(life.public_state);
  const [hiddenState, setHiddenState] = useState<Record<string, number>>(life.hidden_state);

  useEffect(() => {
    setCurrentYear(life.current_year);
    setAge(life.age);
    setIsAlive(life.is_alive);
    setRenameCount(life.rename_count);
    setDeathYear(life.death_year?.toString() ?? '');
    setDeathCause(life.death_cause ?? '');
    setEpitaph(life.epitaph ?? '');
    setPublicState(life.public_state);
    setHiddenState(life.hidden_state);
  }, [snapshot]);
  const publicEntries = useMemo(() => Object.entries(publicState), [publicState]);
  const hiddenEntries = useMemo(() => Object.entries(hiddenState), [hiddenState]);

  function setStat(kind: 'public' | 'hidden', key: string, value: number) {
    const setter = kind === 'public' ? setPublicState : setHiddenState;
    setter((prev) => ({ ...prev, [key]: value }));
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const payload: AdminLifeUpdate = {
      current_year: currentYear,
      age,
      is_alive: isAlive,
      public_state: publicState,
      hidden_state: hiddenState,
      rename_count: renameCount,
      death_year: isAlive || !deathYear.trim() ? null : Number(deathYear),
      death_cause: isAlive ? null : deathCause.trim() || null,
      epitaph: isAlive ? null : epitaph.trim() || null
    };
    await onSave(life.id, payload);
  }

  async function revive() {
    await onRevive(life.id);
    setIsAlive(true);
    setDeathYear('');
    setDeathCause('');
    setEpitaph('');
  }

  return (
    <div className="letter-overlay" role="dialog" aria-modal="true" aria-labelledby="admin-life-editor-title">
      <button className="letter-scrim" aria-label="关闭人生参数" onClick={onClose} />
      <section className="future-letter-modal admin-life-editor">
        <header>
          <span>{life.id.slice(0, 8).toUpperCase()} · {life.profile.name}</span>
          <button aria-label="关闭人生参数" onClick={onClose}><X size={18} /></button>
        </header>
        <div className="admin-life-editor-title">
          <HeartPulse size={28} />
          <div>
            <h2 id="admin-life-editor-title">人生参数</h2>
            <p>{life.profile.birth_year} 年出生 · {life.profile.birth_place}</p>
          </div>
        </div>
        <form onSubmit={submit}>
          <div className="admin-life-editor-grid">
            <label>当前年份<input type="number" value={currentYear} min={1900} max={2200} onChange={(event) => setCurrentYear(Number(event.target.value))} /></label>
            <label>年龄<input type="number" value={age} min={0} max={200} onChange={(event) => setAge(Number(event.target.value))} /></label>
            <label>改名次数<input type="number" value={renameCount} min={0} max={99} onChange={(event) => setRenameCount(Number(event.target.value))} /></label>
            <label className="admin-toggle admin-life-alive"><input type="checkbox" checked={isAlive} onChange={(event) => setIsAlive(event.target.checked)} /><span>{isAlive ? '存活' : '死亡'}</span></label>
          </div>
          {!isAlive && (
            <div className="admin-life-death-fields">
              <label>死亡年份<input type="number" value={deathYear} min={1900} max={2200} onChange={(event) => setDeathYear(event.target.value)} /></label>
              <label>死亡原因<input value={deathCause} maxLength={300} onChange={(event) => setDeathCause(event.target.value)} /></label>
              <label className="wide">墓志铭<textarea value={epitaph} maxLength={300} onChange={(event) => setEpitaph(event.target.value)} /></label>
            </div>
          )}
          <div className="admin-state-editor">
            <section>
              <h3>公开属性</h3>
              <div className="admin-state-grid">
                {publicEntries.map(([key, value]) => (
                  <label key={key}>{attrLabels[key] ?? key}<input type="number" value={value} onChange={(event) => setStat('public', key, Number(event.target.value))} /></label>
                ))}
              </div>
            </section>
            <section>
              <h3>隐藏属性</h3>
              <div className="admin-state-grid">
                {hiddenEntries.map(([key, value]) => (
                  <label key={key}>{attrLabels[key] ?? key}<input type="number" value={value} onChange={(event) => setStat('hidden', key, Number(event.target.value))} /></label>
                ))}
              </div>
            </section>
          </div>
          <div className="letter-actions">
            {!life.is_alive && <button type="button" disabled={busy} onClick={revive}>救活</button>}
            <button type="button" onClick={onClose}>关闭</button>
            <button className="primary" disabled={busy}>保存参数</button>
          </div>
        </form>
      </section>
    </div>
  );
}

function StatsSheet({ stats, onClose }: { stats: [string, number][]; onClose: () => void }) {
  return <div className="stats-sheet" role="dialog" aria-modal="true"><button className="sheet-scrim" aria-label="关闭属性详情" onClick={onClose} /><section className="sheet-panel paper"><header><h2>属性详情</h2><button aria-label="关闭属性详情" onClick={onClose}><X size={18} /></button></header><div className="sheet-tabs"><span className="active">公开属性</span><span>隐藏属性</span></div><div className="stats-list sheet-stats">{stats.map(([key, value]) => <Stat key={key} label={attrLabels[key] ?? key} value={value} />)}</div></section></div>;
}

function ChoiceTransitionCard({ transition, style }: { transition: ChoiceTransition; style: CSSProperties }) {
  return <ChoiceCard choice={transition.choice} disabled className={`choice-transition-card ${transition.phase}`} style={style} onChoose={() => undefined} />;
}

function ChoiceCard({ choice, disabled, onChoose, className = '', style }: { choice: Choice; disabled: boolean; onChoose: (source: HTMLElement | null) => void; className?: string; style?: CSSProperties }) {
  const articleRef = useRef<HTMLElement | null>(null);
  return <article ref={articleRef} style={style} className={`choice-card ${choice.category}${className ? ` ${className}` : ''}`}><div><span>{categoryLabels[choice.category]}</span><strong>{choice.title}</strong></div><p>{choice.description}</p><dl><dt>收益</dt><dd>{choice.potential_gain}</dd><dt>代价</dt><dd>{choice.potential_cost}</dd></dl><EffectList effect={choice.estimated_effect} /><button disabled={disabled} onClick={() => onChoose(articleRef.current)}>选择这条路</button></article>;
}

function EffectList({ effect }: { effect: Record<string, number> }) {
  const visibleEffects = Object.entries(effect).filter(([key]) => key in attrLabels);
  if (!visibleEffects.length) return null;
  return <div className="effects">{visibleEffects.map(([key, value]) => <span key={key} className={value >= 0 ? 'plus' : 'minus'}>{attrLabels[key]} {value > 0 ? '+' : ''}{value}</span>)}</div>;
}

function Stat({ label, value }: { label: string; value: number }) {
  return <div className="stat"><span>{label}</span><div><i style={{ width: `${Math.max(4, value)}%` }} /></div><b>{value}</b></div>;
}

function TimelinePanel({ timeline, onLoad }: { timeline: TimelineResponse | null; onLoad: () => void }) {
  if (!timeline) return <EmptyState icon={<BookOpen />} text="时间线尚未载入" action="读取时间线" onAction={onLoad} />;
  return <Panel eyebrow="03 时间线" title="人生时间线" subtitle="查看你走过的路和坍缩分支。"><div className="timeline">{timeline.turns.map((turn) => <TimelineRow key={turn.id} turn={turn} />)}</div></Panel>;
}

function formatTokens(value: number) {
  return new Intl.NumberFormat('zh-CN').format(value);
}

function formatCost(value: number) {
  return `$${value.toFixed(4)}`;
}

function AdminPanel({ users, lives, models, modelUsage, settings, currentUserId, busy, onLoad, onCreate, onUpdate, onDelete, onLoadLives, onOpenLife, onArchiveLife, onDeleteLife, onReviveLife, onSaveModel, onSaveSettings }: { users: AdminUser[] | null; lives: AdminLifeSummary[] | null; models: AdminModelConfig[] | null; modelUsage: AdminModelUsageSummary | null; settings: SiteSettings | null; currentUserId: string; busy: boolean; onLoad: () => void; onCreate: (payload: AdminUserCreate) => void; onUpdate: (userId: string, payload: AdminUserUpdate) => void; onDelete: (userId: string) => void; onLoadLives: (userId?: string, includeArchived?: boolean) => void; onOpenLife: (lifeId: string) => void; onArchiveLife: (lifeId: string, archived: boolean) => void; onDeleteLife: (lifeId: string) => void; onReviveLife: (lifeId: string) => void; onSaveModel: (tier: ModelTier, payload: AdminModelConfigUpdate) => void; onSaveSettings: (payload: SiteSettingsUpdate) => void }) {
  const [activeTab, setActiveTab] = useState<'users' | 'lives' | 'models' | 'settings' | 'logs'>('users');
  const [selectedUserId, setSelectedUserId] = useState('');
  const [includeArchived, setIncludeArchived] = useState(true);
  const [showCreate, setShowCreate] = useState(false);
  const [newUsername, setNewUsername] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [newIsAdmin, setNewIsAdmin] = useState(false);
  const [newBeta, setNewBeta] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editUsername, setEditUsername] = useState('');
  const [editPassword, setEditPassword] = useState('');
  const [editHighLimit, setEditHighLimit] = useState('');
  const [editHighUsed, setEditHighUsed] = useState('');

  if (!users) return <EmptyState icon={<Shield />} text="后台用户列表尚未载入" action="读取后台" onAction={onLoad} />;
  const loadedUsers = users;

  function handleCreate(event: FormEvent) {
    event.preventDefault();
    if (!newUsername.trim() || !newPassword.trim()) return;
    onCreate({ username: newUsername.trim(), password: newPassword, is_admin: newIsAdmin, beta_enabled: newBeta });
    setNewUsername(''); setNewPassword(''); setNewIsAdmin(false); setNewBeta(false); setShowCreate(false);
  }

  function startEdit(item: AdminUser) {
    setEditingId(item.id);
    setEditUsername(item.username);
    setEditPassword('');
    setEditHighLimit(String(item.high_daily_limit));
    setEditHighUsed(String(item.high_used_today));
  }

  function saveEdit(userId: string) {
    const payload: AdminUserUpdate = {};
    const original = loadedUsers.find((item) => item.id === userId);
    const highLimit = Number.parseInt(editHighLimit, 10);
    const highUsed = Number.parseInt(editHighUsed, 10);
    if (editUsername.trim() && editUsername.trim() !== original?.username) payload.username = editUsername.trim();
    if (editPassword.trim()) payload.password = editPassword;
    if (Number.isFinite(highLimit) && highLimit >= 0 && highLimit !== original?.high_daily_limit) payload.high_daily_limit = highLimit;
    if (Number.isFinite(highUsed) && highUsed >= 0 && highUsed !== original?.high_used_today) payload.high_used_today = highUsed;
    if (Object.keys(payload).length > 0) onUpdate(userId, payload);
    setEditingId(null);
  }

  function changeLifeFilter(userId: string) {
    setSelectedUserId(userId);
    onLoadLives(userId || undefined, includeArchived);
  }

  function changeArchivedFilter(checked: boolean) {
    setIncludeArchived(checked);
    onLoadLives(selectedUserId || undefined, checked);
  }

  return (
    <Panel eyebrow="06 后台" title="后台工作台" subtitle="管理用户，并查看所有人生档案。">
      <div className="admin-tabs">
        <button className={activeTab === 'users' ? 'active' : ''} onClick={() => setActiveTab('users')}>用户</button>
        <button className={activeTab === 'lives' ? 'active' : ''} onClick={() => setActiveTab('lives')}>人生档案</button>
        <button className={activeTab === 'models' ? 'active' : ''} onClick={() => setActiveTab('models')}>模型</button>
        <button className={activeTab === 'settings' ? 'active' : ''} onClick={() => setActiveTab('settings')}>注册/邮件</button>
        <button className={activeTab === 'logs' ? 'active' : ''} onClick={() => setActiveTab('logs')}>请求日志</button>
      </div>

      {activeTab === 'users' && (
        <>
          <div className="admin-toolbar">
            <button className="primary" onClick={() => setShowCreate(!showCreate)}>{showCreate ? '取消' : '创建用户'}</button>
          </div>
          {showCreate && (
            <form className="admin-create-form" onSubmit={handleCreate}>
              <input type="text" placeholder="用户名（2-32位，支持中文）" value={newUsername} onChange={(event) => setNewUsername(event.target.value)} required minLength={2} maxLength={32} pattern="^[A-Za-z0-9_\-一-鿿]+$" />
              <input type="password" placeholder="密码（至少8位）" value={newPassword} onChange={(event) => setNewPassword(event.target.value)} required minLength={8} maxLength={128} />
              <label className="admin-toggle"><input type="checkbox" checked={newIsAdmin} onChange={(event) => setNewIsAdmin(event.target.checked)} /><span>管理员</span></label>
              <label className="admin-toggle"><input type="checkbox" checked={newBeta} onChange={(event) => setNewBeta(event.target.checked)} /><span>Beta</span></label>
              <button type="submit" className="primary" disabled={busy}>确认创建</button>
            </form>
          )}
          <div className="admin-users">
            <header><span>用户</span><span>档案</span><span>高级额度</span><span>管理员</span><span>Beta</span><span>封禁</span><span>操作</span></header>
            {loadedUsers.map((item) => {
              const isSelf = item.id === currentUserId;
              const editing = editingId === item.id;
              return (
                <article key={item.id} className={`admin-user-row${item.is_banned ? ' banned' : ''}`}>
                  <div className="admin-user-meta">
                    {editing ? (
                      <>
                        <input type="text" className="admin-edit-input" value={editUsername} onChange={(event) => setEditUsername(event.target.value)} minLength={3} maxLength={32} />
                        <input type="password" className="admin-edit-input" placeholder="新密码（留空不改）" value={editPassword} onChange={(event) => setEditPassword(event.target.value)} />
                      </>
                    ) : (
                      <>
                        <strong>{item.username}{isSelf ? '（你）' : ''}{item.is_guest ? ' 〔游客〕' : ''}</strong>
                        <small>{new Date(item.created_at).toLocaleString()}</small>
                      </>
                    )}
                  </div>
                  <span>{item.lives_count}</span>
                  <div className="admin-quota-cell">
                    {editing ? (
                      <>
                        <label><span>上限</span><input type="number" min={0} max={10000} value={editHighLimit} onChange={(event) => setEditHighLimit(event.target.value)} /></label>
                        <label><span>已用</span><input type="number" min={0} max={10000} value={editHighUsed} onChange={(event) => setEditHighUsed(event.target.value)} /></label>
                      </>
                    ) : (
                      <span>{item.high_used_today} / {item.high_daily_limit}</span>
                    )}
                  </div>
                  <label className="admin-toggle">
                    <input type="checkbox" checked={item.is_admin} disabled={busy || isSelf} onChange={(event) => onUpdate(item.id, { is_admin: event.target.checked })} />
                    <span>{item.is_admin ? '是' : '否'}</span>
                  </label>
                  <label className="admin-toggle">
                    <input type="checkbox" checked={item.beta_enabled} disabled={busy} onChange={(event) => onUpdate(item.id, { beta_enabled: event.target.checked })} />
                    <span>{item.beta_enabled ? '是' : '否'}</span>
                  </label>
                  <label className="admin-toggle">
                    <input type="checkbox" checked={item.is_banned} disabled={busy || isSelf} onChange={(event) => onUpdate(item.id, { is_banned: event.target.checked })} />
                    <span>{item.is_banned ? '已封' : '正常'}</span>
                  </label>
                  <div className="admin-actions">
                    {editing ? (
                      <>
                        <button className="primary small" disabled={busy} onClick={() => saveEdit(item.id)}>保存</button>
                        <button className="small" onClick={() => setEditingId(null)}>取消</button>
                      </>
                    ) : (
                      <>
                        <button className="small" disabled={busy} onClick={() => startEdit(item)}><PenLine size={14} /></button>
                        {!isSelf && <button className="small danger" disabled={busy} onClick={() => onDelete(item.id)}><Trash2 size={14} /></button>}
                      </>
                    )}
                  </div>
                </article>
              );
            })}
          </div>
        </>
      )}

      {activeTab === 'lives' && (
        <div className="admin-life-section">
          <div className="admin-filters">
            <label>按用户筛选</label>
            <select value={selectedUserId} onChange={(event) => changeLifeFilter(event.target.value)} disabled={busy}>
              <option value="">全部用户</option>
              {loadedUsers.map((item) => <option key={item.id} value={item.id}>{item.username}</option>)}
            </select>
            <label className="admin-toggle"><input type="checkbox" checked={includeArchived} onChange={(event) => changeArchivedFilter(event.target.checked)} disabled={busy} /><span>包含归档</span></label>
            <button onClick={() => onLoadLives(selectedUserId || undefined, includeArchived)} disabled={busy}>刷新</button>
          </div>
          {!lives ? (
            <EmptyState icon={<Archive />} text="人生档案列表尚未载入" action="读取档案" onAction={() => onLoadLives(selectedUserId || undefined, includeArchived)} />
          ) : (
            <div className="admin-lives">
              <header><span>人生</span><span>用户</span><span>出生</span><span>当前</span><span>状态</span><span>创建时间</span><span>操作</span></header>
              {lives.map((life) => {
                const archived = Boolean(life.archived_at);
                return (
                  <article key={life.id} className={`admin-life-row${archived ? ' archived' : ''}`}>
                    <strong>{life.name}</strong>
                    <span>{life.username ?? '未归属'}</span>
                    <span>{life.birth_year}</span>
                    <span>{life.current_year} / {life.age} 岁</span>
                    <span>{archived ? '已归档' : life.is_alive ? '存活' : '已死亡'}</span>
                    <small>{new Date(life.created_at).toLocaleString()}</small>
                    <div className="admin-actions">
                      <button className="small" disabled={busy} onClick={() => onOpenLife(life.id)}>参数</button>
                      {!life.is_alive && <button className="small" disabled={busy} onClick={() => onReviveLife(life.id)}>救活</button>}
                      <button className="small" disabled={busy} onClick={() => onArchiveLife(life.id, !archived)}>{archived ? '取消归档' : '归档'}</button>
                      <button className="small danger" disabled={busy} onClick={() => onDeleteLife(life.id)}><Trash2 size={14} /></button>
                    </div>
                  </article>
                );
              })}
            </div>
          )}
        </div>
      )}
      {activeTab === 'models' && (
        <div className="admin-model-section">
          {!models ? (
            <EmptyState icon={<Settings />} text="模型配置尚未载入" action="读取模型" onAction={onLoad} />
          ) : (
            <>
              {modelUsage && <AdminModelUsage usage={modelUsage} />}
              <div className="admin-models">
                <header><span>级别</span><span>状态</span><span>Base URL</span><span>模型</span><span>输入价</span><span>输出价</span><span>密钥</span><span>操作</span></header>
                {models.map((model) => <AdminModelRow key={model.tier} config={model} busy={busy} onSave={onSaveModel} />)}
              </div>
            </>
          )}
        </div>
      )}

      {activeTab === 'settings' && (
        <AdminSettingsTab settings={settings} busy={busy} onSave={onSaveSettings} onLoad={onLoad} />
      )}

      {activeTab === 'logs' && <AdminRequestLogs />}
    </Panel>
  );
}

function AdminRequestLogs() {
  const [data, setData] = useState<RequestLogsResponse | null>(null);
  const [page, setPage] = useState(1);
  const [filterUser, setFilterUser] = useState('');
  const [filterLife, setFilterLife] = useState('');
  const [filterModel, setFilterModel] = useState('');
  const [filterType, setFilterType] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const PAGE_SIZE = 50;

  async function load(p = page) {
    setLoading(true); setError('');
    try {
      const result = await getAdminRequestLogs({
        page: p, page_size: PAGE_SIZE,
        user_id: filterUser || undefined,
        life_id: filterLife || undefined,
        model: filterModel || undefined,
        request_type: filterType || undefined,
      });
      setData(result); setPage(p);
    } catch (err) {
      setError(err instanceof Error ? err.message : '加载失败');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => { load(1); }, []);

  const totalPages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1;

  function fmtMs(ms: number | null) {
    if (ms == null) return '—';
    return ms >= 1000 ? `${(ms / 1000).toFixed(1)}s` : `${ms}ms`;
  }

  function fmtCost(cost: number | null) {
    if (cost == null || cost === 0) return '—';
    return cost < 0.001 ? `$${(cost * 1000).toFixed(3)}m` : `$${cost.toFixed(4)}`;
  }

  return (
    <div className="admin-logs-section">
      <div className="admin-filters">
        <input placeholder="用户 ID" value={filterUser} onChange={(e) => setFilterUser(e.target.value)} />
        <input placeholder="档案 ID" value={filterLife} onChange={(e) => setFilterLife(e.target.value)} />
        <input placeholder="模型名" value={filterModel} onChange={(e) => setFilterModel(e.target.value)} />
        <select value={filterType} onChange={(e) => setFilterType(e.target.value)}>
          <option value="">全部类型</option>
          <option value="year_generation">year_generation</option>
          <option value="death_summary">death_summary</option>
          <option value="future_letter">future_letter</option>
          <option value="custom_choice_parse">custom_choice_parse</option>
          <option value="rename_approval">rename_approval</option>
        </select>
        <button onClick={() => load(1)} disabled={loading}>查询</button>
      </div>
      {error && <p className="error-msg">{error}</p>}
      {loading && <p className="muted-label">加载中…</p>}
      {data && (
        <>
          <div className="admin-logs-table">
            <header>
              <span>时间</span><span>用户</span><span>档案</span><span>类型</span><span>模型</span>
              <span>用时</span><span>首字</span><span>输入</span><span>输出</span><span>花费</span>
            </header>
            {data.items.length === 0 ? <p style={{ padding: '12px', color: 'var(--text-muted)' }}>无记录</p> : data.items.map((item) => (
              <article key={item.id} title={`tier: ${item.tier ?? '—'} | id: ${item.id}`}>
                <span>{new Date(item.created_at).toLocaleString()}</span>
                <span>{item.username ?? item.user_id?.slice(0, 8) ?? '—'}</span>
                <span className="log-life-id" title={item.life_id ?? ''}>{item.life_id ? item.life_id.slice(0, 8) : '—'}</span>
                <span>{item.request_type ?? '—'}</span>
                <span className="log-model">{item.model ?? '—'}</span>
                <span>{fmtMs(item.duration_ms)}</span>
                <span>{fmtMs(item.ttfb_ms)}</span>
                <span>{item.input_tokens ?? '—'}</span>
                <span>{item.output_tokens ?? '—'}</span>
                <span>{fmtCost(item.cost_usd)}</span>
              </article>
            ))}
          </div>
          <div className="admin-logs-pagination">
            <span>共 {data.total} 条</span>
            <button disabled={page <= 1 || loading} onClick={() => load(page - 1)}>上一页</button>
            <span>{page} / {totalPages}</span>
            <button disabled={page >= totalPages || loading} onClick={() => load(page + 1)}>下一页</button>
          </div>
        </>
      )}
    </div>
  );
}

function AdminModelUsage({ usage }: { usage: AdminModelUsageSummary }) {
  const metrics = [
    ['请求数', formatTokens(usage.total.requests)],
    ['输入 Tokens', formatTokens(usage.total.input_tokens)],
    ['输出 Tokens', formatTokens(usage.total.output_tokens)],
    ['总 Tokens', formatTokens(usage.total.total_tokens)],
    ['总费用', formatCost(usage.total.cost)]
  ];
  return (
    <div className="admin-usage">
      <div className="admin-usage-metrics">
        {metrics.map(([label, value]) => <div key={label} className="admin-usage-metric"><span>{label}</span><strong>{value}</strong></div>)}
      </div>
      <div className="admin-usage-tables">
        <section>
          <h3>按模型</h3>
          <div className="admin-usage-table by-model">
            <header><span>级别</span><span>模型</span><span>请求</span><span>输入</span><span>输出</span><span>总量</span><span>费用</span></header>
            {usage.by_model.length === 0 ? <p>暂无用量记录</p> : usage.by_model.map((item) => (
              <article key={`${item.tier}-${item.model}`}>
                <span>{tierLabels[item.tier]}</span><strong>{item.model}</strong><span>{formatTokens(item.requests)}</span><span>{formatTokens(item.input_tokens)}</span><span>{formatTokens(item.output_tokens)}</span><span>{formatTokens(item.total_tokens)}</span><span>{formatCost(item.cost)}</span>
              </article>
            ))}
          </div>
        </section>
        <section>
          <h3>按用户</h3>
          <div className="admin-usage-table by-user">
            <header><span>用户</span><span>请求</span><span>输入</span><span>输出</span><span>总量</span><span>费用</span></header>
            {usage.by_user.length === 0 ? <p>暂无用量记录</p> : usage.by_user.map((item) => (
              <article key={item.user_id}>
                <strong>{item.username ?? item.user_id.slice(0, 8)}</strong><span>{formatTokens(item.requests)}</span><span>{formatTokens(item.input_tokens)}</span><span>{formatTokens(item.output_tokens)}</span><span>{formatTokens(item.total_tokens)}</span><span>{formatCost(item.cost)}</span>
              </article>
            ))}
          </div>
        </section>
      </div>
    </div>
  );
}

function AdminSettingsTab({ settings, busy, onSave, onLoad }: { settings: SiteSettings | null; busy: boolean; onSave: (payload: SiteSettingsUpdate) => void; onLoad: () => void }) {
  const [domains, setDomains] = useState('');
  const [activationRequired, setActivationRequired] = useState(true);
  const [emailFrom, setEmailFrom] = useState('');
  const [emailFromName, setEmailFromName] = useState('');
  const [siteBaseUrl, setSiteBaseUrl] = useState('');

  useEffect(() => {
    if (settings) {
      setDomains(settings.allowed_email_domains);
      setActivationRequired(settings.activation_required.toLowerCase() === 'true' || settings.activation_required === '1');
      setEmailFrom(settings.email_from);
      setEmailFromName(settings.email_from_name);
      setSiteBaseUrl(settings.site_base_url);
    }
  }, [settings]);

  if (!settings) return <EmptyState icon={<Settings />} text="注册/邮件设置尚未载入" action="读取设置" onAction={onLoad} />;

  function handleSave(event: FormEvent) {
    event.preventDefault();
    onSave({
      allowed_email_domains: domains.trim(),
      activation_required: activationRequired ? 'true' : 'false',
      email_from: emailFrom.trim(),
      email_from_name: emailFromName.trim(),
      site_base_url: siteBaseUrl.trim(),
    });
  }

  return (
    <form className="admin-settings-form" onSubmit={handleSave}>
      <label>允许的邮箱域名<input value={domains} onChange={(event) => setDomains(event.target.value)} placeholder="qq.com,gmail.com" /><small>逗号分隔，留空则不限制</small></label>
      <label className="admin-toggle"><input type="checkbox" checked={activationRequired} onChange={(event) => setActivationRequired(event.target.checked)} /><span>注册后需要邮箱激活</span></label>
      <label>发件人地址<input value={emailFrom} onChange={(event) => setEmailFrom(event.target.value)} placeholder="register@altlife.top" /></label>
      <label>发件人名称<input value={emailFromName} onChange={(event) => setEmailFromName(event.target.value)} placeholder="AltLife" /></label>
      <label>站点地址<input value={siteBaseUrl} onChange={(event) => setSiteBaseUrl(event.target.value)} placeholder="https://altlife.top" /></label>
      <button type="submit" className="primary" disabled={busy}>{busy ? '保存中...' : '保存设置'}</button>
    </form>
  );
}

function AdminModelRow({ config, busy, onSave }: { config: AdminModelConfig; busy: boolean; onSave: (tier: ModelTier, payload: AdminModelConfigUpdate) => void }) {
  const [enabled, setEnabled] = useState(config.enabled);
  const [baseUrl, setBaseUrl] = useState(config.base_url ?? '');
  const [modelName, setModelName] = useState(config.model ?? '');
  const [inputCost, setInputCost] = useState(String(config.input_cost_per_million));
  const [outputCost, setOutputCost] = useState(String(config.output_cost_per_million));
  const [apiKey, setApiKey] = useState('');

  useEffect(() => {
    setEnabled(config.enabled);
    setBaseUrl(config.base_url ?? '');
    setModelName(config.model ?? '');
    setInputCost(String(config.input_cost_per_million));
    setOutputCost(String(config.output_cost_per_million));
    setApiKey('');
  }, [config]);

  function submit(event: FormEvent) {
    event.preventDefault();
    const inputPrice = Number.parseFloat(inputCost);
    const outputPrice = Number.parseFloat(outputCost);
    const payload: AdminModelConfigUpdate = {
      enabled,
      base_url: baseUrl.trim() || null,
      model: modelName.trim() || null,
      input_cost_per_million: Number.isFinite(inputPrice) && inputPrice >= 0 ? inputPrice : 0,
      output_cost_per_million: Number.isFinite(outputPrice) && outputPrice >= 0 ? outputPrice : 0
    };
    if (apiKey.trim()) payload.api_key = apiKey.trim();
    onSave(config.tier, payload);
  }

  return (
    <form className={config.enabled ? 'admin-model-row' : 'admin-model-row disabled'} onSubmit={submit}>
      <strong className="admin-model-name">{tierLabels[config.tier]}{betaTierSet.has(config.tier) && <span>Beta</span>}</strong>
      <label className="admin-toggle"><input type="checkbox" checked={enabled} disabled={busy} onChange={(event) => setEnabled(event.target.checked)} /><span>{enabled ? '启用' : '禁用'}</span></label>
      <input value={baseUrl} placeholder="默认 Base URL" onChange={(event) => setBaseUrl(event.target.value)} maxLength={300} />
      <input value={modelName} placeholder="默认模型名" onChange={(event) => setModelName(event.target.value)} maxLength={160} />
      <input type="number" min={0} step="0.0001" value={inputCost} placeholder="输入 $/1M" onChange={(event) => setInputCost(event.target.value)} />
      <input type="number" min={0} step="0.0001" value={outputCost} placeholder="输出 $/1M" onChange={(event) => setOutputCost(event.target.value)} />
      <input type="password" value={apiKey} placeholder={config.has_api_key ? '已配置，留空不改' : '未配置 API key'} onChange={(event) => setApiKey(event.target.value)} maxLength={4000} />
      <div className="admin-actions"><button className="primary small" disabled={busy}>保存</button></div>
    </form>
  );
}

function DeathPanel({ snapshot, onReport, onRestart }: { snapshot: LifeSnapshot; onReport: () => void; onRestart: () => void }) {
  return <Panel eyebrow="04 死亡结算" title="人生终结" subtitle="人生结案，生成终局报告。"><div className="death-card"><div className="photo-stub" /><dl><dt>姓名</dt><dd>{snapshot.life.profile.name}</dd><dt>出生年份</dt><dd>{snapshot.life.profile.birth_year}</dd><dt>死亡年份</dt><dd>{snapshot.life.death_year}</dd><dt>享年</dt><dd>{snapshot.life.age}</dd><dt>死亡原因</dt><dd>{snapshot.life.death_cause}</dd></dl><blockquote>{snapshot.life.epitaph}</blockquote><div className="actions"><button className="primary" onClick={onReport}>查看完整报告</button><button onClick={onRestart}><RotateCcw size={16} />重新开始人生</button></div></div></Panel>;
}

function ReportPanel({ report, onLoad }: { report: LifeReport | null; onLoad: () => void }) {
  const jsonUrl = useMemo(() => report ? URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], { type: 'application/json' })) : '', [report]);
  useEffect(() => {
    return () => { if (jsonUrl) URL.revokeObjectURL(jsonUrl); };
  }, [jsonUrl]);
  if (!report) return <EmptyState icon={<Download />} text="终局报告尚未生成" action="生成报告" onAction={onLoad} />;
  return <Panel eyebrow="05 报告" title="人生档案报告" subtitle="导出并分享你的完整人生档案。"><div className="report-layout"><article className="report-body"><h3>人生概述</h3><p>{report.world_evaluation}</p><h3>人生关键词</h3><div className="tag-line">{report.keywords.map((keyword) => <span key={keyword}>{attrLabels[keyword] ?? keyword}</span>)}</div><ReportList title="主要成就" items={report.achievements} /><ReportList title="主要遗憾" items={report.regrets} /><ReportList title="重要转折点" items={report.turning_points} /><ReportList title="最重要的选择" items={report.most_important_choices} /><ReportList title="完整时间线" items={report.full_timeline} /></article><aside className="report-preview"><strong>AltLife</strong><span>人生档案报告</span><small>{report.birth_year}-{report.death_year}</small><blockquote>{report.epitaph}</blockquote><a className="primary download" href={jsonUrl} download="altlife-report.json"><Download size={16} />导出 JSON</a><button onClick={() => window.print()}>打印报告</button></aside></div></Panel>;
}

function ReportList({ title, items }: { title: string; items: string[] }) {
  return <section className="report-section"><h3>{title}</h3>{items.map((item, index) => <p key={`${title}-${index}`}>{item}</p>)}</section>;
}

function EmptyState({ icon, text, action, onAction }: { icon: ReactNode; text: string; action: string; onAction: () => void }) {
  return <div className="empty paper">{icon}<p>{text}</p><button className="primary" onClick={onAction}>{action}</button></div>;
}

function Panel({ eyebrow, title, subtitle, children }: { eyebrow: string; title: string; subtitle: string; children: ReactNode }) {
  return <section className="panel"><header className="panel-head"><div><span>{eyebrow}</span><h2>{title}</h2><p>{subtitle}</p></div><Settings size={20} /></header><div className="paper panel-paper">{children}</div></section>;
}

// ── Room Components ────────────────────────────────────────────────────────

function RoomCreatePanel({ busy, onCreate }: { busy: boolean; onCreate: (mode: 'identical' | 'same_world', lifeCreate: LifeCreate) => void }) {
  const [mode, setMode] = useState<'identical' | 'same_world'>('identical');
  const [profile, setProfile] = useState<LifeCreate>(defaultProfile);
  function set<K extends keyof LifeCreate>(key: K, value: LifeCreate[K]) {
    setProfile((prev) => ({ ...prev, [key]: value }));
  }
  function toggle(key: 'personality' | 'talents' | 'weaknesses', value: string) {
    setProfile((prev) => {
      const exists = prev[key].includes(value);
      const next = exists ? prev[key].filter((item) => item !== value) : [...prev[key], value].slice(0, 4);
      return { ...prev, [key]: next.length ? next : [value] };
    });
  }
  return (
    <Panel eyebrow="联机对战" title="创建对局" subtitle="设定初始参数，邀请对手一起开始人生。">
      <div className="room-mode-picker">
        <button type="button" className={mode === 'identical' ? 'room-mode-btn active' : 'room-mode-btn'} onClick={() => setMode('identical')}>
          <strong>同一起点</strong>
          <span>两人从完全相同的参数出发</span>
        </button>
        <button type="button" className={mode === 'same_world' ? 'room-mode-btn active' : 'room-mode-btn'} onClick={() => setMode('same_world')}>
          <strong>同一世界</strong>
          <span>共享世界设定，各自设计角色</span>
        </button>
      </div>
      <form className="dossier-form" onSubmit={(e) => { e.preventDefault(); onCreate(mode, profile); }}>
        {mode === 'identical' && (
          <label>角色姓名（加入者可修改）<input value={profile.name} onChange={(e) => set('name', e.target.value)} /></label>
        )}
        <label>出生年份<input type="number" value={profile.birth_year} onChange={(e) => set('birth_year', Number(e.target.value))} /></label>
        <label className="wide">出生地<input value={profile.birth_place} onChange={(e) => set('birth_place', e.target.value)} /></label>
        {mode === 'identical' && <>
          <Select label="性别" value={profile.gender} onChange={(value) => set('gender', value as LifeCreate['gender'])} options={[['unspecified', '不预设'], ['female', '女性'], ['male', '男性'], ['nonbinary', '非二元'], ['fluid', '流动']]} />
          <Select label="家庭结构" value={profile.family_structure} onChange={(value) => set('family_structure', value as LifeCreate['family_structure'])} options={[['original', '原生家庭'], ['single_father', '单父'], ['single_mother', '单母'], ['father_stepmother', '父亲+继母'], ['mother_stepfather', '母亲+继父'], ['two_fathers', '双父'], ['two_mothers', '双母'], ['orphan', '孤儿'], ['guardians', '监护人']]} />
          <Select label="家庭经济" value={profile.family_economy} onChange={(value) => set('family_economy', value as LifeCreate['family_economy'])} options={[['poor', '贫困'], ['ordinary', '普通'], ['comfortable', '富裕'], ['wealthy', '非常富裕']]} />
          <Select label="家庭关系" value={profile.family_relationship} onChange={(value) => set('family_relationship', value as LifeCreate['family_relationship'])} options={[['distant', '疏远'], ['average', '一般'], ['warm', '和谐'], ['tense', '紧张']]} />
          <ChipGroup title="初始性格" values={chips.personality} selected={profile.personality} onToggle={(value) => toggle('personality', value)} />
          <ChipGroup title="天赋" values={chips.talents} selected={profile.talents} onToggle={(value) => toggle('talents', value)} />
          <ChipGroup title="弱点" values={chips.weaknesses} selected={profile.weaknesses} onToggle={(value) => toggle('weaknesses', value)} />
        </>}
        <Select label="世界风格" value={profile.world_style} onChange={(value) => set('world_style', value as LifeCreate['world_style'])} options={[['realistic', '现实主义'], ['accelerated', '加速时代'], ['turbulent', '动荡时代'], ['gentle', '温和世界']]} />
        <Select label="人生难度" value={profile.difficulty} onChange={(value) => set('difficulty', value as LifeCreate['difficulty'])} options={[['easy', '低'], ['normal', '普通'], ['hard', '高']]} />
        <button className="primary wide" disabled={busy}>{busy ? '创建中...' : '创建对局'}</button>
      </form>
    </Panel>
  );
}

function RoomLobbyPanel({ room, user, busy, onReady, onLeave }: { room: RoomState; user: UserProfile; busy: boolean; onReady: (name: string, override?: LifeCreate) => void; onLeave: () => void }) {
  const [charName, setCharName] = useState(user.username);
  const [copied, setCopied] = useState(false);
  const isSameWorld = room.mode === 'same_world';
  const [charProfile, setCharProfile] = useState<LifeCreate>(() => ({
    name: user.username,
    birth_year: room.life_create_data?.birth_year ?? 2000,
    birth_place: room.life_create_data?.birth_place ?? '未知',
    gender: 'unspecified' as const,
    family_structure: 'original' as const,
    family_economy: 'ordinary' as const,
    family_relationship: 'average' as const,
    personality: ['普通'],
    talents: ['无特别才能'],
    weaknesses: ['无特别弱点'],
    world_style: room.life_create_data?.world_style ?? 'realistic',
    difficulty: room.life_create_data?.difficulty ?? 'normal',
  }));
  function setP<K extends keyof LifeCreate>(key: K, value: LifeCreate[K]) {
    setCharProfile((prev) => ({ ...prev, [key]: value }));
  }
  function toggleP(key: 'personality' | 'talents' | 'weaknesses', value: string) {
    setCharProfile((prev) => {
      const exists = prev[key].includes(value);
      const next = exists ? prev[key].filter((item) => item !== value) : [...prev[key], value].slice(0, 4);
      return { ...prev, [key]: next.length ? next : [value] };
    });
  }

  const inviteUrl = `${window.location.origin}?room=${room.invite_token}`;
  const myMember = room.members.find((m) => m.user_id === user.id);
  const opponent = room.members.find((m) => m.user_id !== user.id);
  const isReady = Boolean(myMember?.is_ready);

  function copyInvite() {
    navigator.clipboard.writeText(inviteUrl).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    });
  }

  function handleReady() {
    if (isSameWorld) {
      onReady(charProfile.name.trim() || charName.trim(), { ...charProfile, name: charProfile.name.trim() || charName.trim() });
    } else {
      onReady(charName.trim());
    }
  }

  return (
    <Panel eyebrow="联机对战" title="等待对手加入" subtitle="将邀请链接发送给你的对手，双方准备就绪后对战开始。">
      <div className="room-lobby">
        <div className="room-invite-row">
          <input readOnly value={inviteUrl} />
          <button type="button" onClick={copyInvite}><Copy size={14} />{copied ? '已复制' : '复制'}</button>
        </div>
        <div className="room-member-slots">
          <div className={`room-member-slot${myMember?.is_ready ? ' ready' : ''}`}>
            <span className="room-avatar">{user.username.slice(0, 1).toUpperCase()}</span>
            <div>
              <strong>{user.username}</strong>
              <span>{myMember?.is_ready ? '已准备' : '未准备'}</span>
            </div>
            {myMember?.is_ready && <span className="ready-badge">✓</span>}
          </div>
          <div className={`room-member-slot${opponent?.is_ready ? ' ready' : ''} ${!opponent ? 'empty' : ''}`}>
            {opponent ? (
              <>
                <span className="room-avatar">{opponent.username.slice(0, 1).toUpperCase()}</span>
                <div>
                  <strong>{opponent.username}</strong>
                  <span>{opponent.is_ready ? '已准备' : '未准备'}</span>
                </div>
                {opponent.is_ready && <span className="ready-badge">✓</span>}
              </>
            ) : (
              <span className="room-waiting-text">等待对手加入...</span>
            )}
          </div>
        </div>
        {!isReady && !isSameWorld && (
          <div className="room-ready-form">
            <label>角色姓名<input value={charName} onChange={(e) => setCharName(e.target.value)} maxLength={32} /></label>
            <button className="primary" disabled={busy || !charName.trim()} onClick={handleReady}>准备就绪</button>
          </div>
        )}
        {!isReady && isSameWorld && (
          <div className="room-ready-form same-world-form">
            <p className="room-world-hint">世界设定由房主确定，请设计你自己的角色：</p>
            <label>角色姓名<input value={charProfile.name} onChange={(e) => setP('name', e.target.value)} maxLength={32} /></label>
            <Select label="性别" value={charProfile.gender} onChange={(v) => setP('gender', v as LifeCreate['gender'])} options={[['unspecified', '不预设'], ['female', '女性'], ['male', '男性'], ['nonbinary', '非二元'], ['fluid', '流动']]} />
            <Select label="家庭结构" value={charProfile.family_structure} onChange={(v) => setP('family_structure', v as LifeCreate['family_structure'])} options={[['original', '原生家庭'], ['single_father', '单父'], ['single_mother', '单母'], ['father_stepmother', '父亲+继母'], ['mother_stepfather', '母亲+继父'], ['two_fathers', '双父'], ['two_mothers', '双母'], ['orphan', '孤儿'], ['guardians', '监护人']]} />
            <Select label="家庭经济" value={charProfile.family_economy} onChange={(v) => setP('family_economy', v as LifeCreate['family_economy'])} options={[['poor', '贫困'], ['ordinary', '普通'], ['comfortable', '富裕'], ['wealthy', '非常富裕']]} />
            <Select label="家庭关系" value={charProfile.family_relationship} onChange={(v) => setP('family_relationship', v as LifeCreate['family_relationship'])} options={[['distant', '疏远'], ['average', '一般'], ['warm', '和谐'], ['tense', '紧张']]} />
            <ChipGroup title="初始性格" values={chips.personality} selected={charProfile.personality} onToggle={(v) => toggleP('personality', v)} />
            <ChipGroup title="天赋" values={chips.talents} selected={charProfile.talents} onToggle={(v) => toggleP('talents', v)} />
            <ChipGroup title="弱点" values={chips.weaknesses} selected={charProfile.weaknesses} onToggle={(v) => toggleP('weaknesses', v)} />
            <button className="primary wide" disabled={busy || !charProfile.name.trim()} onClick={handleReady}>准备就绪</button>
          </div>
        )}
        {isReady && <p className="room-waiting-text">已准备就绪，等待对手...</p>}
        <button className="danger" onClick={onLeave} disabled={busy}>离开对局</button>
      </div>
    </Panel>
  );
}

function RoomGamePanel({ room, user, mySnapshot, opponentSnapshot, busy, onChoice, onCustomCommit, transition, streamStatus, streamBuffer, streamDiffusing }: { room: RoomState; user: UserProfile; mySnapshot: LifeSnapshot | null; opponentSnapshot: PublicLifeSnapshot | null; busy: boolean; onChoice: (choice: Choice, source: HTMLElement | null) => void; onCustomCommit: (choice: Choice, source: HTMLElement | null) => void; transition: ChoiceTransitionView; streamStatus: string; streamBuffer: string; streamDiffusing: boolean }) {
  const opponentMember = room.members.find((m) => m.user_id !== user.id);
  const opponentLife = opponentSnapshot?.life ?? (opponentMember?.current_year ? {
    id: opponentMember.life_id ?? '',
    profile: { name: opponentMember.character_name ?? opponentMember.username } as LifeCreate,
    current_year: opponentMember.current_year,
    age: opponentMember.age ?? 0,
    is_alive: opponentMember.is_alive ?? true,
    public_state: opponentMember.public_state ?? {}
  } : null);

  const [collapsed, setCollapsed] = useState(false);
  const [pos, setPos] = useState<{ x: number; y: number } | null>(null);
  const dragging = useRef(false);
  const dragOffset = useRef({ x: 0, y: 0 });
  const cardRef = useRef<HTMLDivElement | null>(null);

  function onMouseDown(e: React.MouseEvent) {
    if ((e.target as HTMLElement).closest('button')) return;
    dragging.current = true;
    const rect = cardRef.current!.getBoundingClientRect();
    dragOffset.current = { x: e.clientX - rect.left, y: e.clientY - rect.top };
    e.preventDefault();
  }

  useEffect(() => {
    function onMouseMove(e: MouseEvent) {
      if (!dragging.current) return;
      setPos({ x: e.clientX - dragOffset.current.x, y: e.clientY - dragOffset.current.y });
    }
    function onMouseUp() { dragging.current = false; }
    window.addEventListener('mousemove', onMouseMove);
    window.addEventListener('mouseup', onMouseUp);
    return () => { window.removeEventListener('mousemove', onMouseMove); window.removeEventListener('mouseup', onMouseUp); };
  }, []);

  const cardStyle: CSSProperties = pos
    ? { position: 'fixed', left: pos.x, top: pos.y, right: 'auto', bottom: 'auto' }
    : { position: 'fixed', right: 20, top: 72 };

  const opponentName = opponentMember?.character_name ?? opponentMember?.username ?? '?';

  return (
    <div className="room-game-full">
      {mySnapshot?.current_turn
        ? <AnnualChoice turn={mySnapshot.current_turn} life={mySnapshot.life} busy={busy} transition={transition} streamStatus={streamStatus} streamBuffer={streamBuffer} streamDiffusing={streamDiffusing} onChoice={onChoice} onParseCustom={async () => ({ accepted: false, reason: '', choice: null })} onCustomCommit={onCustomCommit} onRename={async () => null} onTimeline={() => undefined} />
        : <div className="room-side-empty">正在生成第一年...</div>
      }

      {/* Floating opponent card */}
      <div ref={cardRef} className={`opp-float-card${collapsed ? ' collapsed' : ''}`} style={cardStyle} onMouseDown={onMouseDown}>
        {collapsed ? (
          <button className="opp-float-ball" title={`对手：${opponentName}`} onClick={() => setCollapsed(false)}>
            <span>{opponentName.slice(0, 1).toUpperCase()}</span>
            {opponentLife && <span className={`opp-ball-dot ${opponentLife.is_alive ? 'alive' : 'dead'}`} />}
          </button>
        ) : (
          <>
            <div className="opp-float-header">
              <span className="opp-float-name">{opponentName}</span>
              {opponentLife && <span className={`room-status-badge ${opponentLife.is_alive ? 'in_progress' : 'finished'}`}>{opponentLife.is_alive ? '进行中' : '已离世'}</span>}
              <button className="opp-float-collapse" onClick={() => setCollapsed(true)} title="收起">●</button>
            </div>
            {opponentLife ? (
              <>
                <div className="opp-float-year">{opponentLife.current_year} 年 · {opponentLife.age} 岁</div>
                {opponentSnapshot?.current_turn && (
                  <div className="opp-float-event">
                    <p>{opponentSnapshot.current_turn.personal_event}</p>
                  </div>
                )}
                <div className="opponent-state-bars">
                  {Object.entries(opponentLife.public_state).slice(0, 5).map(([key, value]) => (
                    <div key={key} className="opp-stat-row">
                      <span>{attrLabels[key] ?? key}</span>
                      <div className="opp-stat-bar"><div className="opp-stat-fill" style={{ width: `${Math.max(0, Math.min(100, value))}%` }} /></div>
                      <span>{value}</span>
                    </div>
                  ))}
                </div>
              </>
            ) : (
              <div className="opp-float-waiting">等待对手生成第一年...</div>
            )}
          </>
        )}
      </div>
    </div>
  );
}

export default App;
