import type { AdminLifeSummary, AdminLifeUpdate, AdminModelConfig, AdminModelConfigUpdate, AdminModelUsageSummary, AdminUser, AdminUserCreate, AdminUserUpdate, AuthResponse, CaptchaData, Choice, CustomChoicePreview, LifeCreate, LifeReport, LifeShareInfo, LifeSnapshot, LifeSummary, MeStats, ModelTier, ModelTierStatus, PublicLifeSnapshot, PublicTimelineResponse, RenameResult, RequestLogsResponse, RoomMode, RoomState, SiteSettings, SiteSettingsUpdate, TimelineResponse } from './types';

export type StreamHandlers = {
  onStatus?: (status: string) => void;
  onChunk?: (chunk: string) => void;
  onDiffusion?: (content: string) => void;
};

type StreamEvent<T> =
  | { type: 'status'; payload: string }
  | { type: 'chunk'; payload: string }
  | { type: 'diffusion'; payload: string }
  | { type: 'final'; payload: T }
  | { type: 'error'; payload: string };

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    credentials: 'include',
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers ?? {})
    }
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.detail ?? `Request failed: ${response.status}`);
  }
  return response.json();
}

async function publicRequest<T>(path: string): Promise<T> {
  const response = await fetch(path, {
    headers: { 'Content-Type': 'application/json' }
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.detail ?? `Request failed: ${response.status}`);
  }
  return response.json();
}

async function streamRequest<T>(path: string, init: RequestInit, handlers: StreamHandlers = {}): Promise<T> {
  const response = await fetch(path, {
    ...init,
    credentials: 'include',
    headers: {
      'Content-Type': 'application/json',
      ...(init.headers ?? {})
    }
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.detail ?? `Request failed: ${response.status}`);
  }
  if (!response.body) {
    return response.json();
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  let finalPayload: T | undefined;

  function consumeLine(line: string) {
    if (!line.trim()) return;
    const event = JSON.parse(line) as StreamEvent<T>;
    if (event.type === 'status') handlers.onStatus?.(event.payload);
    if (event.type === 'chunk') handlers.onChunk?.(event.payload);
    if (event.type === 'diffusion') handlers.onDiffusion?.(event.payload);
    if (event.type === 'final') finalPayload = event.payload;
    if (event.type === 'error') throw new Error(event.payload);
  }

  try {
    while (true) {
      const { value, done } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      const lines = buffer.split('\n');
      buffer = lines.pop() ?? '';
      for (const line of lines) consumeLine(line);
      if (done) break;
    }
    consumeLine(buffer);
  } finally {
    reader.releaseLock();
  }

  if (!finalPayload) {
    throw new Error('生成结束，但没有收到最终人生档案。');
  }
  return finalPayload;
}

export function getCaptcha() {
  return request<CaptchaData>('/api/auth/captcha');
}

export function register(username: string, password: string, email: string, captcha_id: string, captcha_answer: string) {
  return request<AuthResponse>('/api/auth/register', { method: 'POST', body: JSON.stringify({ username, password, email, captcha_id, captcha_answer }) });
}

export function login(identifier: string, password: string) {
  return request<AuthResponse>('/api/auth/login', { method: 'POST', body: JSON.stringify({ identifier, password }) });
}

export function resendActivation(email: string) {
  return request<{ ok: boolean }>('/api/auth/resend-activation', { method: 'POST', body: JSON.stringify({ email }) });
}

export function guestLogin() {
  return request<AuthResponse>('/api/auth/guest', { method: 'POST' });
}

export function getMyStats() {
  return request<MeStats>('/api/me/stats');
}

export function updateUsername(username: string) {
  return request<AuthResponse>('/api/me/username', { method: 'PATCH', body: JSON.stringify({ username }) });
}

export function logout() {
  return request<{ ok: boolean }>('/api/auth/logout', { method: 'POST' });
}

export function getMe() {
  return request<AuthResponse>('/api/auth/me');
}

export function bindEmail(email: string, captcha_id: string, captcha_answer: string) {
  return request<AuthResponse>('/api/me/bind-email', { method: 'POST', body: JSON.stringify({ email, captcha_id, captcha_answer }) });
}

export function listMyLives() {
  return request<LifeSummary[]>('/api/me/lives');
}

export function listAdminUsers() {
  return request<AdminUser[]>('/api/admin/users');
}

export function listAdminLives(userId?: string, includeArchived = true) {
  const params = new URLSearchParams();
  if (userId) params.set('user_id', userId);
  if (!includeArchived) params.set('include_archived', 'false');
  const query = params.toString() ? `?${params.toString()}` : '';
  return request<AdminLifeSummary[]>(`/api/admin/lives${query}`);
}

export function getAdminLife(lifeId: string) {
  return request<LifeSnapshot>(`/api/admin/lives/${lifeId}`);
}

export function updateAdminLife(lifeId: string, payload: AdminLifeUpdate) {
  return request<LifeSnapshot>(`/api/admin/lives/${lifeId}`, {
    method: 'PATCH',
    body: JSON.stringify(payload)
  });
}

export function reviveAdminLife(lifeId: string) {
  return request<LifeSnapshot>(`/api/admin/lives/${lifeId}/revive`, { method: 'POST' });
}

export function archiveAdminLife(lifeId: string) {
  return request<AdminLifeSummary>(`/api/admin/lives/${lifeId}/archive`, { method: 'POST' });
}

export function unarchiveAdminLife(lifeId: string) {
  return request<AdminLifeSummary>(`/api/admin/lives/${lifeId}/unarchive`, { method: 'POST' });
}

export function deleteAdminLife(lifeId: string) {
  return request<{ ok: boolean }>(`/api/admin/lives/${lifeId}`, { method: 'DELETE' });
}

export function createAdminUser(payload: AdminUserCreate) {
  return request<AdminUser>('/api/admin/users', {
    method: 'POST',
    body: JSON.stringify(payload)
  });
}

export function updateAdminUser(userId: string, payload: AdminUserUpdate) {
  return request<AdminUser>(`/api/admin/users/${userId}`, {
    method: 'PATCH',
    body: JSON.stringify(payload)
  });
}

export function deleteAdminUser(userId: string) {
  return request<{ ok: boolean }>(`/api/admin/users/${userId}`, { method: 'DELETE' });
}

export function listAdminModels() {
  return request<AdminModelConfig[]>('/api/admin/models');
}

export function getAdminModelUsage() {
  return request<AdminModelUsageSummary>('/api/admin/models/usage');
}

export function updateAdminModel(tier: ModelTier, payload: AdminModelConfigUpdate) {
  return request<AdminModelConfig>(`/api/admin/models/${tier}`, {
    method: 'PATCH',
    body: JSON.stringify(payload)
  });
}

export function getAdminSettings() {
  return request<SiteSettings>('/api/admin/settings');
}

export function updateAdminSettings(payload: SiteSettingsUpdate) {
  return request<SiteSettings>('/api/admin/settings', {
    method: 'PATCH',
    body: JSON.stringify(payload)
  });
}

export function getModelTier() {
  return request<ModelTierStatus>('/api/me/model-tier');
}

export function setModelTier(tier: ModelTier) {
  return request<ModelTierStatus>('/api/me/model-tier', { method: 'PUT', body: JSON.stringify({ tier }) });
}

export function getLifeShare(lifeId: string) {
  return request<LifeShareInfo | null>(`/api/me/lives/${lifeId}/share`);
}

export function createLifeShare(lifeId: string) {
  return request<LifeShareInfo>(`/api/me/lives/${lifeId}/share`, { method: 'POST' });
}

export function revokeLifeShare(lifeId: string) {
  return request<{ ok: boolean }>(`/api/me/lives/${lifeId}/share`, { method: 'DELETE' });
}

export function createLife(payload: LifeCreate) {
  return request<LifeSnapshot>('/api/lives', { method: 'POST', body: JSON.stringify(payload) });
}

export function createLifeStream(payload: LifeCreate, handlers?: StreamHandlers) {
  return streamRequest<LifeSnapshot>('/api/lives/stream', { method: 'POST', body: JSON.stringify(payload) }, handlers);
}

export function getLife(lifeId: string) {
  return request<LifeSnapshot>(`/api/lives/${lifeId}`);
}

export function submitChoice(lifeId: string, choiceId: string) {
  return request<LifeSnapshot>(`/api/lives/${lifeId}/choices`, {
    method: 'POST',
    body: JSON.stringify({ choice_id: choiceId })
  });
}

export function submitChoiceStream(lifeId: string, choiceId: string, handlers?: StreamHandlers) {
  return streamRequest<LifeSnapshot>(`/api/lives/${lifeId}/choices/stream`, {
    method: 'POST',
    body: JSON.stringify({ choice_id: choiceId })
  }, handlers);
}

export function parseCustomChoice(lifeId: string, text: string) {
  return request<CustomChoicePreview>(`/api/lives/${lifeId}/custom-choice`, {
    method: 'POST',
    body: JSON.stringify({ text })
  });
}

export function commitCustomChoice(lifeId: string, choice: Choice) {
  return request<LifeSnapshot>(`/api/lives/${lifeId}/custom-choice/commit`, {
    method: 'POST',
    body: JSON.stringify({ choice })
  });
}

export function commitCustomChoiceStream(lifeId: string, choice: Choice, handlers?: StreamHandlers) {
  return streamRequest<LifeSnapshot>(`/api/lives/${lifeId}/custom-choice/commit/stream`, {
    method: 'POST',
    body: JSON.stringify({ choice })
  }, handlers);
}

export function renameLife(lifeId: string, newName: string) {
  return request<RenameResult>(`/api/lives/${lifeId}/rename`, {
    method: 'POST',
    body: JSON.stringify({ new_name: newName })
  });
}

export function getTimeline(lifeId: string) {
  return request<TimelineResponse>(`/api/lives/${lifeId}/timeline`);
}


export function getReport(lifeId: string) {
  return request<LifeReport>(`/api/lives/${lifeId}/report`);
}

export function getSharedLife(token: string) {
  return publicRequest<PublicLifeSnapshot>(`/api/share/${token}`);
}

export function getSharedTimeline(token: string) {
  return publicRequest<PublicTimelineResponse>(`/api/share/${token}/timeline`);
}

export function getSharedReport(token: string) {
  return publicRequest<LifeReport>(`/api/share/${token}/report`);
}

export function createRoom(mode: RoomMode, lifeCreate: LifeCreate) {
  return request<RoomState>('/api/rooms', { method: 'POST', body: JSON.stringify({ mode, life_create: lifeCreate }) });
}

export function getActiveRoom() {
  return request<RoomState | null>('/api/rooms/active');
}

export function getRoom(roomId: string) {
  return request<RoomState>(`/api/rooms/${roomId}`);
}

export function joinRoom(inviteToken: string) {
  return request<RoomState>(`/api/rooms/join/${inviteToken}`, { method: 'POST' });
}

export function setRoomReady(roomId: string, payload: { character_name: string; life_create_override?: LifeCreate }) {
  return request<RoomState>(`/api/rooms/${roomId}/ready`, { method: 'POST', body: JSON.stringify(payload) });
}

export function leaveRoom(roomId: string) {
  return request<{ ok: boolean }>(`/api/rooms/${roomId}/leave`, { method: 'POST' });
}

export function getAdminRequestLogs(params: {
  page?: number;
  page_size?: number;
  user_id?: string;
  life_id?: string;
  model?: string;
  request_type?: string;
}) {
  const q = new URLSearchParams();
  if (params.page) q.set('page', String(params.page));
  if (params.page_size) q.set('page_size', String(params.page_size));
  if (params.user_id) q.set('user_id', params.user_id);
  if (params.life_id) q.set('life_id', params.life_id);
  if (params.model) q.set('model', params.model);
  if (params.request_type) q.set('request_type', params.request_type);
  return request<RequestLogsResponse>(`/api/admin/request-logs?${q.toString()}`);
}
