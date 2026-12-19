// Local workspace HTTP routes and event stream.
import {pipelineManager} from './server/runs.mjs';
import {pythonBridge} from './server/bridge.mjs';
import {listJobs, jobDetail, lockPid, readJsonOr} from './server/jobs.mjs';
import {runEvents} from './server/events.mjs';
import {ARTIFACT_TYPES, sendJson, readBody, streamArtifact, pipeFile, httpError} from './server/http.mjs';
import {readFile, rm, stat, writeFile} from 'node:fs/promises';
import {existsSync, watch} from 'node:fs';
import {createServer} from 'node:http';
import {randomUUID} from 'node:crypto';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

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

const {runs, startPipeline, stopPipeline} = pipelineManager({python, repoRoot, jobDir, broadcast, httpError});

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

const {editorAction, editorGlobal, createFromBody, readConfig, readProfiles} = pythonBridge({
  python, repoRoot, outputsRoot, jobDir, broadcast, catalog,
});

let vite = null;

const server = createServer(async (request, response) => {
  const url = new URL(request.url || '/', `http://${request.headers.host || 'localhost'}`);
  try {
    if (url.pathname === '/api/events') return openEvents(request, response);
    if (url.pathname === '/api/jobs' && request.method === 'GET') return sendJson(response, 200, {jobs: await listJobs(outputsRoot, runs)});
    if (url.pathname === '/api/job' && request.method === 'GET') {
      const id = url.searchParams.get('id') || '';
      const detail = await jobDetail(id, jobDir(id), runs.get(id));
      return detail ? sendJson(response, 200, detail) : sendJson(response, 404, {error: 'job not found'});
    }
    if (url.pathname === '/api/job/events' && request.method === 'GET') {
      const result = await runEvents(jobDir(url.searchParams.get('id') || ''), {
        run: url.searchParams.get('run') || '',
        stage: url.searchParams.get('stage') || '',
        shot: url.searchParams.get('shot') || '',
      });
      return sendJson(response, 200, result);
    }
    if (url.pathname === '/api/config' && request.method === 'GET') return sendJson(response, 200, await readConfig());
    if (url.pathname === '/api/config' && request.method === 'PUT') return sendJson(response, 200, await readConfig(await readBody(request)));
    if (url.pathname === '/api/profiles' && request.method === 'GET') return sendJson(response, 200, await readProfiles());
    if (url.pathname === '/api/profiles' && request.method === 'PUT') {
      await readProfiles(await readBody(request, 2 << 20));
      return sendJson(response, 200, await readConfig());
    }
    if (url.pathname === '/api/coder/login-check' && request.method === 'POST') {
      const {backend} = await readBody(request, 1024);
      return sendJson(response, 200, await editorGlobal('coder_login_check', {backend}));
    }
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
      const actions = {chain: 'save_chain', screenplay: 'save_screenplay', storyboard: 'save_storyboard', rename: 'rename'};
      const action = Object.hasOwn(actions, body.kind) && actions[body.kind];
      if (!action) throw httpError(400, 'kind must be chain, screenplay, storyboard or rename');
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
      const result = await withEdit(job, () => startPipeline(job, [], body));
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
      await assertIdle(job);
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
      stopPipeline(String(body.job || ''));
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
      return streamArtifact(response, jobDir(url.searchParams.get('job') || ''), url.searchParams.get('path') || '');
    }
    if (url.pathname === '/api/health') return sendJson(response, 200, {ok: true, python, repoRoot});
    if (url.pathname.startsWith('/api/')) return sendJson(response, 404, {error: 'not found'});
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
  // On Linux the per-user inotify instance limit can be exhausted by other apps.
  let watcher;
  try {
    watch(webRoot, {persistent: false}).close();
  } catch (error) {
    if (!['EMFILE', 'ENOSPC'].includes(error.code)) throw error;
    console.warn('File watchers unavailable. Using polling for development.');
    watcher = {usePolling: true, interval: 500};
  }
  vite = await createViteServer({
    root: webRoot,
    appType: 'spa',
    server: {middlewareMode: true, hmr: {server}, watch: watcher},
  });
}

server.listen(port, host, () => {
  console.log(`WorldMax web: http://${host}:${server.address().port}  (python: ${python})`);
  console.log(`jobs: ${outputsRoot}`);
});
