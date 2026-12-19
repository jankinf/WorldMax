import {open, readFile, readdir, stat} from 'node:fs/promises';
import path from 'node:path';

export async function listJobs(outputsRoot, runs) {
  let entries = [];
  try {
    entries = await readdir(outputsRoot, {withFileTypes: true});
  } catch {
    return [];
  }
  const jobs = [];
  for (const entry of entries) {
    if (!entry.isDirectory()) continue;
    if (entry.name === 'gui' || entry.name === 'archive') continue;
    const dir = path.join(outputsRoot, entry.name);
    let meta;
    try {
      meta = JSON.parse(await readFile(path.join(dir, 'job.json'), 'utf8'));
    } catch {
      continue;
    }
    const run = runs.get(entry.name);
    // A pipeline started outside the web (CLI, notebook) leaves run.lock behind while it runs.
    const liveElsewhere = !run?.child && Boolean(await lockPid(dir));
    const version = async file => (await stat(path.join(dir, file)).catch(() => null))?.mtimeMs;
    const [updated, final, first, reference] = await Promise.all([
      'job.json', 'final/final.mp4', 'shots/shot_000/video.mp4', 'shots/shot_000/reference.png',
    ].map(version));
    jobs.push({
      id: entry.name, updated, final, first, reference,
      title: meta.displayTitle || meta.title || '',
      idea: meta.idea || '',
      created: meta.created || '',
      params: meta.params || {},
      stages: meta.stages || {},
      status: meta.status || {},
      stale: meta.stale || {},
      intake: meta.intake || null,
      running: Boolean(run && run.child) || liveElsewhere,
      external: liveElsewhere,

      error: liveElsewhere ? '' : run?.error || '',
    });
  }
  jobs.sort((a, b) => (a.id < b.id ? 1 : -1));
  return jobs;
}

export async function readJsonOr(file, fallback) {
  try {
    return JSON.parse(await readFile(file, 'utf8'));
  } catch {
    return fallback;
  }
}

export async function jobDetail(id, dir, run) {
  const meta = await readJsonOr(path.join(dir, 'job.json'), null);
  if (!meta) return null;
  const [chain, screenplay, world, storyboard, library, overrides] = await Promise.all([
    readJsonOr(path.join(dir, 'script', 'plot_chain.json'), null),
    readJsonOr(path.join(dir, 'script', 'screenplay.json'), null),
    readJsonOr(path.join(dir, 'world', 'world.json'), null),
    readJsonOr(path.join(dir, 'storyboard', 'shots.json'), null),
    readJsonOr(path.join(dir, 'assets', 'library.json'), null),
    readJsonOr(path.join(dir, 'assets', 'overrides.json'), null),
  ]);
  const shots = await Promise.all((storyboard?.shots || []).map(async shot => ({
    ...shot, files: await shotFiles(dir, shot.idx),
  })));
  const external = !run?.child && Boolean(await lockPid(dir));
  return {
    id,
    meta,
    running: Boolean(run?.child) || external,
    error: run ? run.error || '' : '',
    chain,
    screenplay,
    world,
    shots,
    finalVersion: (await stat(path.join(dir, 'final', 'final.mp4')).catch(() => null))?.mtimeMs,
    shotTiming: storyboard
      ? {frames: storyboard.shotFrames, seconds: storyboard.shotSeconds,
         requested: storyboard.requestedSeconds, count: storyboard.count,
         beats: (storyboard.shots?.[0]?.beats || []).length}
      : null,
    assets: library ? summarizeLibrary(library) : null,
    assetOverrides: overrides || {},
    log: run?.child && run.lines.length ? run.lines.slice(-600) : await tailRunLog(dir),
  };
}

export async function lockPid(dir) {
  try {
    const {pid} = JSON.parse(await readFile(path.join(dir, 'run.lock'), 'utf8'));
    if (!pid) return null;
    process.kill(pid, 0);  // throws if the process is gone
    return pid;
  } catch {
    return null;
  }
}

async function tailRunLog(dir) {
  // A job started from the CLI still has its progress in run.log.
  try {
    const file = await open(path.join(dir, 'run.log'), 'r');
    try {
      const {size} = await file.stat();
      const buffer = Buffer.alloc(Math.min(size, 256 * 1024));
      const offset = size - buffer.length;
      const {bytesRead} = await file.read(buffer, 0, buffer.length, offset);
      const lines = buffer.toString('utf8', 0, bytesRead).split(/\r?\n/);
      if (offset) lines.shift(); // First line may start halfway through a UTF-8 character.
      return lines.filter(Boolean).slice(-600);
    } finally {
      await file.close();
    }
  } catch {
    return [];
  }
}

function summarizeLibrary(library) {
  const relative = (value) => {
    const text = String(value || '');
    const marker = `${path.sep}assets${path.sep}`;
    const index = text.lastIndexOf(marker);
    return index >= 0 ? `assets/${text.slice(index + marker.length).split(path.sep).join('/')}` : text;
  };
  return {
    characters: Object.entries(library.characters || {}).map(([name, entry]) => ({
      name, front: relative(entry.front), closeup: relative(entry.closeup), description: entry.description || '',
    })),
    locations: Object.entries(library.locations || {}).map(([name, entry]) => ({
      name, base: relative(entry.base), description: entry.description,
      variants: Object.entries(entry.variants || {}).map(([key, variant]) => ({
        key, path: relative(variant.path), timeOfDay: variant.timeOfDay, state: variant.state })),
    })),
    props: Object.entries(library.props || {}).map(([name, entry]) => ({
      name, base: relative(entry.base), description: entry.description,
      states: Object.entries(entry.states || {}).map(([id, state]) => ({
        id, path: relative(state.path), text: state.state })),
    })),
  };
}

async function shotFiles(dir, idx) {
  const base = path.join('shots', `shot_${String(idx).padStart(3, '0')}`);
  const names = await readdir(path.join(dir, base)).catch(() => []);
  const file = name => names.includes(name) ? `${base}/${name}` : undefined;
  return {proxy: file('proxy.mp4'), reference: file('reference.png'), video: file('video.mp4')};
}
