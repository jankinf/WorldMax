import assert from 'node:assert/strict';
import test from 'node:test';
import {mkdtemp, mkdir, rm, writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {runEvents} from '../server/events.mjs';

const row = (fields) => JSON.stringify({time: '2026-12-17T09:00:00.000Z', run_id: 'run', ...fields});

async function fixture(t) {
  const dir = await mkdtemp(path.join(tmpdir(), 'worldmax-events-'));
  t.after(() => rm(dir, {recursive: true, force: true}));
  await mkdir(path.join(dir, 'logs'));
  return dir;
}

test('reads every run, keeps order and exposes run metadata', async t => {
  const dir = await fixture(t);
  await writeFile(path.join(dir, 'logs', '20261217T090000.000Z-aaa.jsonl'), [
    row({run_id: 'aaa', event: 'run.start', operation: 'generate'}),
    row({run_id: 'aaa', event: 'stage.done', stage: 'script', elapsed_ms: 1200}),
    'not json',
  ].join('\n') + '\n');
  await writeFile(path.join(dir, 'logs', '20261217T100000.000Z-bbb.jsonl'), [
    row({run_id: 'bbb', event: 'run.start', operation: 'resume'}),
    row({run_id: 'bbb', event: 'clip.attempt', stage: 'video', shot: 2, attempt: 1}),
    row({run_id: 'bbb', event: 'stage.failed', stage: 'video', error: 'RuntimeError',
         frames: [{file: 'core/job.py', line: 12, function: 'mark'}]}),
  ].join('\n') + '\n');
  const result = await runEvents(dir);
  assert.deepEqual(result.runs.map(item => item.run_id), ['bbb', 'aaa']);
  assert.equal(result.runs[1].operation, 'generate');
  assert.equal(result.events.length, 5);
  assert.equal(result.events.at(-1).error, 'RuntimeError');
  assert.equal(result.events.at(-1).frames[0].line, 12);
  assert.equal(result.truncated, false);
});

test('stage and shot isolate the events of one node', async t => {
  const dir = await fixture(t);
  await writeFile(path.join(dir, 'logs', 'one.jsonl'), [
    row({event: 'stage.start', stage: 'script'}),
    row({event: 'clip.attempt', stage: 'video', shot: 1, attempt: 1}),
    row({event: 'clip.attempt', stage: 'video', shot: 2, attempt: 2}),
    row({event: 'task.created', stage: 'video', shot: 1}),
  ].join('\n') + '\n');
  const stage = await runEvents(dir, {stage: 'video'});
  assert.deepEqual(stage.events.map(item => item.event),
    ['clip.attempt', 'clip.attempt', 'task.created']);
  const shot = await runEvents(dir, {stage: 'video', shot: '1'});
  assert.deepEqual(shot.events.map(item => item.event), ['clip.attempt', 'task.created']);
  assert.equal(shot.events[0].attempt, 1);
});

test('run filter, event cap and malformed rows', async t => {
  const dir = await fixture(t);
  await writeFile(path.join(dir, 'logs', 'one.jsonl'), [
    row({run_id: 'one', event: 'run.start', operation: 'generate'}),
    row({run_id: 'one', event: 'stage.done', stage: 'script', long: 'x'.repeat(900)}),
  ].join('\n') + '\n');
  await writeFile(path.join(dir, 'logs', 'two.jsonl'), [
    row({run_id: 'two', event: 'run.start', operation: 'resume'}),
  ].join('\n') + '\n');
  const one = await runEvents(dir, {run: 'one'});
  assert.deepEqual(one.runs.map(item => item.run_id), ['one']);
  assert.equal(one.events.length, 2);
  assert.equal(one.events.at(-1).long.length, 400);
  const capped = await runEvents(dir, {limit: 1});
  assert.equal(capped.events.length, 1);
  assert.equal(capped.events[0].run_id, 'two');
  assert.equal(capped.truncated, true);
  const empty = await runEvents(path.join(dir, 'missing'));
  assert.deepEqual(empty, {runs: [], events: [], truncated: false});
});
