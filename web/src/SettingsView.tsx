import {LanguageSelect, useI18n, type MessageKey} from './i18n';
import {useEffect, useState} from 'react';
import {Save, X} from 'lucide-react';
import type {Config} from './types';

const CLI: Record<string, {name: string; login: string; account: string}> = {
  codex: {name: 'Codex CLI', login: 'codex login', account: 'ChatGPT'},
  copilot: {name: 'GitHub Copilot CLI', login: 'copilot login', account: 'GitHub Copilot'},
  claude: {name: 'Claude Code', login: 'claude auth login', account: 'Claude'},
};
const CODER_API_FIELDS = new Set(['coder_model', 'coder_base_url', 'coder_api_key']);

function LoginCheck({backend}: {backend: string}) {
  const {t, label} = useI18n();
  const [checking, setChecking] = useState(false);
  const [message, setMessage] = useState('');
  const cli = CLI[backend];
  if (!cli) return null;

  async function check() {
    setChecking(true);
    setMessage('');
    try {
      const response = await fetch('/api/coder/login-check', {
        method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({backend}),
      });
      const data = await response.json();
      if (!response.ok) throw new Error();
      if (data.status === 'signed_in') setMessage('已检测到本机登录。未检查剩余额度或模型权限。');
      else if (data.status === 'runtime') setMessage('已找到 Copilot CLI。登录和权限将在实际调用时确认。');
      else if (data.status === 'missing') setMessage('missing');
      else setMessage('未确认账号登录。请在终端执行上方命令，确认使用账号登录后重试。');
    } catch {
      setMessage('检查失败，请确认工作台服务正在运行。');
    } finally {
      setChecking(false);
    }
  }

  return (
    <div className="coder-login">
      <p>{t('在运行 WorldMax 的机器上执行')} <code>{cli.login}</code>{t('，使用')} {cli.account} {t('账号登录。已登录可跳过。')}</p>
      <p>{t('由 CLI 选择模型，额度和计费以账号方案为准。登录失败不会改用编程网关。')}</p>
      <button type="button" onClick={() => void check()} disabled={checking}>
        {checking ? t('检查中…') : backend === 'copilot' ? t('检查 CLI 安装') : t('检查本机登录')}
      </button>
      <span role="status">{message === 'missing' ? t('未找到 {cli}，请检查安装和 PATH。', {cli: cli.name}) : label(message)}</span>
    </div>
  );
}

const GROUPS: {title: MessageKey; note: MessageKey; fields: {key: string; label: MessageKey; hint: MessageKey; secret?: boolean; type?: 'text' | 'number'}[]}[] = [
  {
    title: '网关与模型',
    note: '剧本和图像需要网关。视频默认也由网关生成。',
    fields: [
      {key: 'base_url', label: 'Base URL', hint: '填写兼容网关的 API 根地址，包含版本路径'},
      {key: 'api_key', label: 'API Key', hint: '网关服务共用。留空保留原值', secret: true},
      {key: 'text_model', label: '文本模型', hint: '情节链、剧本、分镜'},
      {key: 'image_model', label: '图像模型', hint: '资产库与参考帧'},
      {key: 'video_model', label: '视频模型（api 后端）', hint: '网关上的视频模型'},
      {key: 'video_base_url', label: '视频 Base URL', hint: '留空沿用公共网关。使用独立地址时需填写专用密钥'},
      {key: 'video_api_key', label: '视频 API Key', hint: '留空保留原值，未配置时仅同一网关可沿用公共密钥', secret: true},
      {key: 'video_resolution', label: '视频生成分辨率', hint: '按模型支持的规格填写，留空使用服务端默认值'},
    ],
  },
  {
    title: '编程智能体',
    note: '用于编写场景、审查代码和画面。先在本机安装所选 CLI。',
    fields: [
      {key: 'coder_backend', label: '编程后端', hint: '选择要运行的 CLI'},
      {key: 'coder_auth', label: '认证方式', hint: '仅影响编程智能体。剧本、图像和视频仍按各自配置运行。'},
      {key: 'coder_model', label: '编程模型', hint: '填写支持工具调用和图片输入的模型 ID。Codex 和 Copilot 默认使用 Responses，Claude Code 使用 Messages'},
      {key: 'coder_base_url', label: '编程 Base URL', hint: '留空沿用公共网关。使用独立地址时需填写专用密钥'},
      {key: 'coder_api_key', label: '编程 API Key', hint: '留空保留原值，未配置时仅同一网关可沿用公共密钥', secret: true},
    ],
  },
  {
    title: '世界与视频',
    note: '默认用网关 API。本地 MiniMax-H3 需要 GPU 和权重；H3 ref2va 服务需要可达的服务地址和模型路径。',
    fields: [
      {key: 'video_backend', label: '视频后端', hint: 'api（默认）、h3 或 local'},
      {key: 'h3_base_url', label: 'H3 服务地址', hint: 'SGLang /v1/videos 的根地址，例如 http://127.0.0.1:30053'},
      {key: 'h3_model', label: 'H3 模型路径', hint: '服务所在机器上的模型路径，使用 h3 后端时必填'},
      {key: 'h3_steps', label: 'H3 推理步数', hint: '默认 24，范围 1–50', type: 'number'},
      {key: 'h3_media', label: 'H3 素材传递', hint: 'inline（内联 base64，默认）或 path（同机绝对路径）'},
      {key: 'shot_seconds', label: '默认镜头时长', hint: '新建任务的每镜秒数，已保存的任务沿用原值'},
      {key: 'video_reference', label: '视频参考模式', hint: 'reference 使用白模视频，keyframes 使用首尾帧'},
      {key: 'model_root', label: 'Checkpoint 路径', hint: 'MiniMax-H3-ref2va 目录'},
      {key: 'text_device', label: '文本编码 GPU', hint: '例如 cuda:1'},
      {key: 'generation_device', label: '生成 GPU', hint: '例如 cuda:0'},
      {key: 'keep_steps', label: 'proxy 约束步数', hint: '0–20；越大越贴合 proxy 的运动', type: 'number'},
      {key: 'seed', label: '随机种子', hint: '同一份输入可复现', type: 'number'},
    ],
  },
  {
    title: '运行',
    note: '影响耗时与花费。',
    fields: [
      {key: 'coder_repairs', label: 'coder 修复轮次', hint: '世界或镜头验证失败后再修几次', type: 'number'},
      {key: 'video_workers', label: '视频并发', hint: '同时提交的视频任务数，仅网关模式生效', type: 'number'},
      {key: 'image_workers', label: '图像并发', hint: '同时画几张参考图', type: 'number'},
      {key: 'coding_timeout', label: '单次 coding 超时（秒）', hint: '超时视为本次失败', type: 'number'},
      {key: 'clip_retries', label: '视频重试次数', hint: '每段镜头失败后重试几次', type: 'number'},
    ],
  },
];

function fieldValues(config: Config) {
  const values: Record<string, string> = {};
  for (const group of GROUPS) {
    for (const field of group.fields) values[field.key] = String(config.config[field.key] ?? '');
  }
  return values;
}

export function SettingsView({config, onSaved, onClose}: {
  config: Config;
  onSaved: (config: Config) => void;
  onClose: () => void;
}) {
  const {t, errorText} = useI18n();
  const [values, setValues] = useState(() => fieldValues(config));
  const backend = values.coder_backend || config.default_coder_backend;
  const auth = values.coder_auth || config.default_coder_auth;
  const visible = (key: string) => auth !== 'subscription' || !CODER_API_FIELDS.has(key);
  const [status, setStatus] = useState('');
  const configured = (key: string) => key === 'api_key' ? config.has_api_key
    : key === 'coder_api_key' ? config.has_coder_api_key : config.has_video_api_key;
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !saving) onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose, saving]);

  async function save() {
    setSaving(true);
    setStatus('');
    const changes = Object.fromEntries(Object.entries(values).filter(([key]) => {
      if (config.overridden.includes(key)) return false;
      return visible(key);
    }));
    try {
      const response = await fetch('/api/config', {
        method: 'PUT',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(changes),
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error || 'save failed');
      onSaved(payload);
      setStatus('已保存到 .env');
      setValues(fieldValues(payload));
    } catch (error) {
      setStatus(error instanceof Error ? error.message : String(error));
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="dialog-backdrop" role="presentation" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
      <section className="settings-panel" role="dialog" aria-modal="true" aria-labelledby="settings-title">
        <header className="dialog-head">
          <div className="dialog-copy">
            <h2 id="settings-title">{t('设置')}</h2>
            <p>{config.repo_root} {t('· 运行用')} {config.python}</p>
          </div>
          <LanguageSelect />
          <button type="button" className="icon-button" onClick={onClose} aria-label={t('关闭')}><X size={18} /></button>
        </header>
        <div className="settings-body">
          {GROUPS.map((group) => (
            <section className="config-group" key={group.title}>
              <header><h3>{t(group.title)}</h3><p>{t(group.note)}</p></header>
              {group.fields.filter((field) => visible(field.key)).map((field) => (
                <label key={field.key}>
                  <span>
                    {t(field.label)}
                    {field.secret && <i className={configured(field.key) ? 'is-on' : ''}>{configured(field.key) ? t('已配置') : t('未配置')}</i>}
                    {config.overridden.includes(field.key) && <i>{t('环境变量优先')}</i>}
                  </span>
                  {field.key === 'coder_backend' ? (
                    <select value={backend} disabled={config.overridden.includes(field.key)}
                      onChange={(event) => setValues((current) => ({...current, coder_backend: event.target.value}))}>
                      {Object.entries(CLI)
                        .map(([id, {name}]) => (
                          <option key={id} value={id}>{name}{id === config.default_coder_backend ? t('（默认）') : ''}</option>
                        ))}
                    </select>
                  ) : field.key === 'coder_auth' ? (
                    <select value={auth} disabled={config.overridden.includes(field.key)}
                      onChange={(event) => setValues((current) => ({...current, coder_auth: event.target.value}))}>
                      <option value="api">{t('网关 API（默认）')}</option>
                      <option value="subscription">{t('本机 CLI 登录（订阅）')}</option>
                    </select>
                  ) : config.choices?.[field.key] ? (
                    <select value={values[field.key] || config.defaults?.[field.key] || config.choices[field.key][0]}
                      disabled={config.overridden.includes(field.key)}
                      onChange={(event) => setValues((current) => ({...current, [field.key]: event.target.value}))}>
                      {config.choices[field.key].map(value => <option key={value}>{value}</option>)}
                    </select>
                  ) : <input
                    disabled={config.overridden.includes(field.key)}
                    type={field.secret ? 'password' : field.type === 'number' ? 'number' : 'text'}
                    value={values[field.key] ?? ''}
                    min={config.bounds?.[field.key]?.[0]} max={config.bounds?.[field.key]?.[1] ?? undefined}
                    placeholder={field.secret ? t('留空 = 不修改') : String(config.defaults?.[field.key] ?? '')}
                    autoComplete="off"
                    onChange={(event) => setValues((current) => ({...current, [field.key]: event.target.value}))}
                  />}
                  <small>{t(field.hint)}</small>
                </label>
              ))}
              {auth === 'subscription' && group.fields.some(({key}) => key === 'coder_auth') &&
                <LoginCheck key={backend} backend={backend} />}
            </section>
          ))}
        </div>
        <footer className="dialog-actions">
          {status && <span className={status === '已保存到 .env' ? 'save-ok' : 'save-error'}>{status === '已保存到 .env' ? t(status) : errorText(status)}</span>}
          <button type="button" onClick={onClose} disabled={saving}>{t('关闭')}</button>
          <button type="button" className="primary" onClick={() => void save()} disabled={saving}>
            <Save size={15} /> {saving ? t('保存中…') : t('保存')}
          </button>
        </footer>
      </section>
    </div>
  );
}
