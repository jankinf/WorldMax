import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {once} from 'node:events';
import {createInterface} from 'node:readline';
import test from 'node:test';
import {mkdtemp, rm, writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {jobDetail} from '../server/jobs.mjs';

test('a finished web run cannot hide newer CLI progress', async t => {
  const dir = await mkdtemp(path.join(tmpdir(), 'worldmax-'));
  t.after(() => rm(dir, {recursive: true, force: true}));
  await writeFile(path.join(dir, 'job.json'), '{}');
  await writeFile(path.join(dir, 'run.log'), '镜'.repeat(100000) + '\n' + 'test\n'.repeat(700) + 'latest\n');
  const {log} = await jobDetail('sample', dir, {child: null, lines: ['old']});
  assert.equal(log.length, 600);
  assert.equal(log.at(-1), 'latest');
});

for (const mode of [[], ['--dev']]) {
  test(`worldmax web${mode.length ? ' --dev' : ''} serves the workspace and API`, {timeout: 15000}, async t => {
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
