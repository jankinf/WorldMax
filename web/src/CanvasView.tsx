import {useEffect, useMemo, useRef, useState} from 'react';
import type {MouseEvent as ReactMouseEvent, PointerEvent as ReactPointerEvent} from 'react';
import {Hand, Maximize2, MousePointer2, RotateCcw, ZoomIn, ZoomOut} from 'lucide-react';
import {EventPanel} from './EventPanel';
import {useI18n} from './i18n';
import type {Catalog, JobDetail, JobSummary} from './types';

const COL = 200;
const NODE_W = 164;
const NODE_H = 56;
const HEAD_H = 44;
const ROW_H = 92;
const HEAD_Y = 24;
const SCOPES = ['shots', 'references', 'video'] as const;
const MIN_SCALE = 0.2;
const MAX_SCALE = 2.2;

type State = 'done' | 'failed' | 'stale' | 'running' | 'idle';
type Node = {
  id: string; x: number; y: number; w: number; h: number;
  label: string; sub: string; stage: string; shot?: number;
  state: State; scope: boolean;
};
type Edge = {a: string; b: string; kind: 'order' | 'flow' | 'anchor'};
type Pick = {stage: string; shot?: number};
type View = {x: number; y: number; scale: number};

const STATE_LABEL = {
  done: '已完成', failed: '失败', stale: '待重建', running: '生成中', idle: '未开始',
} as const;

function clamp(value: number, low: number, high: number): number {
  return Math.min(high, Math.max(low, value));
}

function center(a: Node, b: Node): string {
  const x1 = a.x + a.w, y1 = a.y + a.h / 2;
  const x2 = b.x, y2 = b.y + b.h / 2;
  const bend = a.id.startsWith('stage:') ? 40 : 60;
  return `M${x1},${y1} C${x1 + bend},${y1} ${x2 - bend},${y2} ${x2},${y2}`;
}

export function CanvasView({job, summary, catalog, onRebuild}: {
  job: JobDetail;
  summary: JobSummary;
  catalog: Catalog;
  onRebuild: (request: Record<string, unknown>) => void;
}) {
  const {t, label} = useI18n();
  const viewport = useRef<HTMLDivElement>(null);
  const drag = useRef<{x: number; y: number; view: View; box?: {x: number; y: number}} | null>(null);
  const [view, setView] = useState<View>({x: 40, y: 20, scale: 0.7});
  const [mode, setMode] = useState<'pan' | 'select'>('pan');
  const [marquee, setMarquee] = useState<{x: number; y: number; w: number; h: number} | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [pick, setPick] = useState<Pick | null>(null);
  const [size, setSize] = useState({w: 800, h: 600});

  const stageKeys = catalog.stages.map(step => step.key);
  const shotIdx = (job.shots ?? []).map(shot => shot.idx);
  const colOf = (key: string) => stageKeys.indexOf(key) * COL + 18;
  const worldW = stageKeys.length * COL;
  const worldH = 96 + Math.max(1, shotIdx.length) * ROW_H;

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
        id: `stage:${step.key}`, x: i * COL + 18, y: HEAD_Y, w: NODE_W, h: HEAD_H,
        label: label(step.label), stage: step.key, state, scope: false,
        sub: progress?.total ? `${progress.done}/${progress.total}` : t(STATE_LABEL[state]),
      };
    });
    for (const idx of shotIdx) {
      for (const scope of SCOPES) {
        const state = nodeState(scope, idx);
        rows.push({
          id: `shot:${idx}:${scope}`, x: colOf(scope), y: 96 + idx * ROW_H,
          w: NODE_W, h: NODE_H, label: `#${idx} · ${scope}`, stage: scope, shot: idx,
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

  // Opening view: readable scale, centred on the columns that actually carry
  // shot nodes. An eight-column graph cannot fit a narrow workspace at that
  // scale, so panning and the minimap reach the rest.
  const resetView = () => {
    const scale = 0.8;
    setView({scale, x: 24 - (colOf('shots') - 120) * scale, y: 20});
  };

  // Fit view: the whole graph at whatever scale it takes. Manual zoom can also
  // reach MIN_SCALE; this just does it in one click and centres the result.
  const overview = () => {
    const scale = clamp(Math.min(size.w / (worldW + 80), size.h / (worldH + 80)), MIN_SCALE, 1.1);
    setView({scale, x: (size.w - worldW * scale) / 2, y: 16});
  };

  useEffect(() => {
    resetView();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [nodes.length, size.w, size.h]);

  useEffect(() => {
    const element = viewport.current;
    if (!element) return;
    const onWheel = (event: WheelEvent) => {
      event.preventDefault();
      const rect = element.getBoundingClientRect();
      const mx = event.clientX - rect.left, my = event.clientY - rect.top;
      setView(current => {
        const scale = clamp(current.scale * (event.deltaY < 0 ? 1.12 : 1 / 1.12), MIN_SCALE, MAX_SCALE);
        const k = scale / current.scale;
        return {scale, x: mx - (mx - current.x) * k, y: my - (my - current.y) * k};
      });
    };
    element.addEventListener('wheel', onWheel, {passive: false});
    return () => element.removeEventListener('wheel', onWheel);
  }, []);

  const zoom = (factor: number) => setView(current => {
    const scale = clamp(current.scale * factor, MIN_SCALE, MAX_SCALE);
    const k = scale / current.scale;
    return {scale, x: size.w / 2 - (size.w / 2 - current.x) * k,
      y: size.h / 2 - (size.h / 2 - current.y) * k};
  });

  const local = (event: {clientX: number; clientY: number}) => {
    const rect = viewport.current!.getBoundingClientRect();
    return {x: event.clientX - rect.left, y: event.clientY - rect.top};
  };

  const onPointerDown = (event: ReactPointerEvent<HTMLDivElement>) => {
    if ((event.target as Element).closest('.canvas-node')) return;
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
    const wx = (event.clientX - rect.left) / rect.width * worldW;
    const wy = (event.clientY - rect.top) / rect.height * worldH;
    setView(current => ({...current, x: size.w / 2 - wx * current.scale,
      y: size.h / 2 - wy * current.scale}));
  };

  return (
    <section className="canvas-layout">
      <div className="canvas-main">
        <div className="canvas-tools">
          <button type="button" aria-label={t('平移')} title={t('平移')}
            className={mode === 'pan' ? 'is-active' : ''} onClick={() => setMode('pan')}><Hand size={15} /></button>
          <button type="button" aria-label={t('框选')} title={t('框选')}
            className={mode === 'select' ? 'is-active' : ''} onClick={() => setMode('select')}><MousePointer2 size={15} /></button>
          <button type="button" aria-label={t('适应视图')} title={t('适应视图')} onClick={overview}><Maximize2 size={15} /></button>
          <button type="button" aria-label={t('重置视图')} title={t('重置视图')}
            onClick={resetView}><RotateCcw size={15} /></button>
          <button type="button" aria-label="+" onClick={() => zoom(1.2)}><ZoomIn size={15} /></button>
          <button type="button" aria-label="-" onClick={() => zoom(1 / 1.2)}><ZoomOut size={15} /></button>
          <span className="canvas-hint">{t('点击节点查看事件，拖动框选节点发起局部重建')}</span>
          {selected.size > 0 && (
            <>
              <span className="canvas-count">{t('选中 {count} 个节点', {count: selected.size})}</span>
              <button type="button" className="canvas-rebuild" onClick={submit}>{t('查看并重建选中的节点')}</button>
            </>
          )}
        </div>
        <div className="canvas-viewport" ref={viewport}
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
              <div key={node.id} className={`canvas-node is-${node.state} is-${node.scope ? 'scope' : 'header'}`
                + (selected.has(node.id) ? ' is-selected' : '') + (pick && pick.stage === node.stage &&
                  pick.shot === node.shot ? ' is-picked' : '')}
                style={{left: node.x, top: node.y, width: node.w, height: node.h}}
                onPointerDown={event => event.stopPropagation()}
                onClick={() => pickNode(node)}>
                <strong>{node.label}</strong><small>{node.sub}</small>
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
          {nodes.length <= stageKeys.length && <p className="canvas-empty">{t('没有可显示的节点')}</p>}
        </div>
        <div className="canvas-legend">
          <span><i className="dot is-done" />{t('已完成')}</span>
          <span><i className="dot is-running" />{t('生成中')}</span>
          <span><i className="dot is-stale" />{t('待重建')}</span>
          <span><i className="dot is-failed" />{t('失败')}</span>
          <span><i className="line is-flow" />{t('依赖边')}</span>
          <span><i className="line is-anchor" />{t('锚点链')}</span>
        </div>
      </div>
      <EventPanel job={job.id} stages={stageKeys} shots={shotIdx} running={summary.running}
        filter={pick ? {stage: pick.stage, shot: pick.shot === undefined ? '' : String(pick.shot)} : undefined} />
    </section>
  );
}
