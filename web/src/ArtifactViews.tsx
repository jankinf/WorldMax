import {useI18n, type MessageKey} from './i18n';
import {Fragment, useEffect, useMemo, useState} from 'react';
import {Download, ExternalLink, Play, ScrollText, Film, MapPin, Users} from 'lucide-react';
import {artifactUrl, shotUrl} from './api';
import {ScheduleView} from './ScheduleView';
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
  onSaved: (result: EditResult, message: MessageKey) => void;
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
      return <ShotsView key={job.id} job={job} catalog={catalog} onRequestRebuild={onRequestRebuild} />;
    case 'final':
      return <FinalView key={job.id} job={job} />;
    default:
      return null;
  }
}

export const TABS = [
  {key: 'plot', label: 'artifact.plotChain'},
  {key: 'screenplay', label: 'artifact.screenplay'},
  {key: 'storyboard', label: 'artifact.storyboard'},
  {key: 'world', label: 'artifact.world'},
  {key: 'assets', label: 'artifact.assets'},
  {key: 'shots', label: 'app.shots'},
  {key: 'final', label: 'artifact.finalFilm'},
  {key: 'log', label: 'artifact.runLog'},
  {key: 'canvas', label: 'artifact.canvas'},
] as const;

function Empty({children}: {children: string}) {
  return <div className="artifact-empty">{children}</div>;
}

function PlotView({job, catalog, onSaved}: {
  job: JobDetail; catalog: Catalog; onSaved: (result: EditResult, message: MessageKey) => void;
}) {
  const {t} = useI18n();
  const [editing, setEditing] = useState(false);
  const chain = job.chain;
  if (!chain) return <Empty>{t('artifact.noPlotChainYet')}</Empty>;
  if (editing) {
    return <PlotEditor key={job.id} job={job} catalog={catalog}
      onSaved={(result, message) => { setEditing(false); onSaved(result, message); }}
      onCancel={() => setEditing(false)} />;
  }
  return (
    <div className="artifact-stack">
      <header className="artifact-head">
        <div>
          <h2>{chain.script.title || job.meta.title || t('artifact.untitled')}</h2>
          <p>{chain.script.logline}</p>
        </div>
        <div className="artifact-actions">
          <span className="tag">{chain.plots.length} {t('workspace.plotBeats', {count: chain.plots.length})}</span>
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
              <span className="tag">{catalog.plotStages[plot.plotStage] || plot.plotStage}</span>
              <span className="tag is-muted">{plot.location}</span>
              <span className="tag is-muted">{catalog.atmospheres[plot.atmosphere] || plot.atmosphere}</span>
              <span className="intensity" title={t('artifact.emotionalIntensity')}>{'●'.repeat(Math.max(1, Math.round(plot.emotionalIntensity / 2)))}</span>
            </div>
            <p>{plot.actionPrompt}</p>
            <dl>
              <div><dt>{t('artifact.goal')}</dt><dd>{plot.goal}</dd></div>
              <div><dt>{t('artifact.obstacle')}</dt><dd>{plot.obstacle}</dd></div>
              <div><dt>{t('artifact.choice')}</dt><dd>{plot.choice}</dd></div>
              <div><dt>{t('artifact.consequence')}</dt><dd>{plot.consequence}</dd></div>
            </dl>
            {(plot.locationState || Object.keys(plot.propStates || {}).length > 0) && (
              <p className="beat-state">{t('artifact.changes')}{[plot.locationState, ...Object.entries(plot.propStates || {}).map(([n, s]) => `${n} — ${s}`)].filter(Boolean).join(' · ')}</p>
            )}
          </li>
        ))}
      </ol>
    </div>
  );
}

function ScreenplayView({job, onSaved}: {
  job: JobDetail; onSaved: (result: EditResult, message: MessageKey) => void;
}) {
  const {t} = useI18n();
  const [editing, setEditing] = useState(false);
  const screenplay = job.screenplay;
  if (!screenplay) return <Empty>{t('artifact.theScreenplayIsStillInProgress')}</Empty>;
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
            <Download size={14} /> {t('artifact.plainText')}
          </a>
          <EditButton onClick={() => setEditing(true)} disabled={job.running} />
        </div>
      </header>
      <div className="screenplay">
        {screenplay.scenes.map((scene) => (
          <section key={scene.plotId}>
            <h3><span>{t('artifact.plot')} {scene.plotId}</span>{scene.sceneHeading}</h3>
            <p className="synopsis">{scene.synopsis}</p>
            <p className="action">{scene.actionBlock}</p>
            {scene.dialogues.length > 0 ? (
              <ul className="dialogue">
                {scene.dialogues.map((line, index) => (
                  <li key={index}><b>{line.character}</b>{line.parenthetical && <em>（{line.parenthetical}）</em>}：{line.line}</li>
                ))}
              </ul>
            ) : <p className="muted">{t('artifact.noDialogueInThisScene')}</p>}
          </section>
        ))}
      </div>
    </div>
  );
}

function WorldView({job, onSaved}: {
  job: JobDetail; onSaved: (result: EditResult, message: MessageKey) => void;
}) {
  const {t, separator} = useI18n();
  const [revising, setRevising] = useState(false);
  const world = job.world;
  if (!world) return <Empty>{t('artifact.noWorldYet')}</Empty>;
  const blocked = Boolean(job.meta.stale?.world);
  return (
    <div className="artifact-stack">
      <header className="artifact-head">
        <div><h2>{t('artifact.world')}</h2><p>{world.locations.length} {t('workspace.locations', {count: world.locations.length})} · {world.characters.length} {t('workspace.characters', {count: world.characters.length})} · {world.props.length} {t('workspace.props', {count: world.props.length})} · {t('workspace.units')} {world.units}</p></div>
        <div className="artifact-actions">
          <a className="ghost-button" href={artifactUrl(job.id, 'world/preview.png')} target="_blank" rel="noreferrer">
            <ExternalLink size={14} /> {t('artifact.previewWorld')}
          </a>
          <EditButton label={t('artifact.reviseWorld')} disabled={job.running || blocked} onClick={() => setRevising(true)} />
        </div>
      </header>
      {blocked && <p className="hint">{t('artifact.thePlotChainChangedTheWorld')}</p>}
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
              <span>{location.marks.length} {t('workspace.marks', {count: location.marks.length})} · {location.cameras.length} {t('workspace.cameras', {count: location.cameras.length})} · {(location.timesOfDay || []).join(separator) || t('artifact.singleLightingSetup')}</span>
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
          <summary><ScrollText size={14} /> {t('artifact.worldAdditions')} ({world.history.length})</summary>
          <ul>{world.history.map((entry) => (
            <li key={entry.shot}>{t('workspace.shot', {index: entry.shot})}：{entry.added.join(separator)}{entry.reasons?.filter(Boolean).length ? ` — ${entry.reasons.filter(Boolean).join(' · ')}` : ''}</li>
          ))}</ul>
        </details>
      )}
    </div>
  );
}

function StoryboardView({job, catalog, onSaved}: {
  job: JobDetail; catalog: Catalog; onSaved: (result: EditResult, message: MessageKey) => void;
}) {
  const {t, separator} = useI18n();
  const [editing, setEditing] = useState(false);
  const shots = job.shots;
  if (!shots || shots.length === 0) return <Empty>{t('artifact.noStoryboardYet')}</Empty>;
  if (editing) {
    return <StoryboardEditor key={job.id} job={job} catalog={catalog}
      onSaved={(result, message) => { setEditing(false); onSaved(result, message); }}
      onCancel={() => setEditing(false)} />;
  }
  const timing = job.shotTiming;
  const beatSlots = Math.max(timing?.beats || 0, ...shots.map((shot) => (shot.beats || []).length), 1);
  const beatHeaders = Array.from({length: beatSlots}, (_, index) => {
    const first = shots.find((shot) => (shot.beats || [])[index])?.beats?.[index];
    return first ? `${first.t0.toFixed(0)}–${first.t1.toFixed(0)}s` : t('workspace.beat', {index: index + 1});
  });
  const plotRows = shots.reduce<{plotId: number; location: string; start: number; count: number}[]>(
    (rows, shot, index) => {
      const last = rows[rows.length - 1];
      if (last && last.plotId === shot.plotId && last.location === shot.location) last.count += 1;
      else rows.push({plotId: shot.plotId, location: shot.location, start: index, count: 1});
      return rows;
    }, []);
  return (
    <div className="artifact-stack">
      <header className="artifact-head">
        <div>
          <h2>{t('artifact.storyboard')}</h2>
          <p>
            {shots.length} {t('workspace.shots', {count: shots.length})} · {t('workspace.sPerShot', {seconds: timing ? timing.seconds.toFixed(2) : '—'})}
            {timing?.requested ? ' · ' + t('workspace.sPreset', {seconds: timing.requested}) : ''}
            {' · '}{t('workspace.beatsPerShot', {count: timing?.beats || 0})}
            {' · '}{t('workspace.aboutSTotal', {seconds: timing ? Math.round(shots.length * timing.seconds) : '—'})}
          </p>
        </div>
        <div className="artifact-actions">
          <EditButton onClick={() => setEditing(true)} disabled={job.running} />
        </div>
      </header>
      <div className="shot-plan-wrap">
        <table className="shot-plan">
          <thead>
            <tr>
              <th rowSpan={2}>#</th>
              <th rowSpan={2}>{t('artifact.plotLocation')}</th>
              <th rowSpan={2}>{t('artifact.framingMovementLens')}</th>
              <th colSpan={beatSlots}>{t('artifact.actionByBeatAbout2Seconds')}</th>
              <th rowSpan={2}>{t('artifact.castProps')}</th>
            </tr>
            <tr>{beatHeaders.map((label, index) => <th key={index} className="beat-slot">{label}</th>)}</tr>
          </thead>
          <tbody>
            {plotRows.map((row) => (
              <Fragment key={`${row.plotId}-${row.location}-${row.start}`}>
                {shots.slice(row.start, row.start + row.count).map((shot, offset) => {
                  const beatCells = Array.from({length: beatSlots}, (_, index) => (shot.beats || [])[index]);
                  const rowSpan = row.count;
                  return (
                    <tr key={shot.idx} className={offset === 0 ? 'plot-start' : undefined}>
                      <td className="idx-cell">{shot.idx + 1}</td>
                      {offset === 0 && (
                        <td rowSpan={rowSpan} className="plot-cell">
                          <b>{t('artifact.plot')} {row.plotId}</b>
                          <span>{row.location}</span>
                          <small>{row.count} {t('workspace.shots', {count: row.count})}</small>
                        </td>
                      )}
                      <td className="shot-grammar">
                        <b>{catalog.shotSizes[shot.shotSize] || shot.shotSize}</b>
                        <span>{catalog.cameraMoves[shot.cameraMove] || shot.cameraMove}{shot.lens ? ` · ${shot.lens}mm` : ''}</span>
                        {shot.cameraNote && <small>{shot.cameraNote}</small>}
                      </td>
                      {beatCells.map((beat, index) => (
                        <td key={index} className="beat-cell">
                          {beat ? (
                            <>
                              <p>{beat.action}</p>
                              {beat.camera && <small>{t('artifact.camera')}{beat.camera}</small>}
                            </>
                          ) : <span className="muted">—</span>}
                        </td>
                      ))}
                      <td className="cast-cell">
                        <small>{t('artifact.cast')}{shot.cast.join(separator) || t('artifact.none')}</small>
                        {shot.props.length > 0 && <small>{t('artifact.props')}{shot.props.join(separator)}</small>}
                      </td>
                    </tr>
                  );
                })}
              </Fragment>
            ))}
          </tbody>
        </table>
      </div>
      <details className="history">
        <summary>{t('artifact.firstFrames')} ({shots.length})</summary>
        <ul>{shots.map((shot) => <li key={shot.idx}>{t('workspace.shot', {index: shot.idx + 1})}：{shot.ffDesc}</li>)}</ul>
      </details>
    </div>
  );
}

function AssetsView({job, onSaved}: {
  job: JobDetail; onSaved: (result: EditResult, message: MessageKey) => void;
}) {
  const {t} = useI18n();
  const assets = job.assets;
  const [target, setTarget] = useState<AssetTarget | null>(null);
  if (!assets) return <Empty>{t('artifact.noAssetsYet')}</Empty>;
  const editable = !job.running;
  return (
    <div className="artifact-stack">
      <header className="artifact-head">
        <div><h2>{t('artifact.assets')}</h2><p>{t('artifact.locationsAndPropsAreRedrawnFrom')}</p></div>
      </header>
      {assets.characters.length > 0 && (
        <section>
          <h3>{t('artifact.characters')}</h3>
          <div className="asset-row">
            {assets.characters.map((character) => (
              <div className="asset-pair" key={character.name}>
                <figure>
                  <img src={artifactUrl(job.id, character.front)} alt={character.name} loading="lazy" />
                  <figcaption>
                    <strong>{character.name}</strong><span>{t('artifact.portrait')}</span>
                    <button type="button" className="link-button" disabled={!editable}
                      onClick={() => setTarget({kind: 'character', name: character.name, slot: 'front',
                        label: 'artifact.portrait', path: character.front, description: character.description, isBase: true})}>{t('artifact.edit')}</button>
                  </figcaption>
                </figure>
                <figure>
                  <img src={artifactUrl(job.id, character.closeup)} alt={`${character.name} ${t('artifact.closeUp')}`} loading="lazy" />
                  <figcaption>
                    <span>{t('artifact.closeUp')}</span>
                    <button type="button" className="link-button" disabled={!editable}
                      onClick={() => setTarget({kind: 'character', name: character.name, slot: 'closeup',
                        label: 'artifact.closeUp', path: character.closeup, description: character.description, isBase: false})}>{t('artifact.edit')}</button>
                  </figcaption>
                </figure>
              </div>
            ))}
          </div>
        </section>
      )}
      {assets.locations.length > 0 && (
        <section>
          <h3>{t('artifact.locations')}</h3>
          <div className="asset-grid">
            {assets.locations.map((location) => (
              <div className="asset-block" key={location.name}>
                <figure>
                  <img src={artifactUrl(job.id, location.base)} alt={location.name} loading="lazy" />
                  <figcaption>
                    <strong>{location.name}</strong>
                    <span>{location.variants.map((variant) => [variant.timeOfDay, variant.state].filter(Boolean).join('·')).filter(Boolean).join(' / ') || t('artifact.default')}</span>
                    <button type="button" className="link-button" disabled={!editable}
                      onClick={() => setTarget({kind: 'location', name: location.name, slot: 'base',
                        label: 'artifact.baseLocationImage', path: location.base, description: location.description, isBase: true})}>{t('artifact.edit')}</button>
                  </figcaption>
                </figure>
                {location.variants.length > 0 && (
                  <details className="asset-variants">
                    <summary>{t('artifact.timeAndStateVariants')} ({location.variants.length})</summary>
                    <div className="asset-thumb-row">
                      {location.variants.map((variant) => (
                        <figure key={variant.key}>
                          <img src={artifactUrl(job.id, variant.path)} alt={variant.key} loading="lazy" />
                          <figcaption>
                            <span>{[variant.timeOfDay, variant.state].filter(Boolean).join(' · ') || variant.key}</span>
                            <button type="button" className="link-button" disabled={!editable}
                              onClick={() => setTarget({kind: 'location', name: location.name, slot: variant.key,
                                label: 'artifact.locationVariant', path: variant.path, description: location.description, isBase: false})}>{t('artifact.edit')}</button>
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
          <h3>{t('artifact.props2')}</h3>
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
                        label: 'artifact.basePropImage', path: prop.base, description: prop.description, isBase: true})}>{t('artifact.edit')}</button>
                  </figcaption>
                </figure>
                {prop.states.length > 0 && (
                  <details className="asset-variants">
                    <summary>{t('artifact.states')} ({prop.states.length})</summary>
                    <div className="asset-thumb-row">
                      {prop.states.map((state) => (
                        <figure key={state.id}>
                          <img src={artifactUrl(job.id, state.path)} alt={state.id} loading="lazy" />
                          <figcaption>
                            <span>{state.text}</span>
                            <button type="button" className="link-button" disabled={!editable}
                              onClick={() => setTarget({kind: 'prop', name: prop.name, slot: state.id,
                                label: 'artifact.propState', path: state.path, description: prop.description, isBase: false})}>{t('artifact.edit')}</button>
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

function ShotsView({job, catalog, onRequestRebuild}: {
  catalog: Catalog;
  job: JobDetail; onRequestRebuild: (request: Record<string, unknown>) => void;
}) {
  const {t, separator} = useI18n();
  const shots = job.shots || [];
  const [selected, setSelected] = useState<number | null>(shots[0]?.idx ?? null);
  const current = useMemo(() => shots.find((shot) => shot.idx === selected) || shots[0], [selected, shots]);
  const size = catalog.shotSizes[current?.shotSize] || current?.shotSize;
  const movement = catalog.cameraMoves[current?.cameraMove] || current?.cameraMove;
  const hasStale = Object.keys(job.meta.stale || {}).length > 0;
  if (shots.length === 0) return <Empty>{t('artifact.noShotsYet')}</Empty>;
  return (
    <div className="shots-view">
      <aside className="shot-picker">
        {shots.map((shot) => (
          <button type="button" key={shot.idx} className={current?.idx === shot.idx ? 'is-selected' : ''} onClick={() => setSelected(shot.idx)}>
            <b>{shot.idx + 1}</b>
            <span>{t('artifact.plot')} {shot.plotId}</span>
            <small>{shot.location}</small>
          </button>
        ))}
      </aside>
      {current && (
        <div className="shot-detail">
          <header>
            <div>
              <h2>{t('workspace.shot', {index: current.idx + 1})}</h2>
              <p>{size} · {movement} · {current.location} {t('artifact.plot2')} {current.plotId}</p>
            </div>
            <div className="artifact-actions">
              <button type="button" className="ghost-button" disabled={job.running || hasStale}
                title={hasStale ? t('artifact.reviewPendingChangesAtTheTop') : undefined}
                onClick={() => onRequestRebuild({shots: [current.idx]})}>{t('artifact.rebuildShot')}</button>
              <button type="button" className="ghost-button" disabled={job.running || hasStale}
                title={hasStale ? t('artifact.reviewPendingChangesAtTheTop') : undefined}
                onClick={() => onRequestRebuild({mediaShots: [current.idx]})}>{t('artifact.rebuildFrameAndVideoOnly')}</button>
            </div>
          </header>
          {hasStale && <p className="hint">{t('artifact.chooseReviewAndRebuildAboveBefore')}</p>}
          {job.meta.stages.video?.schedule && (
            <ScheduleView schedule={job.meta.stages.video.schedule} current={current.idx} select={setSelected} />
          )}
          <div className="shot-media">
            <figure>
              {current.files.video ? <video src={artifactUrl(job.id, current.files.video)} controls preload="none" />
                : <span className="hint">{t('app.notGeneratedYet')}</span>}
              <figcaption><Film size={13} /> {t('artifact.finalClip')}</figcaption>
            </figure>
            <figure>
              {current.files.proxy ? <video src={artifactUrl(job.id, current.files.proxy)} controls preload="none" muted />
                : <span className="hint">{t('app.notGeneratedYet')}</span>}
              <figcaption><ClapperboardIcon /> {t('artifact.3DProxy')}</figcaption>
            </figure>
            <figure>
              {current.files.reference ? <img src={artifactUrl(job.id, current.files.reference)} alt={t('artifact.referenceFrame')} loading="lazy" />
                : <span className="hint">{t('app.notGeneratedYet')}</span>}
              <figcaption><Play size={13} /> {t('artifact.firstFrameReference')}</figcaption>
            </figure>
          </div>
          <dl className="shot-fields">
            <div><dt>{t('artifact.firstFrame')}</dt><dd>{current.ffDesc}</dd></div>
            <div><dt>{t('artifact.camera2')}</dt><dd>{[size, movement, current.lens ? `${current.lens}mm` : '',
              current.cameraNote].filter(Boolean).join(' · ')}</dd></div>
            {(current.beats || []).length > 0 && (
              <div><dt>{t('artifact.beats')}</dt><dd>{(current.beats || []).map((beat) =>
                `${beat.t0.toFixed(2)}–${beat.t1.toFixed(2)}s ${beat.action}`).join(' · ')}</dd></div>
            )}
            {current.dialogue.length > 0 && (
              <div><dt>{t('artifact.dialogue')}</dt><dd>{current.dialogue.map((line) => `${line.character}：${line.line}`).join(' / ')}</dd></div>
            )}
            <div><dt>{t('artifact.cast2')}</dt><dd>{current.cast.join(separator) || t('artifact.none')}</dd></div>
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
  const {t} = useI18n();
  const done = job.meta.stages.final;
  const version = job.finalVersion?.toString();
  const previous = !done?.finished || Boolean(done.error) || Boolean(job.meta.stale?.final);
  if (!version) return <Empty>{t('artifact.theFinalFilmHasYetTo')}</Empty>;
  return (
    <div className="artifact-stack">
      <header className="artifact-head">
        <div><h2>{t('artifact.finalFilm')}</h2>{previous ? <p>{t('app.previousFilmPendingChangesAreNot')}</p> :
          <p>{String(done.clips ?? '?')} {t('workspace.shots', {count: Number(done.clips)})} · {Math.round(Number(done.seconds ?? 0))} {t('artifact.s')}</p>}</div>
        <div className="artifact-actions">
          {job.hasSubtitles && <>
            <a className="ghost-button" href={artifactUrl(job.id, 'final/final.srt')} download="final.srt">
              <Download size={15} /> SRT
            </a>
            {!job.running && <a className="ghost-button" href={`/api/subtitled?job=${encodeURIComponent(job.id)}`} download="subtitled.mp4">
              <Download size={15} /> {t('artifact.downloadSubtitledMp4')}
            </a>}
          </>}
          <a className="primary-button" href={artifactUrl(job.id, 'final/final.mp4')} download="final.mp4">
            <Download size={15} /> {t('artifact.downloadFinalMp4')}
          </a>
        </div>
      </header>
      <video className="final-player" src={shotUrl(job.id, 'final/final.mp4', version)} controls>
        {job.hasSubtitles && <track key={version} kind="subtitles" srcLang="und" label={t('artifact.subtitles')}
          src={shotUrl(job.id, 'final/final.vtt', version)} default />}
      </video>
      <img className="final-sheet" src={shotUrl(job.id, 'final/final.png', version)} alt={t('artifact.filmContactSheet')} loading="lazy" />
    </div>
  );
}

type RunSummary = {
  run_id: string;
  operation?: string;
  status: 'done' | 'failed' | 'interrupted' | 'unfinished';
  elapsed_ms?: number;
  stage_ms: Record<string, number>;
  counts: Record<string, number>;
  first_error?: {stage?: string; shot?: number; error?: string; event: string};
};

function RunOverview({job, stages}: {job: JobDetail; stages: Catalog['stages']}) {
  const {t} = useI18n();
  const [run, setRun] = useState<RunSummary | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    let timer: number | undefined;
    async function refresh() {
      try {
        const response = await fetch(`/api/diagnostics?job=${encodeURIComponent(job.id)}`, {signal: controller.signal});
        if (response.ok) setRun(await response.json());
      } catch {
        // The plain log stays available even if diagnostics are interrupted.
      } finally {
        if (job.running && !controller.signal.aborted) timer = window.setTimeout(refresh, 4000);
      }
    }
    void refresh();
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [job.id, job.running]);
  if (!run) return null;

  const stage = (key: string) => stages.find(s => s.key === key)?.label ?? key;
  const duration = (ms: number) => t('diagnostics.duration', {seconds: (ms / 1000).toFixed(1)});
  const status = {done: t('diagnostics.done'), failed: t('diagnostics.failed'), interrupted: t('diagnostics.interrupted'),
    unfinished: job.running ? t('diagnostics.running') : t('diagnostics.unfinished')};
  const error = run.first_error;
  const counts = run.counts;
  const retries = Object.entries(counts).reduce((n, [key, value]) => n + (key.endsWith('retry') ? value : 0), 0);

  return (
    <section className="run-summary">
      <div className="run-summary-title"><strong>{t('diagnostics.latest')} · {status[run.status]}</strong>
        <code>{run.operation} · {run.run_id}</code>
      </div>
      <dl>
        {run.elapsed_ms != null && <div><dt>{t('diagnostics.elapsed')}</dt><dd>{duration(run.elapsed_ms)}</dd></div>}
        <div><dt>{t('diagnostics.text')}</dt><dd>{counts['text.request'] ?? 0}</dd></div>
        <div><dt>{t('diagnostics.image')}</dt><dd>{counts['image.request'] ?? 0}</dd></div>
        <div><dt>{t('diagnostics.video')}</dt><dd>{counts['task.created'] ?? 0}</dd></div>
        <div><dt>{t('diagnostics.retry')}</dt><dd>{retries}</dd></div>
      </dl>
      {Object.keys(run.stage_ms).length > 0 && <div className="stage-times">
        {Object.entries(run.stage_ms).map(([name, ms]) => <span key={name}>{stage(name)} · {duration(ms)}</span>)}
      </div>}
      {error && <p role="status">{[t('diagnostics.error'), error.stage && stage(error.stage),
        error.shot != null && t('diagnostics.shot', {index: error.shot + 1}), error.error || error.event].filter(Boolean).join(' · ')}</p>}
    </section>
  );
}

export function LogView({job, lines, stages}: {job: JobDetail; lines: string[]; stages: Catalog['stages']}) {
  const {t} = useI18n();
  const text = (lines.length ? lines : job.log).join('\n');
  return (
    <div className="artifact-stack">
      <header className="artifact-head">
        <div><h2>{t('artifact.runLog')}</h2><p>{t('workspace.lastLinesFullLogInOutputs', {count: text.split('\n').length, job: job.id})}</p></div>
      </header>
      <RunOverview job={job} stages={stages} />
      <pre className="log-view">{text || t('artifact.noLogEntriesYet')}</pre>
    </div>
  );
}
