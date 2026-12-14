import assert from 'node:assert/strict';
import {mkdtemp, readFile, rm, writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import test from 'node:test';
import {parse} from 'yaml';
import {readSettings, saveSettings} from './config.mjs';

test('settings only expose key presence and preserve secrets on unrelated edits', async (t) => {
  const dir = await mkdtemp(path.join(tmpdir(), 'worldmax-config-'));
  t.after(() => rm(dir, {recursive: true}));
  const file = path.join(dir, 'test.yaml');
  const keys = {api_key: 'mock-main', video_api_key: 'mock-video'};
  await saveSettings(file, keys);
  await saveSettings(file, {api_key: '', video_api_key: null, seed: 17});
  assert.deepEqual(await readSettings(file, {}), {
    config: {seed: 17}, has_api_key: true, has_video_api_key: true, video_backend: 'api',
  });
  assert.deepEqual(parse(await readFile(file, 'utf8')), {...keys, seed: 17});
  await writeFile(file, 'api_key: [mock-main');
  await assert.rejects(saveSettings(file, {}), {message: 'Invalid YAML mapping in worldmax.local.yaml'});
  assert.equal(await readFile(file, 'utf8'), 'api_key: [mock-main');
});
