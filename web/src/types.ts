export type Stage = {
  key: string;
  label: string;
  agent: string;
  desc: string;
};

export type Genre = {key: string; label: string; hint: string};
export type Style = {key: string; label: string; hint: string; swatch: string[]};

export type Catalog = {
  genres: Genre[];
  styles: Style[];
  stages: Stage[];
  workflow: {defaults: Params; videoBackends: Params['video_backend'][]; shotsPerPlot: number; durations: Record<number, number>};
  limits: {plots: [number, number]; shots: [number, number]; shotSeconds: number; idea: number};
  plotStages: Record<string, string>;
  atmospheres: Record<string, string>;
  shotSizes: Record<string, string>;
  cameraMoves: Record<string, string>;
  relationshipTypes: Record<string, string>;
};

export type StaleEntry = {reason: string; at: string; shots?: number[]; source?: string};
export type Intake = {mode: 'text' | 'json'; status?: string; at?: string};

export type Params = {
  plots: number;
  shots: number;
  shots_limit: number | null;
  shot_seconds: 5 | 10 | 15;
  genre: string;
  style: string;
  keywords: string[];
  protagonist: string;
  extra: string;
  video_backend: 'local' | 'api' | 'h3';
  gateway_id?: string | null;
  agent_id?: string | null;
  video_id?: string | null;
};

export type GatewayProfile = {
  id: string;
  name: string;
  base_url: string;
  text_model: string;
  image_model: string;
  has_api_key?: boolean;
  api_key?: string;
};

export type AgentProfile = {
  id: string;
  name: string;
  backend: string;
  auth: string;
  gateway_id: string;
  model: string;
};

export type VideoProfile = {
  id: string;
  name: string;
  backend: string;
  gateway_id: string;
  model: string;
  reference: string;
  resolution: string;
  h3_base_url: string;
  h3_model: string;
  h3_steps: number | string;
  h3_media: string;
  model_root: string;
  text_device: string;
  generation_device: string;
  keep_steps: number | string;
  seed: number | string;
  has_api_key?: boolean;
  api_key?: string;
};

export type Profiles = {
  gateways: GatewayProfile[];
  agents: AgentProfile[];
  videos: VideoProfile[];
  defaults: {gateway_id: string; agent_id: string; video_id: string};
};

export type ShotSchedule = {
  levels: number[][];
  boundaries: Array<{
    before: number; after: number; mode: 'parallel' | 'anchor' | 'serial';
    role: 'align' | 'reference' | null; score: number; shared: string[]; reason?: string;
  }>;
};

export type StageStatus = {schedule?: ShotSchedule; finished?: string; started?: string; error?: string;
  progress?: {done: number; total: number | null; detail: string}; [key: string]: unknown};

export type JobStatus = {state?: 'running' | 'done' | 'failed' | 'interrupted';
  stage?: string; detail?: string; updated?: string};

export type JobSummary = {
  updated?: number;
  final?: number;
  first?: number;
  reference?: number;
  id: string;
  title: string;
  idea: string;
  created: string;
  params: Partial<Params>;
  stages: Record<string, StageStatus>;
  status?: JobStatus;
  stale?: Record<string, StaleEntry>;
  intake?: Intake | null;
  running: boolean;
  external?: boolean;
  error: string;
};

export type Shot = {
  idx: number;
  plotId: number;
  location: string;
  shotSize: string;
  cameraMove: string;
  lens?: number;
  cameraNote?: string;
  beats?: {t0: number; t1: number; action: string; camera?: string}[];
  continuesPrevious?: boolean;
  startTime: number;
  ffDesc: string;
  motionDesc?: string;
  cast: string[];
  props: string[];
  dialogue: {character: string; line: string}[];
  audioDesc?: string;
  locationState?: string;
  timeOfDay?: string;
  propStates?: Record<string, string>;
  files: {proxy?: string; reference?: string; video?: string};
};

export type Chain = {
  script: {
    title: string;
    logline: string;
    toneAndTheme?: string;
    stylePrompt: string;
    visualStyle: string;
    genre: string;
    aspectRatio?: string;
    globalCharacters: {name: string; role: string; appearance: string; personality?: string}[];
    globalLocations: {name: string; description: string}[];
    globalProps: {name: string; description: string}[];
  };
  storyArc: Record<string, string>;
  plots: {
    plotId: number;
    title: string;
    actionPrompt: string;
    location: string;
    timeOfDay?: string;
    involvedCharacters: string[];
    plotStage: string;
    atmosphere: string;
    emotionalIntensity: number;
    keyProps: string[];
    locationState?: string;
    propStates?: Record<string, string>;
    goal: string;
    obstacle: string;
    choice: string;
    consequence: string;
    dialogueHint?: string;
    visualBeat?: string;
  }[];
  relationships: {fromPlotId: number; toPlotId: number; type: string; note: string}[];
};

export type Screenplay = {
  title: string;
  logline: string;
  genreNote: string;
  characters: {name: string; role: string; appearance: string}[];
  scenes: {
    plotId: number;
    sceneHeading: string;
    synopsis: string;
    actionBlock: string;
    dialogues: {character: string; line: string; parenthetical?: string}[];
  }[];
};

export type World = {
  units: string;
  up: string;
  locations: {name: string; module: string; bounds: number[][]; marks: {id: string; position: number[]; note?: string}[]; cameras: {id: string; fov: number; note?: string}[]; states: string[]; timesOfDay: string[]}[];
  characters: {name: string; height: number}[];
  props: {name: string; size: number[]; states: string[]}[];
  storyStates?: {locations: Record<string, {states: {id: string; text: string}[]; timesOfDay: string[]}>; props: Record<string, {states: {id: string; text: string}[]}>};
  history?: {shot: number; added: string[]; reasons?: string[]}[];
};

export type Library = {
  characters: {name: string; front: string; closeup: string; description: string}[];
  locations: {name: string; base: string; description: string; variants: {key: string; path: string; timeOfDay: string; state: string}[]}[];
  props: {name: string; base: string; description: string; states: {id: string; path: string; text: string}[]}[];
};

export type AssetOverride = {description?: string; promptExtra?: string; updated?: string};

export type JobDetail = {
  id: string;
  meta: {idea: string; title: string; created: string; params: Partial<Params>;
    stages: Record<string, StageStatus>; status?: JobStatus;
    stale?: Record<string, StaleEntry>; intake?: Intake | null; scriptMode?: string};
  running: boolean;
  error: string;
  chain: Chain | null;
  screenplay: Screenplay | null;
  world: World | null;
  shots: Shot[] | null;
  finalVersion?: number;
  hasSubtitles: boolean;
  shotTiming: {frames: number; seconds: number; requested: number; count: number; beats: number} | null;
  assets: Library | null;
  assetOverrides: Record<string, AssetOverride>;
  log: string[];
};

export type RebuildCounts = {
  shots_restaged: number;
  image_calls: number;
  video_clips: number;
  coder_sessions: number;
};

export type RebuildPlan = {
  revision?: string;
  ok: boolean;
  label: string;
  action: {type: string; stage?: string; shots?: number[]};
  stages: {stage: string; shots?: number[]}[];
  keep: string[];
  counts: RebuildCounts;
  archived?: string | null;
};

export type EditResult = {
  ok: boolean;
  error?: string;
  warnings?: string[];
  stale?: Record<string, StaleEntry>;
  affectedShots?: number[];
  affected_shots?: number[];
  rebuild?: Record<string, unknown>;
  screenplayValid?: boolean | null;
  storyboardValid?: boolean | null;
  worldChanged?: boolean;
  assetsChanged?: boolean;
  worldProblems?: string[];
};

export type Config = {
  video_backend: Params['video_backend'];
  defaults?: Record<string, string | number>;
  bounds?: Record<string, [number, number | null]>;
  choices?: Record<string, string[]>;
  default_coder_backend: string;
  default_coder_auth: string;
  config: Record<string, string | number | boolean>;
  profiles?: Profiles;
  has_api_key: boolean;
  has_video_api_key: boolean;
  has_coder_api_key: boolean;
  overridden: string[];
  catalog: Catalog;
  python: string;
  repo_root: string;
  checkpoint: string;
};

export type RunEvent =
  | {type: 'log'; job: string; line: string}
  | {type: 'jobs_changed'}
  | {type: 'hello'};

export type RunLogEvent = {
  time: string;
  run_id: string;
  event: string;
  stage?: string;
  shot?: number;
  window?: number;
  operation?: string;
  error?: string;
  attempt?: number;
  elapsed_ms?: number;
  http_status?: number;
  problems?: number;
  frames?: {file: string; line: number; function: string}[];
  [key: string]: unknown;
};

export type JobEvents = {
  runs: {run_id: string; operation: string; count: number; started: string; ended: string}[];
  events: RunLogEvent[];
  truncated: boolean;
};
