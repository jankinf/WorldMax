import {useEffect, useState} from 'react';
import {Save, X} from 'lucide-react';
import type {Config} from './types';

const GROUPS: {title: string; note: string; fields: {key: string; label: string; hint: string; secret?: boolean; type?: 'text' | 'number'}[]}[] = [
  {
    title: '网关与模型',
    note: '剧本、图像和 coding agent 需要网关。视频默认也由网关生成。',
    fields: [
      {key: 'base_url', label: 'Base URL', hint: '填写兼容网关的 API 根地址，包含版本路径'},
      {key: 'api_key', label: 'API Key', hint: '文本、图像、视频与 coding agent 共用；留空表示沿用已保存的 key', secret: true},
      {key: 'text_model', label: '文本模型', hint: '情节链、剧本、分镜'},
      {key: 'image_model', label: '图像模型', hint: '资产库与参考帧'},
      {key: 'video_model', label: '视频模型（api 后端）', hint: '网关上的视频模型'},
      {key: 'video_base_url', label: '视频 Base URL', hint: '可选，留空沿用公共网关'},
      {key: 'video_api_key', label: '视频 API Key', hint: '可选，留空保留原值', secret: true},
      {key: 'video_resolution', label: '视频生成分辨率', hint: '按模型支持的规格填写，留空使用服务端默认值'},
    ],
  },
  {
    title: '编程智能体',
    note: '编写世界和镜头代码，审查代码与画面。请先安装所选 CLI，再选择支持该协议的模型。',
    fields: [
      {key: 'coder_backend', label: '编程后端', hint: 'Copilot 和 Codex 默认使用 Responses，Claude Code 使用 Messages'},
      {key: 'coder_model', label: '编程模型', hint: '填写网关中的模型 ID，需支持工具调用和图片输入'},
      {key: 'coder_base_url', label: '编程 Base URL', hint: '留空沿用公共网关。使用独立地址时需填写专用密钥'},
      {key: 'coder_api_key', label: '编程 API Key', hint: '留空保留原值，未配置时仅同一网关可沿用公共密钥', secret: true},
    ],
  },
  {
    title: '世界与视频',
    note: '默认用网关 API。选择本地 MiniMax-H3 时需要 GPU 和模型权重。',
    fields: [
      {key: 'video_backend', label: '视频后端', hint: 'api（默认）或 local'},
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
      {key: 'image_workers', label: '图像并发', hint: '同时画几张参考图', type: 'number'},
      {key: 'coding_timeout', label: '单次 coding 超时（秒）', hint: '超时视为本次失败', type: 'number'},
      {key: 'clip_retries', label: '视频重试次数', hint: '每段镜头失败后重试几次', type: 'number'},
    ],
  },
];

export function SettingsView({config, onSaved, onClose}: {
  config: Config;
  onSaved: (config: Config) => void;
  onClose: () => void;
}) {
  const [values, setValues] = useState<Record<string, string>>(() => {
    const initial: Record<string, string> = {};
    for (const group of GROUPS) for (const field of group.fields) initial[field.key] = String(config.config[field.key] ?? '');
    return initial;
  });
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
    try {
      const response = await fetch('/api/config', {
        method: 'PUT',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(values),
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error || 'save failed');
      onSaved(payload);
      setStatus('已保存到 .env');
      setValues((current) => ({...current, api_key: '', video_api_key: '', coder_api_key: ''}));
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
            <h2 id="settings-title">设置</h2>
            <p>{config.repo_root} · 运行用 {config.python}</p>
          </div>
          <button type="button" className="icon-button" onClick={onClose} aria-label="关闭"><X size={18} /></button>
        </header>
        <div className="settings-body">
          {GROUPS.map((group) => (
            <section className="config-group" key={group.title}>
              <header><h3>{group.title}</h3><p>{group.note}</p></header>
              {group.fields.map((field) => (
                <label key={field.key}>
                  <span>
                    {field.label}
                    {field.secret && <i className={configured(field.key) ? 'is-on' : ''}>{configured(field.key) ? '已配置' : '未配置'}</i>}
                    {config.overridden.includes(field.key) && <i>环境变量优先</i>}
                  </span>
                  {field.key === 'coder_backend' ? (
                    <select value={values.coder_backend || config.default_coder_backend}
                      onChange={(event) => setValues((current) => ({...current, coder_backend: event.target.value}))}>
                      {Object.entries({codex: 'Codex CLI', copilot: 'GitHub Copilot CLI', claude: 'Claude Code'})
                        .map(([id, name]) => (
                          <option key={id} value={id}>{name}{id === config.default_coder_backend ? '（默认）' : ''}</option>
                        ))}
                    </select>
                  ) : <input
                    type={field.secret ? 'password' : field.type === 'number' ? 'number' : 'text'}
                    value={values[field.key] ?? ''}
                    placeholder={field.secret ? '留空 = 不修改' : ''}
                    autoComplete="off"
                    onChange={(event) => setValues((current) => ({...current, [field.key]: event.target.value}))}
                  />}
                  <small>{field.hint}</small>
                </label>
              ))}
            </section>
          ))}
        </div>
        <footer className="dialog-actions">
          {status && <span className={status.startsWith('已保存') ? 'save-ok' : 'save-error'}>{status}</span>}
          <button type="button" onClick={onClose} disabled={saving}>关闭</button>
          <button type="button" className="primary" onClick={() => void save()} disabled={saving}>
            <Save size={15} /> {saving ? '保存中…' : '保存'}
          </button>
        </footer>
      </section>
    </div>
  );
}
