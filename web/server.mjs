// WorldMax web backend: jobs, the pipeline process, ndjson progress, artifacts.
//
// The pipeline is launched as a child process against the project's Python; its
// stdout is parsed for `[stage]` progress lines and streamed to the browser as
// newline-delimited JSON. Nothing about a run is decided here — the web layer
// only creates a job with parameters, starts it, and reads what the run wrote.
import {spawn} from 'node:child_process';
import {createReadStream} from 'node:fs';
import {readFile, readdir, rm, stat, writeFile} from 'node:fs/promises';
import {existsSync} from 'node:fs';
import {createServer} from 'node:http';
import {randomUUID} from 'node:crypto';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {parse as parseYaml} from 'yaml';

const webRoot = path.dirname(fileURLToPath(import.meta.url));
export const repoRoot = path.resolve(webRoot, '..');
const catalog = JSON.parse(await readFile(path.join(webRoot, 'src', 'catalog.json'), 'utf8'));
const isDev = process.argv.includes('--dev');
const host = process.env.WORLDMAX_WEB_HOST || '127.0.0.1';
const port = Number(process.env.WORLDMAX_WEB_PORT || 4174);
const python = process.env.WORLDMAX_PYTHON || process.env.PYTHON || 'python3';
const outputsRoot = process.env.WORLDMAX_OUTPUTS
  ? path.resolve(process.env.WORLDMAX_OUTPUTS)
  : path.join(repoRoot, 'outputs');
const editing = new Set();

// ----------------------------------------------------------------------------- run registry

/** job slug -> {child, lines, subscribers, queue} */
const runs = new Map();
const subscribers = new Set();

function broadcast(event) {
  for (const send of subscribers) {
    try {
      send(event);
    } catch {
      subscribers.delete(send);
    }
  }
}

function log(job) {
  const run = runs.get(job);
  return run ? run.lines : [];
}

function push(job, line) {
  const run = runs.get(job);
  if (!run) return;
  run.lines.push(line);
  if (run.lines.length > 4000) run.lines.splice(0, 1000);
  broadcast({type: 'log', job, line});
}

function parseProgress(line) {
  // "[script] ...", "[world] ...", "[shot 003] ...", "[assets] ...", "[final] ..."
  const match = /^\[([a-z_]+)(?: (shot|world|place|portrait|prop|close-up)[^\]]*)?\]\s*(.*)$/.exec(line);
  if (!match) return null;
  return {stage: match[1], detail: match[3] || ''};
}

// ----------------------------------------------------------------------------- edit bridge

function jobDir(id) {
  const name = String(id || '');
  if (!name || name !== path.basename(name) || name === '.' || name === '..') {
    throw httpError(400, 'invalid job id');
  }
  const dir = path.resolve(outputsRoot, name);
  if (!dir.startsWith(outputsRoot + path.sep)) throw httpError(403, 'path escapes outputs');
  if (!existsSync(path.join(dir, 'job.json'))) throw httpError(404, 'job not found');
  return dir;
}

async function assertIdle(id) {
  if (runs.get(id)?.child || await lockPid(jobDir(id))) {
    throw httpError(409, 'the job is running; stop it before editing');
  }
}

async function withEdit(id, work) {
  if (editing.has(id)) throw httpError(409, 'another edit on this job is still in progress');
  editing.add(id);
  try {
    return await work();
  } finally {
    editing.delete(id);
  }
}

function execJson(args, payload) {
  return new Promise((resolve, reject) => {
    const child = spawn(python, args, {cwd: repoRoot, env: {...process.env, PYTHONIOENCODING: 'utf-8'}});
    let out = '';
    let err = '';
    child.stdout.on('data', (chunk) => (out += chunk));
    child.stderr.on('data', (chunk) => (err += chunk));
    child.on('error', (error) => reject(httpError(500, error.message)));
    child.on('exit', (code) => {
      const line = out.trim().split(/\r?\n/).filter(Boolean).pop() || '';
      let parsed = null;
      try {
        parsed = JSON.parse(line);
      } catch {
        parsed = null;
      }
      if (code === 0 && parsed?.ok !== false) return resolve(parsed || {ok: true});
      const status = parsed?.kind === 'conflict' ? 409 : parsed?.kind === 'io' ? 500 : 422;
      reject(httpError(status, parsed?.error || err.trim().slice(-800) || `editor exited with code ${code}`));
    });
    child.stdin.end(JSON.stringify(payload || {}));
  });
}

async function editorAction(id, action, payload) {
  const dir = jobDir(id);
  return execJson(['-m', 'agents.editor', '--job', dir, '--action', action], payload);
}

function editorGlobal(action, payload) {
  return execJson(['-m', 'agents.editor', '--action', action], payload);
}

// ----------------------------------------------------------------------------- jobs on disk

async function listJobs() {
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
    const liveElsewhere = !run && Boolean(await lockPid(dir));
    jobs.push({
      id: entry.name,
      title: meta.title || '',
      idea: meta.idea || '',
      created: meta.created || '',
      params: meta.params || {},
      stages: meta.stages || {},
      status: meta.status || {},
      stale: meta.stale || {},
      intake: meta.intake || null,
      running: Boolean(run && run.child) || liveElsewhere,
      external: liveElsewhere,
      queued: run ? run.queue.length : 0,
      error: run ? run.error || '' : '',
    });
  }
  jobs.sort((a, b) => (a.id < b.id ? 1 : -1));
  return jobs;
}

async function readJsonOr(file, fallback) {
  try {
    return JSON.parse(await readFile(file, 'utf8'));
  } catch {
    return fallback;
  }
}

async function jobDetail(id) {
  const dir = jobDir(id);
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
  const shots = (storyboard?.shots || []).map((shot) => ({...shot, files: shotFiles(id, shot.idx)}));
  const run = runs.get(id);
  return {
    id,
    meta,
    running: Boolean(run && run.child) || Boolean(await lockPid(dir)),
    error: run ? run.error || '' : '',
    chain,
    screenplay,
    world,
    shots,
    shotTiming: storyboard
      ? {frames: storyboard.shotFrames, seconds: storyboard.shotSeconds,
         requested: storyboard.requestedSeconds, count: storyboard.count,
         beats: (storyboard.shots?.[0]?.beats || []).length}
      : null,
    assets: library ? summarizeLibrary(library) : null,
    assetOverrides: overrides || {},
    log: log(id).length ? log(id).slice(-600) : await tailRunLog(dir),
  };
}

async function lockPid(dir) {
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
    const text = await readFile(path.join(dir, 'run.log'), 'utf8');
    return text.split(/\r?\n/).filter(Boolean).slice(-600);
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

function shotFiles(id, idx) {
  const base = path.join('shots', `shot_${String(idx).padStart(3, '0')}`);
  return {proxy: `${base}/proxy.mp4`, reference: `${base}/reference.png`, video: `${base}/video.mp4`, preview: `${base}/proxy_preview.png`};
}

function artifactPath(job, relative) {
  const dir = jobDir(job);
  const target = path.resolve(dir, relative);
  if (!target.startsWith(dir + path.sep) && target !== dir) throw httpError(403, 'path escapes the job');
  return target;
}

// ----------------------------------------------------------------------------- running

function startPipeline(job, flags) {
  const run = runs.get(job) || {lines: [], queue: []};
  runs.set(job, run);
  if (run.child) {
    run.queue.push(flags);
    push(job, `[web] queued: ${flags.join(' ')}`);
    return {queued: true};
  }
  const args = ['-m', 'agents.pipeline', '--job', path.join(outputsRoot, job), ...flags];
  push(job, `[web] $ ${python} ${args.join(' ')}`);
  const child = spawn(python, args, {
    cwd: repoRoot,
    env: {...process.env, PYTHONUNBUFFERED: '1', PYTHONIOENCODING: 'utf-8'},
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  run.child = child;
  run.error = '';
  broadcast({type: 'jobs_changed'});
  const onData = (chunk) => {
    for (const raw of chunk.toString('utf8').split(/\r?\n/)) {
      if (!raw.trim()) continue;
      push(job, raw);
      const progress = parseProgress(raw);
      if (progress) broadcast({type: 'progress', job, ...progress});
    }
  };
  child.stdout.on('data', onData);
  child.stderr.on('data', onData);
  child.on('exit', (code) => {
    run.child = null;
    push(job, `[web] pipeline exited with code ${code}`);
    if (code !== 0) run.error = `pipeline exited with code ${code}`;
    broadcast({type: 'jobs_changed'});
    const next = run.queue.shift();
    if (next) startPipeline(job, next);
  });
  return {started: true};
}

async function createJob(body, ideaOverride = null) {
  const idea = String(ideaOverride ?? body.idea ?? '').trim();
  if (!idea) throw httpError(400, 'idea is required');
  if (idea.length > 2000) throw httpError(400, 'idea must be 2000 characters or fewer');
  const flags = ['--create-only', idea, '--outputs', outputsRoot];
  if (body.title) flags.push('--title', String(body.title).slice(0, 80));
  const params = normalizeParams(body.params || {});
  for (const [key, value] of Object.entries(params)) {
    if (value === null || value === undefined || value === '') continue;
    if (key === 'keywords') {
      if (Array.isArray(value) && value.length) flags.push('--keywords', value.join(','));
    } else {
      flags.push(`--${key.replace(/_/g, '-')}`, String(value));
    }
  }
  const output = await execCapture(flags);
  const line = output.trim().split('\n').filter(Boolean).pop() || '';
  let parsed;
  try {
    parsed = JSON.parse(line);
  } catch {
    throw httpError(500, `could not create the job: ${output.slice(-500)}`);
  }
  const id = path.basename(parsed.job);
  return {id, job: parsed.job};
}

async function createFromBody(body) {
  const mode = ['idea', 'script', 'json'].includes(body.mode) ? body.mode : 'idea';
  let idea = String(body.idea || '').trim();
  let bundle = null;
  if (mode === 'script') {
    const text = String(body.script || '');
    if (!text.trim()) throw httpError(400, '剧本内容为空');
    if (text.length > 60000) throw httpError(400, '剧本超过 60000 字，请拆分后再导入');
    if (!idea) {
      const first = text.split(/\r?\n/).map((line) => line.trim()).find(Boolean) || '剧本导入';
      idea = first.slice(0, 80);
    }
  } else if (mode === 'json') {
    bundle = body.bundle;
    if (!bundle || typeof bundle !== 'object') throw httpError(400, '需要一个结构化 JSON 包');
    await editorGlobal('intake_validate', {bundle});
    if (!idea) idea = String(bundle?.plotChain?.script?.title || '结构化剧本').slice(0, 80);
  } else if (!idea) {
    throw httpError(400, 'idea is required');
  }
  const created = await createJob({...body, idea}, idea);
  try {
    if (mode === 'script') {
      await editorAction(created.id, 'intake_set', {mode: 'text', text: String(body.script)});
    } else if (mode === 'json') {
      await editorAction(created.id, 'intake_set', {mode: 'json', bundle});
    }
  } catch (error) {
    await rm(created.job, {recursive: true, force: true});
    throw error;
  }
  broadcast({type: 'jobs_changed'});
  return {...created, mode};
}

function normalizeParams(params) {
  const {plots, shots, shots_limit: shotsLimit, shot_seconds: shotSeconds, genre, style, extra, keywords, protagonist, video_backend: backend} = params;
  const clean = {plots, shots, shots_limit: shotsLimit, shot_seconds: shotSeconds, genre, style, extra, protagonist, video_backend: backend};
  if (Array.isArray(keywords)) clean.keywords = keywords;
  return Object.fromEntries(Object.entries(clean).filter(([, value]) => value !== undefined));
}

function execCapture(args) {
  return new Promise((resolve, reject) => {
    const child = spawn(python, ['-m', 'agents.pipeline', ...args], {cwd: repoRoot});
    let out = '';
    let err = '';
    child.stdout.on('data', (chunk) => (out += chunk));
    child.stderr.on('data', (chunk) => (err += chunk));
    child.on('exit', (code) => (code === 0 ? resolve(out) : reject(httpError(500, err.slice(-800) || `exit ${code}`))));
  });
}

function httpError(status, message) {
  const error = new Error(message);
  error.status = status;
  return error;
}

// ----------------------------------------------------------------------------- config

const configPath = path.join(repoRoot, 'configs', 'worldmax.local.yaml');
const SECRET = 'api_key';

async function readConfig() {
  let config = {};
  try {
    config = parseYaml(await readFile(configPath, 'utf8')) || {};
  } catch {
    config = {};
  }
  const masked = {...config};
  if (masked[SECRET]) masked[SECRET] = '';
  return {
    config: masked,
    has_api_key: Boolean(config[SECRET]),
    video_backend: (process.env.WORLDMAX_VIDEO_BACKEND || config.video_backend) === 'local' ? 'local' : 'api',
    catalog,
    python,
    repo_root: repoRoot,
    checkpoint: config.model_root || '',
  };
}

async function saveConfig(body) {
  const current = await readConfig();
  const merged = {...current.config};
  for (const [key, value] of Object.entries(body)) {
    if (value === undefined) continue;
    if (key === SECRET && (value === '' || value === null)) continue; // blank keeps the stored key
    merged[key] = value;
  }
  if (!merged[SECRET] && current.has_api_key) {
    const raw = parseYaml(await readFile(configPath, 'utf8')) || {};
    merged[SECRET] = raw[SECRET];
  }
  const lines = [
    '# WorldMax configuration. Written by the web UI; edit by hand if you prefer.',
    ...Object.entries(merged).map(([key, value]) => `${key}: ${formatYaml(value)}`),
    '',
  ];
  await writeFile(configPath, lines.join('\n'), 'utf8');
  return readConfig();
}

function formatYaml(value) {
  if (typeof value === 'number' || typeof value === 'boolean') return String(value);
  if (value === null) return 'null';
  return JSON.stringify(String(value));
}

// ----------------------------------------------------------------------------- artifacts

const ARTIFACT_TYPES = {
  '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp',
  '.mp4': 'video/mp4', '.json': 'application/json; charset=utf-8', '.txt': 'text/plain; charset=utf-8',
  '.md': 'text/markdown; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.log': 'text/plain; charset=utf-8',
  '.html': 'text/html; charset=utf-8', '.css': 'text/css; charset=utf-8', '.svg': 'image/svg+xml',
  '.woff2': 'font/woff2', '.ico': 'image/x-icon',
};

async function streamArtifact(response, job, relative) {
  let file;
  try {
    file = artifactPath(job, relative);
    const info = await stat(file);
    if (!info.isFile()) throw new Error('not a file');
  } catch {
    return sendJson(response, 404, {error: 'artifact not found'});
  }
  const type = ARTIFACT_TYPES[path.extname(file).toLowerCase()] || 'application/octet-stream';
  response.writeHead(200, {'Content-Type': type, 'Cache-Control': 'no-store'});
  pipeFile(file, response);
}

// A directory, a vanished file or a read error must never take the server down:
// an unhandled 'error' on the stream is an uncaught exception in Node.
function pipeFile(file, response) {
  const stream = createReadStream(file);
  stream.on('error', () => { try { response.destroy(); } catch { /* already closed */ } });
  stream.pipe(response);
}

// ----------------------------------------------------------------------------- http

function sendJson(response, status, payload) {
  const body = JSON.stringify(payload);
  response.writeHead(status, {'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store'});
  response.end(body);
}

async function readBody(request, limit = 1 << 20) {
  const chunks = [];
  let size = 0;
  for await (const chunk of request) {
    size += chunk.length;
    if (size > limit) throw httpError(413, 'body too large');
    chunks.push(chunk);
  }
  return JSON.parse(Buffer.concat(chunks).toString('utf8') || '{}');
}

let vite = null;

const server = createServer(async (request, response) => {
  const url = new URL(request.url || '/', `http://${request.headers.host || 'localhost'}`);
  try {
    if (url.pathname === '/api/events') return openEvents(request, response);
    if (url.pathname === '/api/jobs' && request.method === 'GET') return sendJson(response, 200, {jobs: await listJobs()});
    if (url.pathname === '/api/job' && request.method === 'GET') {
      const detail = await jobDetail(url.searchParams.get('id') || '');
      return detail ? sendJson(response, 200, detail) : sendJson(response, 404, {error: 'job not found'});
    }
    if (url.pathname === '/api/config' && request.method === 'GET') return sendJson(response, 200, await readConfig());
    if (url.pathname === '/api/config' && request.method === 'PUT') return sendJson(response, 200, await saveConfig(await readBody(request)));
    if (url.pathname === '/api/script-template' && request.method === 'GET') {
      const result = await editorGlobal('template', {});
      return sendJson(response, 200, result.bundle || {});
    }
    if (url.pathname === '/api/intake/validate' && request.method === 'POST') {
      const body = await readBody(request, 4 << 20);
      return sendJson(response, 200, await editorGlobal('intake_validate', {bundle: body.bundle}));
    }
    if (url.pathname === '/api/create' && request.method === 'POST') {
      const created = await createFromBody(await readBody(request, 4 << 20));
      return sendJson(response, 201, created);
    }
    if (url.pathname === '/api/edit' && request.method === 'POST') {
      const body = await readBody(request, 4 << 20);
      const job = String(body.job || '');
      const actions = {chain: 'save_chain', screenplay: 'save_screenplay', storyboard: 'save_storyboard'};
      const action = actions[String(body.kind || '')];
      if (!action) throw httpError(400, 'kind must be chain, screenplay or storyboard');
      jobDir(job);
      await assertIdle(job);
      const result = await withEdit(job, () => editorAction(job, action, body.payload || {}));
      broadcast({type: 'jobs_changed'});
      return sendJson(response, 200, result);
    }
    if (url.pathname === '/api/asset' && request.method === 'POST') {
      const body = await readBody(request, 40 << 20);
      const job = String(body.job || '');
      jobDir(job);
      await assertIdle(job);
      const selector = body.selector || {kind: body.kind, name: body.name, slot: body.slot || 'base'};
      const action = String(body.action || 'describe');
      const payload = {action, selector, description: body.description, promptExtra: body.promptExtra,
        prompt: body.prompt};
      let temporary = null;
      try {
        if (action === 'replace') {
          const encoded = String(body.data || '').replace(/^data:[^;]+;base64,/, '');
          if (!encoded) throw httpError(400, '缺少图片数据');
          temporary = path.join(tmpdir(), `worldmax-upload-${randomUUID()}.png`);
          await writeFile(temporary, Buffer.from(encoded, 'base64'));
          payload.source = temporary;
        }
        const result = await withEdit(job, () => editorAction(job, 'asset', payload));
        broadcast({type: 'jobs_changed'});
        if (action === 'regenerate_request') {
          startPipeline(job, ['--regenerate-asset']);
          return sendJson(response, 200, {...result, started: true});
        }
        return sendJson(response, 200, result);
      } finally {
        if (temporary) await rm(temporary, {force: true});
      }
    }
    if (url.pathname === '/api/rebuild/plan' && request.method === 'POST') {
      const body = await readBody(request);
      const job = String(body.job || '');
      jobDir(job);
      return sendJson(response, 200, await editorAction(job, 'plan_rebuild', body));
    }
    if (url.pathname === '/api/rebuild' && request.method === 'POST') {
      const body = await readBody(request);
      const job = String(body.job || '');
      jobDir(job);
      await assertIdle(job);
      const result = await withEdit(job, () => editorAction(job, 'execute_rebuild', body));
      startPipeline(job, []);
      broadcast({type: 'jobs_changed'});
      return sendJson(response, 200, {...result, started: true});
    }
    if (url.pathname === '/api/world/revise' && request.method === 'POST') {
      const body = await readBody(request);
      const job = String(body.job || '');
      jobDir(job);
      await assertIdle(job);
      const result = await withEdit(job, () => editorAction(job, 'request_world_revision', {
        instruction: String(body.instruction || ''),
      }));
      startPipeline(job, ['--revise-world', result.request]);
      broadcast({type: 'jobs_changed'});
      return sendJson(response, 200, {...result, started: true});
    }
    if (url.pathname === '/api/run' && request.method === 'POST') {
      const body = await readBody(request);
      const job = String(body.job || '');
      if (!job) throw httpError(400, 'job is required');
      const dir = jobDir(job);
      const meta = await readJsonOr(path.join(dir, 'job.json'), {});
      if (Object.keys(meta.stale || {}).length) {
        throw httpError(409, '有未重建的修改，请先用「重新生成」处理，或使用 rebuild 接口');
      }
      if (body.from === 'script') throw httpError(400, '网页端不允许从 script 重做（会丢掉已编辑的情节链）');
      const flags = Array.isArray(body.flags) ? body.flags.map(String) : [];
      if (body.from) flags.push('--from', String(body.from));
      return sendJson(response, 200, startPipeline(job, flags));
    }
    if (url.pathname === '/api/stop' && request.method === 'POST') {
      const body = await readBody(request);
      const run = runs.get(String(body.job || ''));
      if (run?.child) {
        run.child.kill('SIGTERM');
        push(String(body.job), '[web] stop requested');
      }
      return sendJson(response, 200, {ok: true});
    }
    if (url.pathname === '/api/job' && request.method === 'DELETE') {
      const job = url.searchParams.get('id') || '';
      const dir = jobDir(job);
      if (runs.get(job)?.child || await lockPid(dir)) {
        throw httpError(409, 'stop the run before deleting it');
      }
      await rm(dir, {recursive: true, force: true});
      runs.delete(job);
      broadcast({type: 'jobs_changed'});
      return sendJson(response, 200, {ok: true});
    }
    if (url.pathname === '/api/artifact' && request.method === 'GET') {
      return streamArtifact(response, url.searchParams.get('job') || '', url.searchParams.get('path') || '');
    }
    if (url.pathname === '/api/health') return sendJson(response, 200, {ok: true, python, repoRoot});
    if (vite) return vite.middlewares(request, response, () => sendJson(response, 404, {error: 'not found'}));
    return serveBuiltApp(response, url.pathname);
  } catch (error) {
    sendJson(response, error.status || 500, {error: error.message || String(error)});
  }
});

function openEvents(request, response) {
  response.writeHead(200, {
    'Content-Type': 'text/event-stream',
    'Cache-Control': 'no-store',
    Connection: 'keep-alive',
  });
  const send = (event) => response.write(`data: ${JSON.stringify(event)}\n\n`);
  subscribers.add(send);
  send({type: 'hello', jobs: []});
  const ping = setInterval(() => response.write(': ping\n\n'), 15000);
  request.on('close', () => {
    clearInterval(ping);
    subscribers.delete(send);
  });
}

async function serveBuiltApp(response, pathname) {
  const dist = path.join(webRoot, 'dist');
  const relative = pathname === '/' ? 'index.html' : pathname.replace(/^\//, '');
  const file = path.resolve(dist, relative);
  try {
    const info = await stat(file);
    if (!info.isFile()) throw new Error('not a file');  // a directory must fall through to index.html
    const type = ARTIFACT_TYPES[path.extname(file).toLowerCase()] || 'application/octet-stream';
    response.writeHead(200, {'Content-Type': type});
    pipeFile(file, response);
  } catch {
    try {
      const html = await readFile(path.join(dist, 'index.html'));
      response.writeHead(200, {'Content-Type': 'text/html; charset=utf-8'});
      response.end(html);
    } catch {
      sendJson(response, 404, {error: 'build the web app first: npm run build'});
    }
  }
}

if (isDev) {
  const {createServer: createViteServer} = await import('vite');
  vite = await createViteServer({root: webRoot, server: {middlewareMode: true}, appType: 'custom'});
}

server.listen(port, host, () => {
  console.log(`WorldMax web: http://${host}:${port}  (python: ${python})`);
  console.log(`jobs: ${outputsRoot}`);
});
