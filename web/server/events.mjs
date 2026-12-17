// Structured run events from <job>/logs/*.jsonl, for the workspace's event panel.
// Each execution writes its own JSONL file (see worldmax.core.runlog). The panel
// reads them on demand; the pipeline never sends these rows through the SSE log
// stream, which only carries human-readable progress lines.
import {open, readdir, stat} from 'node:fs/promises';
import path from 'node:path';

const MAX_RUN_FILES = 20;
const MAX_EVENTS = 2000;
const MAX_FILE_BYTES = 4 << 20;

function clean(row) {
  const out = {};
  for (const [key, value] of Object.entries(row)) {
    if (value === null || ['string', 'number', 'boolean'].includes(typeof value)) {
      out[key] = typeof value === 'string' ? value.slice(0, 400) : value;
    } else if (Array.isArray(value) && value.length <= 6) {
      out[key] = value.map(item => item && typeof item === 'object' && !Array.isArray(item)
        ? clean(item) : typeof item === 'string' ? item.slice(0, 200) : item);
    }
  }
  return out;
}

async function readRows(file, cap) {
  const handle = await open(file, 'r');
  try {
    const {size} = await handle.stat();
    const length = Math.min(size, cap);
    const buffer = Buffer.alloc(length);
    const {bytesRead} = await handle.read(buffer, 0, length, size - length);
    let text = buffer.toString('utf8', 0, bytesRead);
    if (size > length) text = text.slice(text.indexOf('\n') + 1);
    const rows = [];
    for (const line of text.split(/\r?\n/)) {
      if (!line) continue;
      try {
        const row = JSON.parse(line);
        if (row && typeof row === 'object' && !Array.isArray(row)) rows.push(clean(row));
      } catch { /* a partial line at the tail or a malformed row */ }
    }
    return {rows, truncated: size > length};
  } finally {
    await handle.close();
  }
}

function matches(row, stage, shot) {
  // runlog.span("stage", stage=name) puts the stage on every nested event, so
  // this one field is enough to isolate a whole stage's clip and task rows.
  if (stage && row.stage !== stage) return false;
  if (shot && row.shot !== Number(shot)) return false;
  return true;
}

export async function runEvents(dir, {run = '', stage = '', shot = '', limit = MAX_EVENTS} = {}) {
  const logs = path.join(dir, 'logs');
  let files;
  try {
    // Names start with a UTC timestamp, so lexicographic order is chronological.
    // Aggregate oldest first; the run list is reversed for the picker afterwards.
    files = (await readdir(logs)).filter(name => name.endsWith('.jsonl')).sort();
  } catch {
    return {runs: [], events: [], truncated: false};
  }
  const wanted = run ? files.filter(name => name === `${run}.jsonl` || name.startsWith(`${run}.`))
    : files.slice(-MAX_RUN_FILES);
  let truncated = files.length > wanted.length;
  const runs = [];
  const matched = [];
  for (const name of wanted) {
    let info;
    try {
      info = await stat(path.join(logs, name));
      if (!info.isFile()) continue;
    } catch { continue; }
    let result;
    try {
      result = await readRows(path.join(logs, name), MAX_FILE_BYTES);
    } catch { continue; }
    truncated ||= result.truncated;
    const rows = result.rows;
    if (!rows.length) continue;
    const first = rows[0];
    runs.push({
      run_id: first.run_id || name.slice(0, -'.jsonl'.length),
      operation: first.operation || '',
      count: rows.length,
      started: first.time || '',
      ended: rows.at(-1).time || '',
    });
    for (const row of rows) {
      if (matches(row, stage, shot)) matched.push(row);
    }
  }
  if (matched.length > limit) truncated = true;
  return {runs: runs.reverse(), events: matched.slice(-limit), truncated};
}
