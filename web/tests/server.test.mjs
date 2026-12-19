import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {once} from 'node:events';
import {createInterface} from 'node:readline';
import test from 'node:test';
import {mkdir, mkdtemp, rm, writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {jobDetail, listJobs} from '../server/jobs.mjs';

test('a finished web run cannot hide newer CLI progress', async t => {
  const dir = await mkdtemp(path.join(tmpdir(), 'worldmax-'));
  t.after(() => rm(dir, {recursive: true, force: true}));
  await writeFile(path.join(dir, 'job.json'), '{}');
  await writeFile(path.join(dir, 'run.log'), '镜'.repeat(100000) + '\n' + 'test\n'.repeat(700) + 'latest\n');
  const {log} = await jobDetail('sample', dir, {child: null, lines: ['old']});
  assert.equal(log.length, 600);
  assert.equal(log.at(-1), 'latest');
});

test('job list uses display titles and media versions', async t => {
  const root = await mkdtemp(path.join(tmpdir(), 'worldmax-jobs-'));
  t.after(() => rm(root, {recursive: true, force: true}));
  const job = async (id, meta) => {
    await mkdir(path.join(root, id), {recursive: true});
    if (meta !== undefined) {
      await writeFile(path.join(root, id, 'job.json'), typeof meta === 'string' ? meta : JSON.stringify(meta));
    }
  };
  await job('demo', {title: '原题', displayTitle: '新标题'});
  await mkdir(path.join(root, 'demo/final'), {recursive: true});
  await writeFile(path.join(root, 'demo/final/final.mp4'), 'final');
  await mkdir(path.join(root, 'demo/shots/shot_000'), {recursive: true});
  await writeFile(path.join(root, 'demo/shots/shot_000/video.mp4'), 'video');
  await job('legacy', {title: '旧项目'});
  await job('broken', '{not json');
  await job('archive', {title: '归档'});
  await job('gui', {title: '内部'});
  await job('empty');

  const jobs = await listJobs(root, new Map());
  assert.deepEqual(jobs.map(item => item.id), ['legacy', 'demo']);
  const [legacy, demo] = jobs;
  assert.equal(demo.title, '新标题');
  assert.equal(legacy.title, '旧项目');
  assert.equal(typeof demo.updated, 'number');
  assert.equal(typeof demo.final, 'number');
  assert.equal(typeof demo.first, 'number');
  assert.equal(demo.reference, undefined);
  assert.equal(legacy.final, undefined);
});

async function launch(t, mode = []) {
  const child = spawn('./worldmax', ['web', ...mode], {
    cwd: new URL('../../', import.meta.url),
    env: {...process.env, WORLDMAX_WEB_HOST: '127.0.0.1', WORLDMAX_WEB_PORT: '0'},
    stdio: ['ignore', 'pipe', 'inherit'],
  });
  t.after(async () => {
    if (child.exitCode === null && child.signalCode === null) {
      const exited = once(child, 'exit');
      child.kill();
      await exited;
    }
  });
  const stdout = createInterface({input: child.stdout});
  let url;
  for await (const line of stdout) {
    url = line.match(/^WorldMax web: (http:\/\/127\.0\.0\.1:\d+)/)?.[1];
    if (url) break;
  }
  assert.ok(url, 'server exited before printing its listening address');
  return url;
}

for (const mode of [[], ['--dev']]) {
  test(`worldmax web${mode.length ? ' --dev' : ''} serves the workspace and API`, {timeout: 15000}, async t => {
    const url = await launch(t, mode);
    const page = await fetch(url);
    assert.equal(page.status, 200);
    const html = await page.text();
    assert.match(html, /id="root"/);
    if (mode.length) assert.match(html, /@vite\/client/);
    const health = await fetch(url + '/api/health');
    assert.equal((await health.json()).ok, true);
    assert.equal((await fetch(url + '/api/unknown')).status, 404);
  });
}

test('profiles API never returns keys and rejects invalid saves', {timeout: 15000}, async t => {
  const url = await launch(t);
  const profiles = await (await fetch(url + '/api/profiles')).json();
  assert.equal(profiles.ok, true);
  for (const section of ['gateways', 'agents', 'videos']) assert.ok(Array.isArray(profiles[section]));
  for (const section of ['gateways', 'videos']) {
    for (const row of profiles[section]) {
      assert.equal('api_key' in row, false);
      assert.equal(typeof row.has_api_key, 'boolean');
    }
  }
  for (const key of ['gateway_id', 'agent_id', 'video_id']) assert.equal(typeof profiles.defaults[key], 'string');

  const save = body => fetch(url + '/api/profiles', {
    method: 'PUT', headers: {'content-type': 'application/json'}, body: JSON.stringify(body),
  });
  const invalid = await save({gateways: [{name: 'g', base_url: 'ftp://not-http'}]});
  assert.equal(invalid.status, 422);
  assert.match((await invalid.json()).error, /http:\/\//);
});

test('edit API accepts only the documented kinds', {timeout: 15000}, async t => {
  const url = await launch(t);
  const edit = kind => fetch(url + '/api/edit', {
    method: 'POST', headers: {'content-type': 'application/json'},
    body: JSON.stringify({job: 'missing', kind, payload: {}}),
  });
  for (const kind of ['bogus', 'constructor', '__proto__', 'toString']) {
    const response = await edit(kind);
    assert.equal(response.status, 400, kind);
    assert.match((await response.json()).error, /kind must be/);
  }
  const response = await edit('rename');
  assert.equal(response.status, 404, 'a valid kind moves on to the job lookup');
});
