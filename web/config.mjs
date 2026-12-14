import {readFile, writeFile} from 'node:fs/promises';
import {parse, stringify} from 'yaml';

const secretKeys = new Set(['api_key', 'video_api_key']);

async function readStored(path) {
  let source;
  try {
    source = await readFile(path, 'utf8');
  } catch (error) {
    if (error.code === 'ENOENT') return {};
    throw error;
  }
  // Parser errors may contain a line of YAML with credentials.
  try {
    const config = parse(source) ?? {};
    if (typeof config === 'object' && !Array.isArray(config)) return config;
  } catch {
    // Report only the file name to the client.
  }
  throw new Error('Invalid YAML mapping in worldmax.local.yaml');
}

export async function readSettings(path, env = process.env) {
  const stored = await readStored(path);
  return {
    config: Object.fromEntries(Object.entries(stored).filter(([key]) => !secretKeys.has(key))),
    has_api_key: Boolean(env.WORLDMAX_API_KEY || stored.api_key),
    has_video_api_key: Boolean(env.WORLDMAX_VIDEO_API_KEY || stored.video_api_key),
    video_backend: (env.WORLDMAX_VIDEO_BACKEND || stored.video_backend) === 'local' ? 'local' : 'api',
  };
}

export async function saveSettings(path, changes) {
  const stored = await readStored(path);
  for (const [key, value] of Object.entries(changes)) {
    if (secretKeys.has(key) && (value == null || value === '')) continue;
    stored[key] = value;
  }
  await writeFile(path, stringify(stored), {mode: 0o600});
}
