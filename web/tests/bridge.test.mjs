import assert from 'node:assert/strict';
import test from 'node:test';
import {chmod, mkdtemp, readFile, rm, writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {pythonBridge} from '../server/bridge.mjs';

test('create forwards profile ids, keywords and whitelisted params only', async t => {
  const dir = await mkdtemp(path.join(tmpdir(), 'worldmax-bridge-'));
  t.after(() => rm(dir, {recursive: true, force: true}));
  const log = path.join(dir, 'args.txt');
  const shim = path.join(dir, 'python');
  const job = path.join(dir, 'outputs', 'job-1');
  await writeFile(shim, [
    '#!/bin/sh',
    `printf '%s\\n' "$@" > '${log}'`,
    `printf '%s\\n' '${JSON.stringify({job})}'`,
    '',
  ].join('\n'));
  await chmod(shim, 0o755);
  const bridge = pythonBridge({
    python: shim, repoRoot: dir, outputsRoot: path.join(dir, 'outputs'),
    jobDir: () => dir, broadcast: () => {}, catalog: {},
  });

  const created = await bridge.createFromBody({
    idea: 'a quiet station at dawn',
    params: {
      plots: 3, shots: 4, keywords: ['rain', 'clock'],
      gateway_id: 'gw_1', agent_id: 'ag_1', video_id: 'vd_1',
      video_backend: 'h3', unknown: 'drop me',
    },
  });
  assert.deepEqual(created, {id: 'job-1', job, mode: 'idea'});
  const args = (await readFile(log, 'utf8')).trim().split('\n');
  const flag = (name) => {
    const index = args.indexOf(name);
    assert.ok(index >= 0, `missing ${name} in ${args.join(' ')}`);
    return args[index + 1];
  };
  assert.equal(flag('--create-only'), 'a quiet station at dawn');
  assert.equal(flag('--plots'), '3');
  assert.equal(flag('--shots'), '4');
  assert.equal(flag('--keywords'), 'rain,clock');
  assert.equal(flag('--video-backend'), 'h3');
  assert.equal(flag('--gateway-id'), 'gw_1');
  assert.equal(flag('--agent-id'), 'ag_1');
  assert.equal(flag('--video-id'), 'vd_1');
  assert.ok(!args.includes('--unknown'));

  await bridge.createFromBody({
    idea: 'b',
    params: {shots_limit: 2, keywords: 'not-a-list', agent_id: '', video_id: null, mystery: 'x'},
  });
  const second = (await readFile(log, 'utf8')).trim().split('\n');
  assert.equal(second[second.indexOf('--shots-limit') + 1], '2');
  for (const name of ['--keywords', '--agent-id', '--video-id', '--mystery']) {
    assert.ok(!second.includes(name), name);
  }
});
