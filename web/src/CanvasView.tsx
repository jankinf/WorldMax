import {useEffect, useMemo, useRef, useState} from 'react';
import type {MouseEvent as ReactMouseEvent, PointerEvent as ReactPointerEvent} from 'react';
import {Hand, Maximize2, MousePointer2, RotateCcw, ZoomIn, ZoomOut} from 'lucide-react';
import {EventPanel} from './EventPanel';
import {useI18n} from './i18n';
import type {Catalog, JobDetail, JobSummary} from './types';

import {shotUrl} from './api';
import {PanelRight, X, Expand} from 'lucide-react';
import {MediaViewer} from './MediaViewer';

const COL = 268;
const NODE_W = 212;
const NODE_H = 154;
const HEAD_H = 48;
const ROW_H = 184;
const HEAD_Y = 12;
const SCOPES = ['shots', 'references', 'video'] as const;
const MIN_SCALE = 0.2;
const MAX_SCALE = 2.2;

type State = 'done' | 'failed' | 'stale' | 'running' | 'idle';
type Node = {
  id: string; x: number; y: number; w: number; h: number;
  label: string; sub: string; stage: string; shot?: number;
  state: State; scope: boolean; media?: string; subtitles?: string; action?: string;
};
type Edge = {a: string; b: string; kind: 'order' | 'flow' | 'anchor'};
type Pick = {stage: string; shot?: number};
type View = {x: number; y: number; scale: number};

const STATE_LABEL = {
  done: 'artifact.done', failed: 'artifact.failed', stale: 'artifact.stale', running: 'app.generating', idle: 'artifact.notStarted',
} as const;

function clamp(value: number, low: number, high: number): number {
  return Math.min(high, Math.max(low, value));
}

function center(a: Node, b: Node): string {
  const x1 = a.x + a.w, y1 = a.y + a.h / 2;
  const x2 = b.x, y2 = b.y + b.h / 2;
  if (a.x === b.x) {
    const x = a.x + a.w / 2;
    return `M${x},${a.y + a.h} V${b.y}`;
  }
  if (a.y > b.y) return `M${x1},${y1} H${x1 + 16} Q${x1 + 28},${y1} ${x1 + 28},${y1 - 12} V${y2 + 12} Q${x1 + 28},${y2} ${x1 + 40},${y2} H${x2}`;
  const bend = 28;
  return `M${x1},${y1} C${x1 + bend},${y1} ${x2 - bend},${y2} ${x2},${y2}`;
}

export function CanvasView({job, summary, catalog, onRebuild, preview, onPreview, onClosePreview}: {
  preview: string;
  onPreview: (id: string) => void;
  onClosePreview: () => void;
  job: JobDetail;
  summary: JobSummary;
  catalog: Catalog;
  onRebuild: (request: Record<string, unknown>) => void;
}) {
  const {t, label} = useI18n();
  const viewport = useRef<HTMLDivElement>(null);
  const drag = useRef<{x: number; y: number; view: View; box?: {x: number; y: number}} | null>(null);
  const [view, setView] = useState<View>({x: 40, y: 20, scale: 1});
  const [mode, setMode] = useState<'pan' | 'select'>('pan');
  const [marquee, setMarquee] = useState<{x: number; y: number; w: number; h: number} | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [pick, setPick] = useState<Pick | null>(null);
  const [size, setSize] = useState({w: 800, h: 600});

  const stageKeys = catalog.stages.map(step => step.key);
  const shotIdx = (job.shots ?? []).map(shot => shot.idx);
  const [inspecting, inspect] = useState(false);
  const first = stageKeys.indexOf('shots');
  const colOf = (key: string) => Math.max(0, stageKeys.indexOf(key) - first + 1) * COL + 12;
  const worldW = colOf('final') + NODE_W + 12;
  const worldH = Math.max(HEAD_Y + first * 78, 72 + shotIdx.length * ROW_H);
  const minScale = Math.min(MIN_SCALE, Math.max(1, size.h - 96) / worldH, Math.max(1, size.w - 40) / worldW);

  const nodes = useMemo<Node[]>(() => {
    const stages = job.meta.stages || {};
    const stale = job.meta.stale || {};
    const status = summary.status || {};
    const nodeState = (stage: string, shot?: number): State => {
      const entry = stale[stage];
      if (entry && (shot === undefined || entry.shots?.includes(shot))) return 'stale';
      const mark = stages[stage];
      if (mark?.error || (status.state === 'failed' && status.stage === stage)) return 'failed';
      if (summary.running && status.stage === stage) return 'running';
      return mark?.finished ? 'done' : 'idle';
    };
    const rows: Node[] = catalog.stages.map((step, i) => {
      const state = nodeState(step.key);
      const progress = stages[step.key]?.progress;
      return {
        id: `stage:${step.key}`, x: colOf(step.key), y: HEAD_Y + (i < first ? i * 78 : 0),
        w: NODE_W, h: step.key === 'final' && job.finalVersion ? NODE_H : HEAD_H,
        media: step.key === 'final' && job.finalVersion ? shotUrl(job.id, 'final/final.mp4', String(job.finalVersion)) : undefined,
        subtitles: step.key === 'final' && job.hasSubtitles ? shotUrl(job.id, 'final/final.vtt', String(job.finalVersion)) : undefined,
        label: label(step.label), stage: step.key, state, scope: false,
        sub: progress?.total ? `${progress.done}/${progress.total}` : t(STATE_LABEL[state]),
      };
    });
    for (const [row, shot] of (job.shots ?? []).entries()) {
      const idx = shot.idx;
      for (const scope of SCOPES) {
        const state = nodeState(scope, idx);
        const mediaKey = {shots: 'proxy', references: 'reference', video: 'video'} as const;
        const file = shot.files?.[mediaKey[scope]];
        const name = {shots: 'app.3DProxy', references: 'artifact.referenceFrame', video: 'rebuild.video'} as const;
        rows.push({
          id: `shot:${idx}:${scope}`, x: colOf(scope), y: 86 + row * ROW_H,
          media: file ? shotUrl(job.id, file, String(stages[scope]?.finished || '')) : undefined,
          action: shot.beats?.[0]?.action || shot.ffDesc || shot.location,
          w: NODE_W, h: NODE_H, label: `#${idx + 1} · ${t(name[scope])}`, stage: scope, shot: idx,
          state, scope: true, sub: t(STATE_LABEL[state]),
        });
      }
    }
    return rows;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [job, summary, catalog, label, t]);

  const byId = useMemo(() => new Map(nodes.map(node => [node.id, node])), [nodes]);
  const edges = useMemo<Edge[]>(() => {
    const rows: Edge[] = [];
    for (let i = 0; i < stageKeys.length - 1; i++) {
      rows.push({a: `stage:${stageKeys[i]}`, b: `stage:${stageKeys[i + 1]}`, kind: 'order'});
    }
    for (const idx of shotIdx) {
      rows.push({a: `shot:${idx}:shots`, b: `shot:${idx}:references`, kind: 'flow'});
      rows.push({a: `shot:${idx}:references`, b: `shot:${idx}:video`, kind: 'flow'});
    }
    const boundaries = job.meta.stages?.video?.schedule?.boundaries || [];
    for (const row of boundaries) {
      if (row.mode === 'serial' || row.mode === 'anchor') {
        rows.push({a: `shot:${row.before}:video`, b: `shot:${row.after}:video`, kind: 'anchor'});
      }
    }
    return rows;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [nodes, job, catalog]);

  useEffect(() => {
    const element = viewport.current;
    if (!element) return;
    const observer = new ResizeObserver(entries => {
      const rect = entries[0].contentRect;
      setSize({w: rect.width, h: rect.height});
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  const framing = useRef<'initial' | 'fit' | 'manual'>('initial');
  const frame = (kind: 'initial' | 'fit') => {
    framing.current = kind;
    const fit = Math.min((size.w - 40) / worldW, (size.h - 96) / worldH);
    const scale = kind === 'initial' ? 1 : clamp(fit, minScale, 1.35);
    const x = worldW * scale <= size.w || !shotIdx.length ? (size.w - worldW * scale) / 2
      : Math.max(18 - colOf('shots') * scale, (size.w - worldW * scale) / 2);
    setView({scale, x, y: Math.max(14, (size.h - 62 - worldH * scale) / 2)});
  };
  const resetView = () => frame('initial');
  const overview = () => frame('fit');
  useEffect(() => {
    if (framing.current !== 'manual') frame(framing.current);
  }, [worldW, worldH, size.w, size.h]);

  useEffect(() => {
    const escape = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !document.querySelector('[role="dialog"]')) {
        inspect(false); setPick(null); setSelected(new Set()); setMode('pan');
      }
    };
    window.addEventListener('keydown', escape);
    return () => window.removeEventListener('keydown', escape);
  }, []);

  useEffect(() => {
    const element = viewport.current;
    if (!element) return;
    const onWheel = (event: WheelEvent) => {
      event.preventDefault();
      framing.current = 'manual';
      const rect = element.getBoundingClientRect();
      const mx = event.clientX - rect.left, my = event.clientY - rect.top;
      setView(current => {
        const scale = clamp(current.scale * (event.deltaY < 0 ? 1.12 : 1 / 1.12), minScale, MAX_SCALE);
        const k = scale / current.scale;
        return {scale, x: mx - (mx - current.x) * k, y: my - (my - current.y) * k};
      });
    };
    element.addEventListener('wheel', onWheel, {passive: false});
    return () => element.removeEventListener('wheel', onWheel);
  }, [minScale]);

  const zoom = (factor: number) => {
    framing.current = 'manual';
    setView(current => {
    const scale = clamp(current.scale * factor, minScale, MAX_SCALE);
    const k = scale / current.scale;
    return {scale, x: size.w / 2 - (size.w / 2 - current.x) * k,
      y: size.h / 2 - (size.h / 2 - current.y) * k};
    });
  };

  const local = (event: {clientX: number; clientY: number}) => {
    const rect = viewport.current!.getBoundingClientRect();
    return {x: event.clientX - rect.left, y: event.clientY - rect.top};
  };

  const onPointerDown = (event: ReactPointerEvent<HTMLDivElement>) => {
    if ((event.target as Element).closest('.canvas-node, .canvas-minimap')) return;
    if (mode === 'select') {inspect(false); setPick(null);}
    const point = local(event);
    drag.current = {x: event.clientX, y: event.clientY, view, box: mode === 'select' ? point : undefined};
    event.currentTarget.setPointerCapture(event.pointerId);
  };

  const onPointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    const active = drag.current;
    if (!active) return;
    if (active.box) {
      const point = local(event);
      setMarquee({x: Math.min(active.box.x, point.x), y: Math.min(active.box.y, point.y),
        w: Math.abs(point.x - active.box.x), h: Math.abs(point.y - active.box.y)});
    } else {
      framing.current = 'manual';
      setView({...active.view, x: active.view.x + event.clientX - active.x,
        y: active.view.y + event.clientY - active.y});
    }
  };

  const onPointerUp = (event: ReactPointerEvent<HTMLDivElement>) => {
    const active = drag.current;
    drag.current = null;
    if (!active?.box) return;
    const point = local(event);
    const box = {left: Math.min(active.box.x, point.x), right: Math.max(active.box.x, point.x),
      top: Math.min(active.box.y, point.y), bottom: Math.max(active.box.y, point.y)};
    setMarquee(null);
    if (box.right - box.left < 6 && box.bottom - box.top < 6) return;
    const hits = nodes.filter(node => {
      if (!node.scope) return false;
      const left = view.x + node.x * view.scale, top = view.y + node.y * view.scale;
      const right = left + node.w * view.scale, bottom = top + node.h * view.scale;
      return left < box.right && right > box.left && top < box.bottom && bottom > box.top;
    });
    setSelected(new Set(hits.map(node => node.id)));
  };

  const pickNode = (node: Node) => {
    inspect(true);
    setSelected(new Set([node.id]));
    setPick({stage: node.stage, shot: node.shot});
  };

  const submit = () => {
    const shots = new Set<number>(), media = new Set<number>(), video = new Set<number>();
    for (const id of selected) {
      const node = byId.get(id);
      if (!node?.scope || node.shot === undefined) continue;
      if (node.stage === 'shots') shots.add(node.shot);
      else if (node.stage === 'references') media.add(node.shot);
      else if (node.stage === 'video') video.add(node.shot);
    }
    const request: Record<string, unknown> = {};
    if (shots.size) request.shots = [...shots].sort((a, b) => a - b);
    if (media.size) request.mediaShots = [...media].sort((a, b) => a - b);
    if (video.size) request.videoShots = [...video].sort((a, b) => a - b);
    onRebuild(request);
  };

  const jump = (event: ReactMouseEvent<SVGSVGElement>) => {
    const rect = event.currentTarget.getBoundingClientRect();
    framing.current = 'manual';
    const wx = (event.clientX - rect.left) / rect.width * worldW;
    const wy = (event.clientY - rect.top) / rect.height * worldH;
    setView(current => ({...current, x: size.w / 2 - wx * current.scale,
      y: size.h / 2 - wy * current.scale}));
  };

  return (
    <section className="canvas-layout">
      <div className="canvas-main">
        <div className="canvas-tools">
          <button type="button" aria-label={t('artifact.pan')} title={t('artifact.pan')}
            className={mode === 'pan' ? 'is-active' : ''} onClick={() => setMode('pan')}><Hand size={15} /></button>
          <button type="button" aria-label={t('artifact.select')} title={t('artifact.select')}
            className={mode === 'select' ? 'is-active' : ''} onClick={() => setMode('select')}><MousePointer2 size={15} /></button>
          <button type="button" aria-label={t('artifact.fitView')} title={t('artifact.fitView')} onClick={overview}><Maximize2 size={15} /></button>
          <button type="button" aria-label={t('artifact.resetView')} title={t('artifact.resetView')}
            onClick={resetView}><RotateCcw size={15} /></button>
          <button type="button" aria-label="+" onClick={() => zoom(1.2)}><ZoomIn size={15} /></button>
          <button type="button" aria-label="-" onClick={() => zoom(1 / 1.2)}><ZoomOut size={15} /></button>
          <output>{Math.round(view.scale * 100)}%</output>
          <button type="button" aria-label={t('artifact.structuredEvents')} title={t('artifact.structuredEvents')} aria-pressed={inspecting}
            onClick={() => inspect(open => !open)}><PanelRight size={16} /></button>
        </div>
        <div className="canvas-actions">
          {[...selected].some(id => byId.get(id)?.scope) && (
            <>
              <span className="canvas-count">{t('artifact.nodesSelected', {count: selected.size})}</span>
              <button type="button" className="canvas-rebuild" onClick={submit}>{t('artifact.reviewRebuildForSelectedNodes')}</button>
            </>
          )}
        </div>
        <div className={`canvas-viewport ${mode}`} ref={viewport}
          style={{backgroundPosition: `${view.x}px ${view.y}px`, backgroundSize: `${22 * Math.max(0.5, view.scale)}px ${22 * Math.max(0.5, view.scale)}px`}}
          onPointerCancel={() => {drag.current = null; setMarquee(null);}}
          onPointerDown={onPointerDown} onPointerMove={onPointerMove} onPointerUp={onPointerUp}>
          <div className="canvas-world" style={{width: worldW, height: worldH,
            transform: `translate(${view.x}px, ${view.y}px) scale(${view.scale})`}}>
            <svg className="canvas-edges" width={worldW} height={worldH}>
              <defs>
                <marker id="canvas-arrow" viewBox="0 0 10 10" refX="8" refY="5"
                  markerWidth="5" markerHeight="5" orient="auto-start-reverse">
                  <path d="M2 1L8 5L2 9" fill="none" stroke="var(--faint)" strokeWidth="1.5" />
                </marker>
              </defs>
              {edges.map((edge, i) => {
                const a = byId.get(edge.a), b = byId.get(edge.b);
                if (!a || !b) return null;
                return <path key={i} d={center(a, b)} className={`canvas-edge is-${edge.kind}`}
                  fill="none" markerEnd="url(#canvas-arrow)" />;
              })}
            </svg>
            {nodes.map(node => (
              <div key={node.id} data-stage={node.stage} data-shot={node.shot}
                title={node.action || node.label} className={`canvas-node is-${node.state} is-${node.scope ? 'scope' : 'header'}`
                + (selected.has(node.id) ? ' is-selected' : '') + (pick && pick.stage === node.stage &&
                  pick.shot === node.shot ? ' is-picked' : '')}
                style={{left: node.x, top: node.y, width: node.w, height: node.h}}
                onPointerDown={event => event.stopPropagation()}
                onClick={() => pickNode(node)}>
                <button type="button" className="node-bar" title={t('artifact.structuredEvents')}>
                  <strong>{node.label}</strong><small>{node.sub}</small>
                </button>
                {node.media ? <button type="button" className="node-media" title={t('viewer.open')}
                  aria-label={`${t('viewer.open')} · ${node.label}`} aria-haspopup="dialog"
                  onClick={e => {
                    e.stopPropagation();
                    e.currentTarget.querySelector('video')?.pause();
                    onPreview(node.id);
                  }}>
                  {view.scale >= 0.4 && node.x * view.scale + view.x < size.w && (node.x + node.w) * view.scale + view.x > 0 &&
                    node.y * view.scale + view.y < size.h && (node.y + node.h) * view.scale + view.y > 0 ? (
                      node.stage === 'references' ? <img src={node.media} alt="" draggable={false} /> :
                        <video src={node.media + '#t=0.1'} muted playsInline preload="metadata" loop
                          onPointerEnter={e => {if (!preview && e.pointerType === 'mouse') void e.currentTarget.play().catch(() => {});}}
                          onPointerLeave={e => e.currentTarget.pause()} />
                    ) : <span className="node-action">{node.action || node.label}</span>}
                  <Expand size={14}/>
                </button> : node.scope && <span className="node-action">{node.action || '—'}</span>}
              </div>
            ))}
          </div>
          {marquee && <div className="canvas-marquee" style={{left: marquee.x, top: marquee.y,
            width: marquee.w, height: marquee.h}} />}
          {nodes.length > 0 && (
            <svg className="canvas-minimap" viewBox={`0 0 ${worldW} ${worldH}`}
              preserveAspectRatio="none" onClick={jump}>
              {nodes.map(node => <rect key={node.id} x={node.x} y={node.y} width={node.w} height={node.h}
                className={`minimap-node is-${node.state}`} />)}
              <rect className="minimap-view" x={-view.x / view.scale} y={-view.y / view.scale}
                width={size.w / view.scale} height={size.h / view.scale} />
            </svg>
          )}
          {nodes.length <= stageKeys.length && <p className="canvas-empty">{t('artifact.noNodesToShow')}</p>}
        </div>
        <div className="canvas-legend">
          <span><i className="dot is-done" />{t('artifact.done')}</span>
          <span><i className="dot is-running" />{t('app.generating')}</span>
          <span><i className="dot is-stale" />{t('artifact.stale')}</span>
          <span><i className="dot is-failed" />{t('artifact.failed')}</span>
          <span><i className="line is-flow" />{t('artifact.dependency')}</span>
          <span><i className="line is-anchor" />{t('artifact.anchorChain')}</span>
        </div>
      </div>
      {preview && <MediaViewer id={preview} items={nodes.filter(n => n.media && n.stage === byId.get(preview)?.stage)}
        onChange={onPreview} onClose={onClosePreview}/>}
      {inspecting && <aside className="graph-inspector">
        <button type="button" aria-label={t('app.hidePanel')} onClick={() => inspect(false)}><X size={16} /></button>
        <EventPanel job={job.id} stages={stageKeys} shots={shotIdx} running={summary.running}
          filter={pick ? {stage: pick.stage, shot: pick.shot === undefined ? '' : String(pick.shot)} : undefined} />
      </aside>}
    </section>
  );
}
