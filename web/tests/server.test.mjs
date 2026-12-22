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
