import {useI18n, type Locale, type MessageKey} from './i18n';
import {useEffect, useRef, useState, type ReactNode} from 'react';
import {Plus, Save, Search, Trash2, X} from 'lucide-react';
import type {AgentProfile, Config, GatewayProfile, Profiles, VideoProfile} from './types';

const CLI: Record<string, {name: string; login: string; account: string}> = {
  codex: {name: 'Codex CLI', login: 'codex login', account: 'ChatGPT'},
  copilot: {name: 'GitHub Copilot CLI', login: 'copilot login', account: 'GitHub Copilot'},
  claude: {name: 'Claude Code', login: 'claude auth login', account: 'Claude'},
};
const VIDEO_LABELS = {
  api: 'newProject.gatewayApiNoLocalGpuRequired',
  h3: 'newProject.h3Ref2vaServiceNoLocalGpu',
  local: 'newProject.localMinimaxH3OptionalRequiresA',
} as const satisfies Record<string, MessageKey>;

const EMPTY_PROFILES: Profiles = {gateways: [], agents: [], videos: [],
  defaults: {gateway_id: '', agent_id: '', video_id: ''}};

const RUNTIME_FIELDS: {key: string; label: MessageKey; hint: MessageKey}[] = [
  {key: 'shot_seconds', label: 'diagnostics.shotSeconds', hint: 'diagnostics.secondsHint'},
  {key: 'video_workers', label: 'diagnostics.workers', hint: 'diagnostics.workersHint'},
  {key: 'coder_repairs', label: 'settings.codingRepairAttempts', hint: 'settings.retriesAfterWorldOrShotValidation'},
  {key: 'image_workers', label: 'settings.concurrentImages', hint: 'settings.howManyReferenceImagesToDraw'},
  {key: 'coding_timeout', label: 'settings.codingTimeoutSeconds', hint: 'settings.anAttemptFailsWhenItTimes'},
  {key: 'clip_retries', label: 'settings.videoRetries', hint: 'settings.retriesPerFailedClip'},
];

const SECTION_IDS = ['general', 'gateways', 'agents', 'videos', 'defaults', 'runtime'];

function cloneProfiles(source?: Profiles): Profiles {
  const base = source ?? EMPTY_PROFILES;
  return JSON.parse(JSON.stringify({
    gateways: base.gateways ?? [],
    agents: base.agents ?? [],
    videos: base.videos ?? [],
    defaults: base.defaults ?? {gateway_id: '', agent_id: '', video_id: ''},
  })) as Profiles;
}

function runtimeValues(config: Config): Record<string, string> {
  return Object.fromEntries(RUNTIME_FIELDS.map((field) => [field.key, String(config.config[field.key] ?? config.defaults?.[field.key] ?? '')]));
}

function blankId(prefix: string, taken: string[]): string {
  let id = '';
  do {
    id = `${prefix}_${Math.random().toString(36).slice(2, 10)}`;
  } while (taken.includes(id));
  return id;
}

type LoginStatus = {key: MessageKey; values?: Record<string, string | number>};

function LoginCheck({backend}: {backend: string}) {
  const {t} = useI18n();
  const [checking, setChecking] = useState(false);
  const [status, setStatus] = useState<LoginStatus | null>(null);
  const cli = CLI[backend];
  if (!cli) return null;

  async function check() {
    setChecking(true);
    setStatus(null);
    try {
      const response = await fetch('/api/coder/login-check', {
        method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({backend}),
      });
      const data = await response.json();
      if (!response.ok) throw new Error();
      if (data.status === 'signed_in') setStatus({key: 'settings.localLoginDetectedQuotaAndModel'});
      else if (data.status === 'runtime') setStatus({key: 'settings.copilotCliFoundLoginAndAccess'});
      else if (data.status === 'missing') setStatus({key: 'workspace.couldNotFindCheckTheInstallation', values: {cli: cli.name}});
      else setStatus({key: 'settings.couldNotConfirmLoginRunThe'});
    } catch {
      setStatus({key: 'settings.checkFailedMakeSureTheWorkspace'});
    } finally {
      setChecking(false);
    }
  }

  return (
    <div className="coder-login">
      <p>{t('settings.onTheWorldmaxMachineRunTo', {command: cli.login, account: cli.account})}</p>
      <p>{t('settings.theCliSelectsTheModelYour')}</p>
      <button type="button" onClick={() => void check()} disabled={checking}>
        {checking ? t('settings.checking') : backend === 'copilot' ? t('settings.checkCliInstallation') : t('settings.checkLocalLogin')}
      </button>
      {status && <span role="status">{t(status.key, status.values)}</span>}
    </div>
  );
}

function ProfileField({label, children}: {label: string; children: ReactNode}) {
  return (
    <label className="profile-field">
      <span>{label}</span>
      {children}
    </label>
  );
}

export function SettingsView({config, onSaved, onClose}: {
  config: Config;
  onSaved: (config: Config) => void;
  onClose: () => void;
}) {
  const {t, errorText, locale, select} = useI18n();
  const [profiles, setProfiles] = useState<Profiles>(() => cloneProfiles(config.profiles));
  const [runtime, setRuntime] = useState<Record<string, string>>(() => runtimeValues(config));
  const [saveState, setSaveState] = useState<{ok: boolean; raw: string} | null>(null);
  const [saving, setSaving] = useState(false);
  const [section, setSection] = useState('general');
  const [query, setQuery] = useState('');
  const bodyRef = useRef<HTMLDivElement>(null);
  const normalizedQuery = query.trim().toLowerCase();

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !saving) onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose, saving]);

  // Highlight the section currently under the top of the scroll area.
  useEffect(() => {
    const body = bodyRef.current;
    if (!body || normalizedQuery) return;
    const onScroll = () => {
      const containerTop = body.getBoundingClientRect().top;
      let current = SECTION_IDS[0];
      for (const id of SECTION_IDS) {
        const element = document.getElementById(`settings-group-${id}`);
        if (element && element.getBoundingClientRect().top - containerTop < 60) current = id;
      }
      setSection(current);
    };
    body.addEventListener('scroll', onScroll, {passive: true});
    return () => body.removeEventListener('scroll', onScroll);
  }, [normalizedQuery]);

  async function save() {
    setSaving(true);
    setSaveState(null);
    try {
      const editable = Object.fromEntries(Object.entries(runtime).filter(([key]) => !config.overridden.includes(key)));
      const runtimeResponse = await fetch('/api/config', {
        method: 'PUT', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({...editable, profiles}),
      });
      const payload = await runtimeResponse.json();
      if (!runtimeResponse.ok) throw new Error(payload.error || 'save failed');
      onSaved(payload);
      setProfiles(cloneProfiles(payload.profiles));
      setRuntime(runtimeValues(payload));
      setSaveState({ok: true, raw: ''});
    } catch (error) {
      setSaveState({ok: false, raw: error instanceof Error ? error.message : String(error)});
    } finally {
      setSaving(false);
    }
  }

  function goToSection(id: string) {
    setSection(id);
    setQuery('');
    document.getElementById(`settings-group-${id}`)?.scrollIntoView({behavior: 'smooth', block: 'start'});
  }

  function matches(...texts: (string | undefined)[]) {
    return !normalizedQuery || texts.some((text) => (text ?? '').toLowerCase().includes(normalizedQuery));
  }

  const sectionTitles: Record<string, MessageKey> = {
    general: 'settings.general', gateways: 'settings.modelGateways', agents: 'settings.codingAgent',
    videos: 'settings.videoGeneration', defaults: 'settings.defaults', runtime: 'settings.execution',
  };
  const sectionVisible = (id: string): boolean => {
    if (!normalizedQuery) return true;
    if (id === 'general') return matches(t('workspace.interfaceLanguage'), t('settings.switchTheInterfaceLanguage'));
    if (id === 'gateways') {
      return matches(t('settings.modelGateways'), t('settings.modelGatewaysNote'),
        ...profiles.gateways.flatMap((item) => [item.name, item.base_url, item.text_model, item.image_model]));
    }
    if (id === 'agents') {
      return matches(t('settings.codingAgent'), t('settings.codingAgentsNote'),
        ...profiles.agents.flatMap((item) => [item.name, item.model, CLI[item.backend]?.name]));
    }
    if (id === 'videos') {
      return matches(t('settings.videoGeneration'), t('settings.videoGenerationNote'),
        ...profiles.videos.flatMap((item) => [item.name, item.model, item.h3_model, item.h3_base_url, item.model_root]));
    }
    if (id === 'defaults') return matches(t('settings.defaults'), t('settings.defaultsNote'));
    return RUNTIME_FIELDS.some((field) => matches(t(field.label), t(field.hint)));
  };

  // ---------------------------------------------------------------- profile mutations

  function updateGateway(id: string, patch: Partial<GatewayProfile>) {
    setProfiles((current) => ({...current,
      gateways: current.gateways.map((item) => item.id === id ? {...item, ...patch} : item)}));
  }
  function updateAgent(id: string, patch: Partial<AgentProfile>) {
    setProfiles((current) => ({...current,
      agents: current.agents.map((item) => item.id === id ? {...item, ...patch} : item)}));
  }
  function updateVideo(id: string, patch: Partial<VideoProfile>) {
    setProfiles((current) => ({...current,
      videos: current.videos.map((item) => item.id === id ? {...item, ...patch} : item)}));
  }
  function addGateway() {
    setProfiles((current) => ({...current, gateways: [...current.gateways, {
      id: blankId('gw', current.gateways.map((item) => item.id)), name: '', base_url: '',
      text_model: '', image_model: '',
    }]}));
  }
  function addAgent() {
    setProfiles((current) => ({...current, agents: [...current.agents, {
      id: blankId('ag', current.agents.map((item) => item.id)), name: '', backend: 'codex',
      auth: 'api', gateway_id: '', model: '',
    }]}));
  }
  function addVideo() {
    setProfiles((current) => ({...current, videos: [...current.videos, {
      id: blankId('vd', current.videos.map((item) => item.id)), name: '', backend: 'api',
      gateway_id: '', model: '', reference: 'reference', resolution: '',
      h3_base_url: 'http://127.0.0.1:30053', h3_model: '', h3_steps: 24, h3_media: 'inline',
      model_root: '', text_device: 'cuda:1', generation_device: 'cuda:0', keep_steps: 5, seed: 42,
    }]}));
  }
  function removeGateway(id: string) {
    if ([...profiles.agents, ...profiles.videos].some(item => item.gateway_id === id)) {
      setSaveState({ok: false, raw: t('settings.gatewayInUse')});
      return;
    }
    setProfiles((current) => ({
      ...current,
      gateways: current.gateways.filter((item) => item.id !== id),
      defaults: {...current.defaults, gateway_id: current.defaults.gateway_id === id ? '' : current.defaults.gateway_id},
    }));
  }
  function removeAgent(id: string) {
    setProfiles((current) => ({
      ...current,
      agents: current.agents.filter((item) => item.id !== id),
      defaults: {...current.defaults, agent_id: current.defaults.agent_id === id ? '' : current.defaults.agent_id},
    }));
  }
  function removeVideo(id: string) {
    setProfiles((current) => ({
      ...current,
      videos: current.videos.filter((item) => item.id !== id),
      defaults: {...current.defaults, video_id: current.defaults.video_id === id ? '' : current.defaults.video_id},
    }));
  }

  const gatewayOptions = profiles.gateways.map((item) => (
    <option key={item.id} value={item.id}>{item.name || item.id}</option>
  ));
  const profileName = (item: {name: string}) => item.name || t('settings.unnamed');

  return (
    <div className="dialog-backdrop" role="presentation" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
      <section className="settings-panel" role="dialog" aria-modal="true" aria-labelledby="settings-title">
        <header className="dialog-head">
          <div className="dialog-copy">
            <h2 id="settings-title">{t('app.settings')}</h2>
            <p>{config.repo_root} {t('settings.runningWith')} {config.python}</p>
          </div>
          <button type="button" className="icon-button" onClick={onClose} aria-label={t('assets.close')}><X size={18} /></button>
        </header>
        <div className="settings-layout">
          <nav className="settings-nav" aria-label={t('app.settings')}>
            <div className="settings-search">
              <Search size={14} aria-hidden="true" />
              <input type="text" value={query} placeholder={t('settings.searchSettings')}
                aria-label={t('settings.searchSettings')} onChange={(event) => setQuery(event.target.value)} />
            </div>
            <ul>
              {SECTION_IDS.filter(sectionVisible).map((id) => (
                <li key={id}>
                  <button type="button" className={section === id ? 'is-active' : ''}
                    aria-current={section === id ? 'true' : undefined} onClick={() => goToSection(id)}>
                    {t(sectionTitles[id])}
                  </button>
                </li>
              ))}
            </ul>
          </nav>
          <div className="settings-body" ref={bodyRef}>
            {sectionVisible('general') && (
              <section className="settings-group" id="settings-group-general">
                <header><h3>{t('settings.general')}</h3></header>
                <div className="settings-row">
                  <div className="settings-copy">
                    <span className="settings-row-label">{t('workspace.interfaceLanguage')}</span>
                    <small>{t('settings.switchTheInterfaceLanguage')}</small>
                  </div>
                  <div className="settings-control">
                    <select value={locale} aria-label={t('workspace.interfaceLanguage')}
                      onChange={(event) => select(event.target.value as Locale)}>
                      <option value="zh-CN" lang="zh-CN">简体中文</option>
                      <option value="en" lang="en">English</option>
                    </select>
                  </div>
                </div>
              </section>
            )}

            {sectionVisible('gateways') && (
              <section className="settings-group" id="settings-group-gateways">
                <header>
                  <h3>{t('settings.modelGateways')}</h3>
                  <p>{t('settings.modelGatewaysNote')}</p>
                </header>
                <div className="profile-list">
                  {profiles.gateways.map((gateway) => (
                    <article className="profile-card" data-profile="gateway" key={gateway.id}>
                      <header className="profile-card-head">
                        <strong>{profileName(gateway)}</strong> <code>{gateway.id}</code>
                        {profiles.defaults.gateway_id === gateway.id && <i>{t('settings.default')}</i>}
                        <button type="button" className="icon-button" aria-label={t('settings.removeProfile')}
                          title={t('settings.removeProfile')} onClick={() => removeGateway(gateway.id)}>
                          <Trash2 size={14} />
                        </button>
                      </header>
                      <div className="profile-grid">
                        <ProfileField label={t('settings.name')}>
                          <input type="text" value={gateway.name} autoComplete="off"
                            onChange={(event) => updateGateway(gateway.id, {name: event.target.value})} />
                        </ProfileField>
                        <ProfileField label={t('settings.baseUrl')}>
                          <input type="text" value={gateway.base_url} placeholder="https://api.example.com/v1" autoComplete="off"
                            onChange={(event) => updateGateway(gateway.id, {base_url: event.target.value})} />
                        </ProfileField>
                        <ProfileField label={t('settings.aPIKey')}>
                          <input type="password" value={gateway.api_key ?? ''} autoComplete="off"
                            placeholder={gateway.has_api_key ? t('settings.leaveBlankToKeepCurrentValue') : ''}
                            onChange={(event) => updateGateway(gateway.id, {api_key: event.target.value})} />
                        </ProfileField>
                        <ProfileField label={t('settings.textModel')}>
                          <input type="text" value={gateway.text_model} autoComplete="off"
                            onChange={(event) => updateGateway(gateway.id, {text_model: event.target.value})} />
                        </ProfileField>
                        <ProfileField label={t('settings.imageModel')}>
                          <input type="text" value={gateway.image_model} autoComplete="off"
                            onChange={(event) => updateGateway(gateway.id, {image_model: event.target.value})} />
                        </ProfileField>
                      </div>
                    </article>
                  ))}
                  {profiles.gateways.length === 0 && <p className="profile-empty">{t('settings.noModelGateways')}</p>}
                  <button type="button" className="profile-add" onClick={addGateway}>
                    <Plus size={14} /> {t('settings.addGateway')}
                  </button>
                </div>
              </section>
            )}

            {sectionVisible('agents') && (
              <section className="settings-group" id="settings-group-agents">
                <header>
                  <h3>{t('settings.codingAgent')}</h3>
                  <p>{t('settings.codingAgentsNote')}</p>
                </header>
                <div className="profile-list">
                  {profiles.agents.map((agent) => (
                    <article className="profile-card" data-profile="agent" key={agent.id}>
                      <header className="profile-card-head">
                        <strong>{profileName(agent)}</strong> <code>{agent.id}</code>
                        {profiles.defaults.agent_id === agent.id && <i>{t('settings.default')}</i>}
                        <button type="button" className="icon-button" aria-label={t('settings.removeProfile')}
                          title={t('settings.removeProfile')} onClick={() => removeAgent(agent.id)}>
                          <Trash2 size={14} />
                        </button>
                      </header>
                      <div className="profile-grid">
                        <ProfileField label={t('settings.name')}>
                          <input type="text" value={agent.name} autoComplete="off"
                            onChange={(event) => updateAgent(agent.id, {name: event.target.value})} />
                        </ProfileField>
                        <ProfileField label={t('settings.codingBackend')}>
                          <select value={agent.backend}
                            onChange={(event) => updateAgent(agent.id, {backend: event.target.value})}>
                            {Object.entries(CLI).map(([id, {name}]) => <option key={id} value={id}>{name}</option>)}
                          </select>
                        </ProfileField>
                        <ProfileField label={t('settings.authentication')}>
                          <select value={agent.auth}
                            onChange={(event) => updateAgent(agent.id, {auth: event.target.value})}>
                            <option value="api">{t('settings.gatewayApiDefault')}</option>
                            <option value="subscription">{t('settings.localCliLoginSubscription')}</option>
                          </select>
                        </ProfileField>
                        {agent.auth === 'api' && (
                          <>
                            <ProfileField label={t('settings.codingModel')}>
                              <input type="text" value={agent.model} autoComplete="off"
                                onChange={(event) => updateAgent(agent.id, {model: event.target.value})} />
                            </ProfileField>
                            <ProfileField label={t('settings.gateway')}>
                              <select value={agent.gateway_id}
                                onChange={(event) => updateAgent(agent.id, {gateway_id: event.target.value})}>
                                <option value="">{t('settings.defaultGatewayOption')}</option>
                                {gatewayOptions}
                              </select>
                            </ProfileField>
                          </>
                        )}
                      </div>
                      {agent.auth === 'subscription' && <LoginCheck key={`${agent.id}:${agent.backend}`} backend={agent.backend} />}
                    </article>
                  ))}
                  {profiles.agents.length === 0 && <p className="profile-empty">{t('settings.noCodingAgents')}</p>}
                  <button type="button" className="profile-add" onClick={addAgent}>
                    <Plus size={14} /> {t('settings.addCodingAgent')}
                  </button>
                </div>
              </section>
            )}

            {sectionVisible('videos') && (
              <section className="settings-group" id="settings-group-videos">
                <header>
                  <h3>{t('settings.videoGeneration')}</h3>
                  <p>{t('settings.videoGenerationNote')}</p>
                </header>
                <div className="profile-list">
                  {profiles.videos.map((video) => (
                    <article className="profile-card" data-profile="video" key={video.id}>
                      <header className="profile-card-head">
                        <strong>{profileName(video)}</strong> <code>{video.id}</code>
                        {profiles.defaults.video_id === video.id && <i>{t('settings.default')}</i>}
                        <button type="button" className="icon-button" aria-label={t('settings.removeProfile')}
                          title={t('settings.removeProfile')} onClick={() => removeVideo(video.id)}>
                          <Trash2 size={14} />
                        </button>
                      </header>
                      <div className="profile-grid">
                        <ProfileField label={t('settings.name')}>
                          <input type="text" value={video.name} autoComplete="off"
                            onChange={(event) => updateVideo(video.id, {name: event.target.value})} />
                        </ProfileField>
                        <ProfileField label={t('newProject.videoBackend')}>
                          <select value={video.backend}
                            onChange={(event) => updateVideo(video.id, {backend: event.target.value})}>
                            {(Object.keys(VIDEO_LABELS) as (keyof typeof VIDEO_LABELS)[]).map((key) => (
                              <option key={key} value={key}>{t(VIDEO_LABELS[key])}</option>
                            ))}
                          </select>
                        </ProfileField>
                        {video.backend === 'api' && (
                          <>
                            <ProfileField label={t('settings.gateway')}>
                              <select value={video.gateway_id}
                                onChange={(event) => updateVideo(video.id, {gateway_id: event.target.value})}>
                                <option value="">{t('settings.defaultGatewayOption')}</option>
                                {gatewayOptions}
                              </select>
                            </ProfileField>
                            <ProfileField label={t('settings.videoModel')}>
                              <input type="text" value={video.model} autoComplete="off"
                                onChange={(event) => updateVideo(video.id, {model: event.target.value})} />
                            </ProfileField>
                            <ProfileField label={t('settings.videoResolution')}>
                              <input type="text" value={video.resolution} autoComplete="off"
                                onChange={(event) => updateVideo(video.id, {resolution: event.target.value})} />
                            </ProfileField>
                            <ProfileField label={t('settings.referenceMode')}>
                              <select value={video.reference}
                                onChange={(event) => updateVideo(video.id, {reference: event.target.value})}>
                                <option value="reference">{t('settings.referenceVideo')}</option>
                                <option value="keyframes">{t('settings.referenceKeyframes')}</option>
                              </select>
                            </ProfileField>
                          </>
                        )}
                        {video.backend === 'h3' && (
                          <>
                            <ProfileField label={t('settings.h3ServiceUrl')}>
                              <input type="text" value={video.h3_base_url} autoComplete="off"
                                onChange={(event) => updateVideo(video.id, {h3_base_url: event.target.value})} />
                            </ProfileField>
                            <ProfileField label={t('settings.h3ModelPath')}>
                              <input type="text" value={video.h3_model} autoComplete="off"
                                onChange={(event) => updateVideo(video.id, {h3_model: event.target.value})} />
                            </ProfileField>
                            <ProfileField label={t('settings.h3InferenceSteps')}>
                              <input type="number" value={video.h3_steps}
                                onChange={(event) => updateVideo(video.id, {h3_steps: event.target.value})} />
                            </ProfileField>
                            <ProfileField label={t('settings.h3MediaTransport')}>
                              <select value={video.h3_media}
                                onChange={(event) => updateVideo(video.id, {h3_media: event.target.value})}>
                                <option value="inline">inline</option>
                                <option value="path">path</option>
                              </select>
                            </ProfileField>
                          </>
                        )}
                        {video.backend === 'local' && (
                          <>
                            <ProfileField label={t('settings.checkpointPath')}>
                              <input type="text" value={video.model_root} placeholder="models/MiniMax-H3-ref2va" autoComplete="off"
                                onChange={(event) => updateVideo(video.id, {model_root: event.target.value})} />
                            </ProfileField>
                            <ProfileField label={t('settings.textEncoderGpu')}>
                              <input type="text" value={video.text_device} autoComplete="off"
                                onChange={(event) => updateVideo(video.id, {text_device: event.target.value})} />
                            </ProfileField>
                            <ProfileField label={t('settings.generationGpu')}>
                              <input type="text" value={video.generation_device} autoComplete="off"
                                onChange={(event) => updateVideo(video.id, {generation_device: event.target.value})} />
                            </ProfileField>
                            <ProfileField label={t('settings.proxyGuidanceSteps')}>
                              <input type="number" value={video.keep_steps}
                                onChange={(event) => updateVideo(video.id, {keep_steps: event.target.value})} />
                            </ProfileField>
                            <ProfileField label={t('settings.randomSeed')}>
                              <input type="number" value={video.seed}
                                onChange={(event) => updateVideo(video.id, {seed: event.target.value})} />
                            </ProfileField>
                          </>
                        )}
                      </div>
                    </article>
                  ))}
                  {profiles.videos.length === 0 && <p className="profile-empty">{t('settings.noVideoServices')}</p>}
                  <button type="button" className="profile-add" onClick={addVideo}>
                    <Plus size={14} /> {t('settings.addVideoService')}
                  </button>
                </div>
              </section>
            )}

            {sectionVisible('defaults') && (
              <section className="settings-group" id="settings-group-defaults">
                <header>
                  <h3>{t('settings.defaults')}</h3>
                  <p>{t('settings.defaultsNote')}</p>
                </header>
                {([
                  ['gateway_id', 'settings.defaultGateway', profiles.gateways],
                  ['agent_id', 'settings.defaultCodingAgent', profiles.agents],
                  ['video_id', 'settings.defaultVideoService', profiles.videos],
                ] as const).map(([key, label, items]) => (
                  <div className="settings-row" key={key}>
                    <div className="settings-copy">
                      <span className="settings-row-label">{t(label)}</span>
                    </div>
                    <div className="settings-control">
                      <select value={profiles.defaults[key]} aria-label={t(label)}
                        onChange={(event) => setProfiles((current) => ({
                          ...current, defaults: {...current.defaults, [key]: event.target.value},
                        }))}>
                        <option value="">{t('settings.notSet')}</option>
                        {items.map((item) => <option key={item.id} value={item.id}>{profileName(item)}</option>)}
                      </select>
                    </div>
                  </div>
                ))}
              </section>
            )}

            {sectionVisible('runtime') && (
              <section className="settings-group" id="settings-group-runtime">
                <header>
                  <h3>{t('settings.execution')}</h3>
                  <p>{t('settings.theseSettingsAffectRuntimeAndCost')}</p>
                </header>
                {RUNTIME_FIELDS.map((field) => (
                  <div className="settings-row" key={field.key}>
                    <div className="settings-copy">
                      <span className="settings-row-label">
                        {t(field.label)}
                        {config.overridden.includes(field.key) && <i>{t('settings.environmentOverride')}</i>}
                      </span>
                      <small>{t(field.hint)}</small>
                    </div>
                    <div className="settings-control">
                      {field.key === 'shot_seconds' ? (
                        <select aria-label={t(field.label)} disabled={config.overridden.includes(field.key)}
                          value={runtime[field.key]} onChange={(event) => setRuntime({...runtime, [field.key]: event.target.value})}>
                          {(config.choices?.shot_seconds ?? [5, 10, 15]).map(value => <option key={value}>{value}</option>)}
                        </select>
                      ) : (
                        <input type="number" aria-label={t(field.label)} value={runtime[field.key]} autoComplete="off"
                          disabled={config.overridden.includes(field.key)} min={config.bounds?.[field.key]?.[0]}
                          max={config.bounds?.[field.key]?.[1] ?? undefined}
                          onChange={(event) => setRuntime({...runtime, [field.key]: event.target.value})} />
                      )}
                    </div>
                  </div>
                ))}
              </section>
            )}

            {normalizedQuery && !SECTION_IDS.some(sectionVisible) && (
              <p className="settings-empty">{t('settings.noMatchingSettingsFound')}</p>
            )}
          </div>
        </div>
        <footer className="dialog-actions">
          {saveState && <span className={saveState.ok ? 'save-ok' : 'save-error'}>{saveState.ok ? t('settings.savedToEnv') : errorText(saveState.raw)}</span>}
          <button type="button" onClick={onClose} disabled={saving}>{t('assets.close')}</button>
          <button type="button" className="primary" onClick={() => void save()} disabled={saving}>
            <Save size={15} /> {saving ? t('settings.saving') : t('settings.save')}
          </button>
        </footer>
      </section>
    </div>
  );
}
