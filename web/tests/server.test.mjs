import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {once} from 'node:events';
import {createInterface} from 'node:readline';
import test from 'node:test';

for (const mode of [[], ['--dev']]) {
  test(`worldmax web${mode.length ? ' --dev' : ''} serves the workspace and API`, {timeout: 15000}, async t => {
    const child = spawn('./worldmax', ['web', ...mode], {
      cwd: new URL('../../', import.meta.url),
      env: {...process.env, WORLDMAX_WEB_HOST: '127.0.0.1', WORLDMAX_WEB_PORT: '0'},
      stdio: ['ignore', 'pipe', 'inherit'],
      signal: t.signal,
    });
    t.after(() => child.kill());
    const stdout = createInterface({input: child.stdout});
    const [line] = await Promise.race([
      once(stdout, 'line'),
      once(child, 'exit').then(([code]) => {throw new Error(`server exited with ${code}`);}),
    ]);
    const [url] = line.match(/http:\/\/127\.0\.0\.1:\d+/);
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
