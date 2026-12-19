import {spawn} from 'node:child_process';
import {rm} from 'node:fs/promises';
import path from 'node:path';
import {httpError} from './http.mjs';

export function pythonBridge({python, repoRoot, outputsRoot, jobDir, broadcast, catalog}) {
  function execJson(args, payload) {
    return new Promise((resolve, reject) => {
      const child = spawn(python, args, {cwd: repoRoot, env: {...process.env, PYTHONIOENCODING: 'utf-8'}});
      let out = '';
      let err = '';
      child.stdout.on('data', (chunk) => (out += chunk));
      child.stderr.on('data', (chunk) => (err += chunk));
      child.on('error', (error) => reject(httpError(500, error.message)));
      child.on('close', (code) => {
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
    return execJson(['-m', 'worldmax.app.editor', '--job', dir, '--action', action], payload);
  }

  function editorGlobal(action, payload) {
    return execJson(['-m', 'worldmax.app.editor', '--action', action], payload);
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
    const {plots, shots, shots_limit: shotsLimit, shot_seconds: shotSeconds, genre, style, extra, keywords, protagonist, video_backend: backend,
      gateway_id: gatewayId, agent_id: agentId, video_id: videoId} = params;
    const clean = {plots, shots, shots_limit: shotsLimit, shot_seconds: shotSeconds, genre, style, extra, protagonist,
      video_backend: backend, gateway_id: gatewayId, agent_id: agentId, video_id: videoId};
    if (Array.isArray(keywords)) clean.keywords = keywords;
    return Object.fromEntries(Object.entries(clean).filter(([, value]) => value !== undefined));
  }

  function execCapture(args) {
    return new Promise((resolve, reject) => {
      const child = spawn(python, ['-m', 'worldmax.app.pipeline', ...args], {cwd: repoRoot});
      let out = '';
      let err = '';
      child.stdout.on('data', (chunk) => (out += chunk));
      child.stderr.on('data', (chunk) => (err += chunk));
      child.on('error', error => reject(httpError(500, error.message)));
      child.on('close', (code) => (code === 0 ? resolve(out) : reject(httpError(500, err.slice(-800) || `exit ${code}`))));
    });
  }

  async function readConfig(changes) {
    const settings = await execJson(['-m', 'worldmax.core.settings_io', changes ? 'save' : 'read'], changes);
    const {workflow} = settings;
    const stages = workflow.stages.map(key => catalog.stages.find(row => row.key === key));
    return {...settings, catalog: {...catalog, stages, workflow}, python, repo_root: repoRoot,
      checkpoint: settings.config.model_root || ''};
  }

  async function readProfiles(changes) {
    return execJson(['-m', 'worldmax.core.profiles', changes ? 'save' : 'read'], changes);
  }

  return {editorAction, editorGlobal, createFromBody, readConfig, readProfiles};
}
