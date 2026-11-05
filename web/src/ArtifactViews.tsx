import {useMemo, useState} from 'react';
import {Download, ExternalLink, Play, ScrollText, Film, MapPin, Users} from 'lucide-react';
import {artifactUrl} from './api';
import {AssetDialog, type AssetTarget} from './AssetDialog';
import {EditButton} from './editing';
import {PlotEditor} from './PlotEditor';
import {ScreenplayEditor} from './ScreenplayEditor';
import {StoryboardEditor} from './StoryboardEditor';
import {WorldReviseDialog} from './WorldReviseDialog';
import type {Catalog, EditResult, JobDetail} from './types';

type Props = {
  job: JobDetail;
  catalog: Catalog;
  onSaved: (result: EditResult, message: string) => void;
  onRequestRebuild: (request: Record<string, unknown>) => void;
};

const STAGE_TO_TAB: Record<string, string> = {
  script: 'plot', world: 'world', storyboard: 'storyboard', assets: 'assets',
  shots: 'shots', references: 'shots', video: 'shots', final: 'final',
};

export function tabForStage(stage: string): string {
  return STAGE_TO_TAB[stage] || 'script';
}

export function ArtifactView({job, tab, catalog, onSaved, onRequestRebuild}: Props & {tab: string}) {
  switch (tab) {
    case 'plot':
      return <PlotView key={job.id} job={job} catalog={catalog} onSaved={onSaved} />;
    case 'screenplay':
      return <ScreenplayView key={job.id} job={job} onSaved={onSaved} />;
    case 'world':
      return <WorldView key={job.id} job={job} onSaved={onSaved} />;
    case 'storyboard':
      return <StoryboardView key={job.id} job={job} catalog={catalog} onSaved={onSaved} />;
    case 'assets':
      return <AssetsView key={job.id} job={job} onSaved={onSaved} />;
    case 'shots':
      return <ShotsView key={job.id} job={job} onRequestRebuild={onRequestRebuild} />;
    case 'final':
      return <FinalView key={job.id} job={job} />;
    default:
      return null;
  }
}

export const TABS = [
  {key: 'plot', label: '情节链'},
  {key: 'screenplay', label: '剧本'},
  {key: 'world', label: '世界'},
  {key: 'storyboard', label: '分镜'},
  {key: 'assets', label: '资产库'},
  {key: 'shots', label: '镜头'},
  {key: 'final', label: '成片'},
  {key: 'log', label: '运行日志'},
];

function Empty({children}: {children: string}) {
  return <div className="artifact-empty">{children}</div>;
}

function PlotView({job, catalog, onSaved}: {
  job: JobDetail; catalog: Catalog; onSaved: (result: EditResult, message: string) => void;
}) {
  const [editing, setEditing] = useState(false);
  const chain = job.chain;
  if (!chain) return <Empty>情节链还没有生成。</Empty>;
  if (editing) {
    return <PlotEditor key={job.id} job={job} catalog={catalog}
      onSaved={(result, message) => { setEditing(false); onSaved(result, message); }}
      onCancel={() => setEditing(false)} />;
  }
  return (
    <div className="artifact-stack">
      <header className="artifact-head">
        <div>
          <h2>{chain.script.title || job.meta.title || '未命名'}</h2>
          <p>{chain.script.logline}</p>
        </div>
        <div className="artifact-actions">
          <span className="tag">{chain.plots.length} 情节</span>
          <EditButton onClick={() => setEditing(true)} disabled={job.running} />
        </div>
      </header>
      <div className="chip-row">
        {chain.script.globalCharacters.map((character) => (
          <span className="chip" key={character.name} title={character.appearance}>
            <Users size={12} /> {character.name}<em>{character.role}</em>
          </span>
        ))}
        {chain.script.globalLocations.map((location) => (
          <span className="chip" key={location.name} title={location.description}><MapPin size={12} /> {location.name}</span>
        ))}
      </div>
      <ol className="beat-list">
        {chain.plots.map((plot) => (
          <li key={plot.plotId}>
            <div className="beat-head">
              <b>{plot.plotId}</b>
              <strong>{plot.title}</strong>
              <span className="tag">{plot.plotStage}</span>
              <span className="tag is-muted">{plot.location}</span>
              <span className="tag is-muted">{plot.atmosphere}</span>
              <span className="intensity" title="情绪强度">{'●'.repeat(Math.max(1, Math.round(plot.emotionalIntensity / 2)))}</span>
            </div>
            <p>{plot.actionPrompt}</p>
            <dl>
              <div><dt>目标</dt><dd>{plot.goal}</dd></div>
              <div><dt>阻力</dt><dd>{plot.obstacle}</dd></div>
              <div><dt>选择</dt><dd>{plot.choice}</dd></div>
              <div><dt>后果</dt><dd>{plot.consequence}</dd></div>
            </dl>
            {(plot.locationState || Object.keys(plot.propStates || {}).length > 0) && (
              <p className="beat-state">变化：{[plot.locationState, ...Object.entries(plot.propStates || {}).map(([n, s]) => `${n} — ${s}`)].filter(Boolean).join('；')}</p>
            )}
          </li>
        ))}
      </ol>
    </div>
  );
}

function ScreenplayView({job, onSaved}: {
  job: JobDetail; onSaved: (result: EditResult, message: string) => void;
}) {
  const [editing, setEditing] = useState(false);
  const screenplay = job.screenplay;
  if (!screenplay) return <Empty>剧本还没有写完（或者只跑了情节链阶段）。</Empty>;
  if (editing) {
    return <ScreenplayEditor key={job.id} job={job}
      onSaved={(result, message) => { setEditing(false); onSaved(result, message); }}
      onCancel={() => setEditing(false)} />;
  }
  return (
    <div className="artifact-stack">
      <header className="artifact-head">
        <div><h2>{screenplay.title}</h2><p>{screenplay.genreNote}</p></div>
        <div className="artifact-actions">
          <a className="ghost-button" href={artifactUrl(job.id, 'script/screenplay.txt')} target="_blank" rel="noreferrer">
            <Download size={14} /> 纯文本
          </a>
          <EditButton onClick={() => setEditing(true)} disabled={job.running} />
        </div>
      </header>
      <div className="screenplay">
        {screenplay.scenes.map((scene) => (
          <section key={scene.plotId}>
            <h3><span>情节 {scene.plotId}</span>{scene.sceneHeading}</h3>
            <p className="synopsis">{scene.synopsis}</p>
            <p className="action">{scene.actionBlock}</p>
            {scene.dialogues.length > 0 ? (
              <ul className="dialogue">
                {scene.dialogues.map((line, index) => (
                  <li key={index}><b>{line.character}</b>{line.parenthetical && <em>（{line.parenthetical}）</em>}：{line.line}</li>
                ))}
              </ul>
            ) : <p className="muted">（本场无对白）</p>}
          </section>
        ))}
      </div>
    </div>
  );
}

function WorldView({job, onSaved}: {
  job: JobDetail; onSaved: (result: EditResult, message: string) => void;
}) {
  const [revising, setRevising] = useState(false);
  const world = job.world;
  if (!world) return <Empty>世界还没有建好。</Empty>;
  const blocked = Boolean(job.meta.stale?.world);
  return (
    <div className="artifact-stack">
      <header className="artifact-head">
        <div><h2>世界</h2><p>{world.locations.length} 个场景 · {world.characters.length} 个角色 · {world.props.length} 个道具 · 单位 {world.units}</p></div>
        <div className="artifact-actions">
          <a className="ghost-button" href={artifactUrl(job.id, 'world/preview.png')} target="_blank" rel="noreferrer">
            <ExternalLink size={14} /> 世界预览
          </a>
          <EditButton label="修改世界" disabled={job.running || blocked} onClick={() => setRevising(true)} />
        </div>
      </header>
      {blocked && <p className="hint">情节链改动了世界输入；先重建世界，再做自然语言修改。</p>}
      {revising && (
        <WorldReviseDialog job={job}
          onStarted={(message) => onSaved({ok: true}, message)}
          onClose={() => setRevising(false)} />
      )}
      <div className="world-grid">
        {world.locations.map((location) => (
          <figure key={location.name}>
            <img src={artifactUrl(job.id, `world/views/location_${world.locations.indexOf(location)}.png`)} alt={location.name} loading="lazy" />
            <figcaption>
              <strong>{location.name}</strong>
              <span>{location.marks.length} 个点位 · {location.cameras.length} 个机位 · {(location.timesOfDay || []).join('、') || '单一光照'}</span>
            </figcaption>
          </figure>
        ))}
      </div>
      {world.props.length > 0 && (
        <div className="prop-strip">
          {world.props.map((prop, index) => (
            <figure key={prop.name}>
              <img src={artifactUrl(job.id, `world/views/prop_${index}.png`)} alt={prop.name} loading="lazy" />
              <figcaption>{prop.name}</figcaption>
            </figure>
          ))}
        </div>
      )}
      {world.history && world.history.length > 0 && (
        <details className="history">
          <summary><ScrollText size={14} /> 世界里长出来的东西（{world.history.length}）</summary>
          <ul>{world.history.map((entry) => (
            <li key={entry.shot}>镜头 {entry.shot}：{entry.added.join('、')}{entry.reasons?.filter(Boolean).length ? ` — ${entry.reasons.filter(Boolean).join('；')}` : ''}</li>
          ))}</ul>
        </details>
      )}
    </div>
  );
}

function StoryboardView({job, catalog, onSaved}: {
  job: JobDetail; catalog: Catalog; onSaved: (result: EditResult, message: string) => void;
}) {
  const [editing, setEditing] = useState(false);
  const shots = job.shots;
  if (!shots || shots.length === 0) return <Empty>分镜还没有做（世界建好之后才会做）。</Empty>;
  if (editing) {
    return <StoryboardEditor key={job.id} job={job} catalog={catalog}
      onSaved={(result, message) => { setEditing(false); onSaved(result, message); }}
      onCancel={() => setEditing(false)} />;
  }
  return (
    <div className="artifact-stack">
      <header className="artifact-head">
        <div><h2>分镜</h2><p>{shots.length} 个镜头 · 每个 {shots[0] ? '5.04' : ''} 秒 · 共约 {Math.round(shots.length * 5.0416)} 秒</p></div>
        <div className="artifact-actions">
          <EditButton onClick={() => setEditing(true)} disabled={job.running || !job.world} />
        </div>
      </header>
      <table className="shot-table">
        <thead><tr><th>#</th><th>情节</th><th>景别 / 运镜</th><th>机位</th><th>画面</th></tr></thead>
        <tbody>
          {shots.map((shot) => (
            <tr key={shot.idx}>
              <td>{shot.idx}</td>
              <td>{shot.plotId} · {shot.location}</td>
              <td>{shot.shotSize}<br /><small>{shot.cameraMove}</small></td>
              <td>{shot.cameraPreset}<br /><small>{shot.continuesPrevious ? '延续上一镜' : '新机位'}</small></td>
              <td>
                <p>{shot.ffDesc}</p>
                <p className="muted">{shot.motionDesc}</p>
                {(shot.cast.length > 0 || shot.props.length > 0) && (
                  <small>人物：{shot.cast.join('、') || '无'}{shot.props.length ? ` · 道具：${shot.props.join('、')}` : ''}</small>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function AssetsView({job, onSaved}: {
  job: JobDetail; onSaved: (result: EditResult, message: string) => void;
}) {
  const assets = job.assets;
  const [target, setTarget] = useState<AssetTarget | null>(null);
  if (!assets) return <Empty>资产库还没有建好。</Empty>;
  const editable = !job.running;
  return (
    <div className="artifact-stack">
      <header className="artifact-head">
        <div><h2>资产库</h2><p>场景和道具从世界里拍下来再重绘；角色是全片复用的定妆照。点「编辑」替换、重画或改描述。</p></div>
      </header>
      {assets.characters.length > 0 && (
        <section>
          <h3>角色</h3>
          <div className="asset-row">
            {assets.characters.map((character) => (
              <div className="asset-pair" key={character.name}>
                <figure>
                  <img src={artifactUrl(job.id, character.front)} alt={character.name} loading="lazy" />
                  <figcaption>
                    <strong>{character.name}</strong><span>定妆照</span>
                    <button type="button" className="link-button" disabled={!editable}
                      onClick={() => setTarget({kind: 'character', name: character.name, slot: 'front',
                        label: '定妆照', path: character.front, description: character.description, isBase: true})}>编辑</button>
                  </figcaption>
                </figure>
                <figure>
                  <img src={artifactUrl(job.id, character.closeup)} alt={`${character.name} 特写`} loading="lazy" />
                  <figcaption>
                    <span>特写</span>
                    <button type="button" className="link-button" disabled={!editable}
                      onClick={() => setTarget({kind: 'character', name: character.name, slot: 'closeup',
                        label: '特写', path: character.closeup, description: character.description, isBase: false})}>编辑</button>
                  </figcaption>
                </figure>
              </div>
            ))}
          </div>
        </section>
      )}
      {assets.locations.length > 0 && (
        <section>
          <h3>场景</h3>
          <div className="asset-grid">
            {assets.locations.map((location) => (
              <div className="asset-block" key={location.name}>
                <figure>
                  <img src={artifactUrl(job.id, location.base)} alt={location.name} loading="lazy" />
                  <figcaption>
                    <strong>{location.name}</strong>
                    <span>{location.variants.map((variant) => [variant.timeOfDay, variant.state].filter(Boolean).join('·')).filter(Boolean).join(' / ') || '常态'}</span>
                    <button type="button" className="link-button" disabled={!editable}
                      onClick={() => setTarget({kind: 'location', name: location.name, slot: 'base',
                        label: '场景基础图', path: location.base, description: location.description, isBase: true})}>编辑</button>
                  </figcaption>
                </figure>
                {location.variants.length > 0 && (
                  <details className="asset-variants">
                    <summary>时段/状态变体（{location.variants.length}）</summary>
                    <div className="asset-thumb-row">
                      {location.variants.map((variant) => (
                        <figure key={variant.key}>
                          <img src={artifactUrl(job.id, variant.path)} alt={variant.key} loading="lazy" />
                          <figcaption>
                            <span>{[variant.timeOfDay, variant.state].filter(Boolean).join(' · ') || variant.key}</span>
                            <button type="button" className="link-button" disabled={!editable}
                              onClick={() => setTarget({kind: 'location', name: location.name, slot: variant.key,
                                label: '场景变体', path: variant.path, description: location.description, isBase: false})}>编辑</button>
                          </figcaption>
                        </figure>
                      ))}
                    </div>
                  </details>
                )}
              </div>
            ))}
          </div>
        </section>
      )}
      {assets.props.length > 0 && (
        <section>
          <h3>道具</h3>
          <div className="asset-grid">
            {assets.props.map((prop) => (
              <div className="asset-block is-prop" key={prop.name}>
                <figure>
                  <img src={artifactUrl(job.id, prop.base)} alt={prop.name} loading="lazy" />
                  <figcaption>
                    <strong>{prop.name}</strong>
                    {prop.states.length > 0 && <span>{prop.states.map((state) => state.text).join(' / ')}</span>}
                    <button type="button" className="link-button" disabled={!editable}
                      onClick={() => setTarget({kind: 'prop', name: prop.name, slot: 'base',
                        label: '道具基础图', path: prop.base, description: prop.description, isBase: true})}>编辑</button>
                  </figcaption>
                </figure>
                {prop.states.length > 0 && (
                  <details className="asset-variants">
                    <summary>状态（{prop.states.length}）</summary>
                    <div className="asset-thumb-row">
                      {prop.states.map((state) => (
                        <figure key={state.id}>
                          <img src={artifactUrl(job.id, state.path)} alt={state.id} loading="lazy" />
                          <figcaption>
                            <span>{state.text}</span>
                            <button type="button" className="link-button" disabled={!editable}
                              onClick={() => setTarget({kind: 'prop', name: prop.name, slot: state.id,
                                label: '道具状态', path: state.path, description: prop.description, isBase: false})}>编辑</button>
                          </figcaption>
                        </figure>
                      ))}
                    </div>
                  </details>
                )}
              </div>
            ))}
          </div>
        </section>
      )}
      {target && <AssetDialog job={job} target={target} onSaved={onSaved} onClose={() => setTarget(null)} />}
    </div>
  );
}

function ShotsView({job, onRequestRebuild}: {
  job: JobDetail; onRequestRebuild: (request: Record<string, unknown>) => void;
}) {
  const shots = job.shots || [];
  const [selected, setSelected] = useState<number | null>(shots[0]?.idx ?? null);
  const current = useMemo(() => shots.find((shot) => shot.idx === selected) || shots[0], [selected, shots]);
  const hasStale = Object.keys(job.meta.stale || {}).length > 0;
  if (shots.length === 0) return <Empty>还没有镜头。</Empty>;
  return (
    <div className="shots-view">
      <aside className="shot-picker">
        {shots.map((shot) => (
          <button type="button" key={shot.idx} className={current?.idx === shot.idx ? 'is-selected' : ''} onClick={() => setSelected(shot.idx)}>
            <b>{shot.idx}</b>
            <span>情节 {shot.plotId}</span>
            <small>{shot.location}</small>
          </button>
        ))}
      </aside>
      {current && (
        <div className="shot-detail">
          <header>
            <div>
              <h2>镜头 {current.idx}</h2>
              <p>{current.shotSize} · {current.cameraMove} · {current.location} · 情节 {current.plotId}</p>
            </div>
            <div className="artifact-actions">
              <button type="button" className="ghost-button" disabled={job.running || hasStale}
                title={hasStale ? '先处理顶部的未重建修改' : undefined}
                onClick={() => onRequestRebuild({shots: [current.idx]})}>重做此镜头</button>
              <button type="button" className="ghost-button" disabled={job.running || hasStale}
                title={hasStale ? '先处理顶部的未重建修改' : undefined}
                onClick={() => onRequestRebuild({mediaShots: [current.idx]})}>只重做参考帧/视频</button>
            </div>
          </header>
          {hasStale && <p className="hint">有未重建的修改；先在顶部「查看并重建」，再单独重做某个镜头。</p>}
          <div className="shot-media">
            <figure>
              <video src={artifactUrl(job.id, current.files.video)} controls preload="none" />
              <figcaption><Film size={13} /> 成片片段</figcaption>
            </figure>
            <figure>
              <video src={artifactUrl(job.id, current.files.proxy)} controls preload="none" muted />
              <figcaption><ClapperboardIcon /> 三维 proxy</figcaption>
            </figure>
            <figure>
              <img src={artifactUrl(job.id, current.files.reference)} alt="参考帧" loading="lazy" />
              <figcaption><Play size={13} /> 参考首帧</figcaption>
            </figure>
          </div>
          <dl className="shot-fields">
            <div><dt>首帧</dt><dd>{current.ffDesc}</dd></div>
            <div><dt>运动</dt><dd>{current.motionDesc}</dd></div>
            {current.dialogue.length > 0 && (
              <div><dt>台词</dt><dd>{current.dialogue.map((line) => `${line.character}：${line.line}`).join(' / ')}</dd></div>
            )}
            <div><dt>人物</dt><dd>{current.cast.join('、') || '无'}</dd></div>
            {Object.entries(current.marks || {}).length > 0 && (
              <div><dt>站位</dt><dd>{Object.entries(current.marks).map(([name, mark]) => `${name} → ${mark}`).join('，')}</dd></div>
            )}
          </dl>
        </div>
      )}
    </div>
  );
}

function ClapperboardIcon() {
  return <Film size={13} />;
}

function FinalView({job}: {job: JobDetail}) {
  const done = job.meta.stages.final;
  if (!done) return <Empty>成片还没有拼好。</Empty>;
  return (
    <div className="artifact-stack">
      <header className="artifact-head">
        <div><h2>成片</h2><p>{String(done.clips ?? '?')} 个镜头 · {Math.round(Number(done.seconds ?? 0))} 秒</p></div>
        <a className="primary-button" href={artifactUrl(job.id, 'final/final.mp4')} download>
          <Download size={15} /> 下载 final.mp4
        </a>
      </header>
      <video className="final-player" src={artifactUrl(job.id, 'final/final.mp4')} controls />
      <img className="final-sheet" src={artifactUrl(job.id, 'final/final.png')} alt="成片抽帧" loading="lazy" />
    </div>
  );
}

export function LogView({job, lines}: {job: JobDetail; lines: string[]}) {
  const text = (lines.length ? lines : job.log).join('\n');
  return (
    <div className="artifact-stack">
      <header className="artifact-head">
        <div><h2>运行日志</h2><p>最后 {text.split('\n').length} 行 · 完整的在 {job.id}/outputs 里</p></div>
      </header>
      <pre className="log-view">{text || '还没有日志。'}</pre>
    </div>
  );
}
