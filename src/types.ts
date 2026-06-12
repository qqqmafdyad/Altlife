export type PublicState = Record<string, number>;
export type HiddenState = Record<string, number>;
export type ModelTier = 'low' | 'mid' | 'high' | 'diffusion' | 'ultra' | 'router';

export type UserProfile = {
  id: string;
  username: string;
  email?: string | null;
  created_at: string;
  is_admin: boolean;
  beta_enabled: boolean;
  is_banned: boolean;
  is_active: boolean;
  is_guest: boolean;
};

export type AuthResponse = {
  user: UserProfile;
  session_token?: string | null;
  activation_required?: boolean;
};

export type CaptchaData = {
  captcha_id: string;
  image: string;
};

export type MeStats = {
  lives_count: number;
  high_used_today: number;
  high_daily_limit: number;
  created_at: string;
  is_active: boolean;
  email: string | null;
};

export type SiteSettings = {
  allowed_email_domains: string;
  activation_required: string;
  email_from: string;
  email_from_name: string;
  site_base_url: string;
};

export type SiteSettingsUpdate = {
  allowed_email_domains?: string;
  activation_required?: string;
  email_from?: string;
  email_from_name?: string;
  site_base_url?: string;
};

export type AdminUser = {
  id: string;
  username: string;
  created_at: string;
  is_admin: boolean;
  beta_enabled: boolean;
  is_banned: boolean;
  is_guest: boolean;
  lives_count: number;
  high_daily_limit: number;
  high_used_today: number;
};

export type AdminUserCreate = {
  username: string;
  password: string;
  is_admin?: boolean;
  beta_enabled?: boolean;
  is_banned?: boolean;
};

export type AdminUserUpdate = {
  username?: string;
  password?: string;
  is_admin?: boolean;
  beta_enabled?: boolean;
  is_banned?: boolean;
  high_daily_limit?: number;
  high_used_today?: number;
};

export type AdminLifeSummary = {
  id: string;
  name: string;
  user_id: string | null;
  username: string | null;
  birth_year: number;
  current_year: number;
  age: number;
  is_alive: boolean;
  archived_at: string | null;
  created_at: string;
};

export type AdminLifeUpdate = {
  current_year?: number;
  age?: number;
  is_alive?: boolean;
  public_state?: PublicState;
  hidden_state?: HiddenState;
  rename_count?: number;
  death_year?: number | null;
  death_cause?: string | null;
  epitaph?: string | null;
};

export type LifeSummary = {
  id: string;
  name: string;
  birth_year: number;
  current_year: number;
  age: number;
  is_alive: boolean;
  created_at: string;
};

export type LifeShareInfo = {
  token: string;
  share_path: string;
  created_at: string;
  is_active: boolean;
};

export type ModelTierStatus = {
  selected_tier: ModelTier;
  effective_tier: ModelTier;
  available_tiers: ModelTier[];
  beta_enabled: boolean;
  high_daily_limit: number;
  high_remaining: number;
  high_exhausted: boolean;
};

export type AdminModelConfig = {
  tier: ModelTier;
  enabled: boolean;
  has_api_key: boolean;
  base_url: string | null;
  model: string | null;
  input_cost_per_million: number;
  output_cost_per_million: number;
  updated_at: string | null;
};

export type AdminModelConfigUpdate = {
  enabled?: boolean;
  api_key?: string | null;
  base_url?: string | null;
  model?: string | null;
  input_cost_per_million?: number;
  output_cost_per_million?: number;
};

export type AdminModelUsageTotals = {
  requests: number;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  cost: number;
};

export type AdminModelUsageByModel = AdminModelUsageTotals & {
  tier: ModelTier;
  model: string;
};

export type AdminModelUsageByUser = AdminModelUsageTotals & {
  user_id: string;
  username: string | null;
};

export type AdminModelUsageSummary = {
  total: AdminModelUsageTotals;
  by_model: AdminModelUsageByModel[];
  by_user: AdminModelUsageByUser[];
};

export type LifeCreate = {
  name: string;
  birth_year: number;
  birth_place: string;
  gender: 'female' | 'male' | 'nonbinary' | 'fluid' | 'unspecified';
  family_structure: 'original' | 'single_father' | 'single_mother' | 'father_stepmother' | 'mother_stepfather' | 'two_fathers' | 'two_mothers' | 'orphan' | 'guardians';
  family_economy: 'poor' | 'ordinary' | 'comfortable' | 'wealthy';
  family_relationship: 'distant' | 'average' | 'warm' | 'tense';
  personality: string[];
  talents: string[];
  weaknesses: string[];
  world_style: 'realistic' | 'accelerated' | 'turbulent' | 'gentle';
  difficulty: 'easy' | 'normal' | 'hard';
};

export type NewsItem = {
  id: string;
  category: string;
  title: string;
  summary: string;
  effect: Record<string, number>;
};

export type LocalChange = {
  title: string;
  description: string;
  effect: Record<string, number>;
};

export type Choice = {
  id: string;
  category: 'stable' | 'adventure' | 'avoidance' | 'relationship' | 'self' | 'black_swan';
  title: string;
  description: string;
  potential_gain: string;
  potential_cost: string;
  estimated_effect: Record<string, number>;
  risk_level: number;
  requires?: string | null;
};

export type CollapsedBranch = {
  year: number;
  age: number;
  choice: Choice;
  brief_report: string;
};

export type RenameOpportunity = {
  reason: string;
  trigger: 'bad_name' | 'identity' | 'custom';
};

export type AnnualTurn = {
  id: string;
  life_id: string;
  year: number;
  age: number;
  public_state: PublicState;
  hidden_state: HiddenState;
  world_news: NewsItem[];
  local_change: LocalChange;
  personal_event: string;
  year_journal?: string | null;
  rename_opportunity?: RenameOpportunity | null;
  choices: Choice[];
  selected_choice?: Choice | null;
  applied_effect: Record<string, number>;
  collapsed_branches: CollapsedBranch[];
  premonition?: string | null;
};

export type Life = {
  id: string;
  profile: LifeCreate;
  current_year: number;
  age: number;
  is_alive: boolean;
  public_state: PublicState;
  hidden_state: HiddenState;
  rename_count: number;
  death_year?: number | null;
  death_cause?: string | null;
  epitaph?: string | null;
};

export type SealedFutureLetterNotice = {
  id: string;
  created_year: number;
  created_age: number;
  deliver_year: number;
  deliver_age: number;
  title: string;
  teaser: string;
};

export type DeliveredFutureLetter = SealedFutureLetterNotice & {
  sealed_body: string;
  delivered_at?: string | null;
};

export type LifeSnapshot = {
  life: Life;
  current_turn: AnnualTurn | null;
  due_letters: DeliveredFutureLetter[];
  new_letter_notice?: SealedFutureLetterNotice | null;
};

export type PublicAnnualTurn = {
  id: string;
  year: number;
  age: number;
  public_state: PublicState;
  world_news: NewsItem[];
  local_change: LocalChange;
  personal_event: string;
  year_journal?: string | null;
  rename_opportunity?: RenameOpportunity | null;
  choices: Choice[];
  selected_choice?: Choice | null;
  applied_effect: Record<string, number>;
  collapsed_branches: CollapsedBranch[];
  premonition?: string | null;
};

export type PublicLife = Omit<Life, 'hidden_state'>;

export type PublicLifeSnapshot = {
  life: PublicLife;
  current_turn: PublicAnnualTurn | null;
};

export type CustomChoicePreview = {
  accepted: boolean;
  reason: string;
  choice: Choice | null;
  rename_opportunity?: RenameOpportunity | null;
};

export type RenameResult = {
  approved: boolean;
  reason: string;
  snapshot: LifeSnapshot;
};

export type TimelineResponse = {
  life: Life;
  turns: AnnualTurn[];
  collapsed_branches: CollapsedBranch[];
};

export type PublicTimelineResponse = {
  life: PublicLife;
  turns: PublicAnnualTurn[];
  collapsed_branches: CollapsedBranch[];
};

export type LifeReport = {
  life_id: string;
  birth_year: number;
  death_year: number;
  age_at_death: number;
  death_cause: string;
  keywords: string[];
  achievements: string[];
  regrets: string[];
  turning_points: string[];
  most_important_choices: string[];
  unchosen_branches: CollapsedBranch[];
  world_evaluation: string;
  epitaph: string;
  full_timeline: string[];
};

export type RoomMode = 'identical' | 'same_world';
export type RoomStatus = 'waiting' | 'in_progress' | 'finished';

export type RoomMemberInfo = {
  user_id: string;
  username: string;
  life_id: string | null;
  character_name: string | null;
  is_ready: boolean;
  current_year: number | null;
  age: number | null;
  is_alive: boolean | null;
  public_state: Record<string, number> | null;
};

export type RoomState = {
  id: string;
  creator_id: string;
  mode: RoomMode;
  status: RoomStatus;
  invite_token: string;
  life_create_data: LifeCreate | null;
  members: RoomMemberInfo[];
  created_at: string;
};

export type RequestLogEntry = {
  id: string;
  created_at: string;
  user_id: string | null;
  username: string | null;
  life_id: string | null;
  request_type: string | null;
  tier: string | null;
  model: string | null;
  input_tokens: number | null;
  output_tokens: number | null;
  duration_ms: number | null;
  ttfb_ms: number | null;
  cost_usd: number | null;
};

export type RequestLogsResponse = {
  total: number;
  page: number;
  page_size: number;
  items: RequestLogEntry[];
};

