import {createReadStream} from 'node:fs';
import {stat} from 'node:fs/promises';
import path from 'node:path';

export function httpError(status, message) {
  const error = new Error(message);
  error.status = status;
  return error;
}

function artifactPath(dir, relative) {
  const target = path.resolve(dir, relative);
  if (!target.startsWith(dir + path.sep) && target !== dir) throw httpError(403, 'path escapes the job');
  return target;
}

export const ARTIFACT_TYPES = {
  '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp',
  '.mp4': 'video/mp4', '.json': 'application/json; charset=utf-8', '.txt': 'text/plain; charset=utf-8',
  '.md': 'text/markdown; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.log': 'text/plain; charset=utf-8',
  '.html': 'text/html; charset=utf-8', '.css': 'text/css; charset=utf-8', '.svg': 'image/svg+xml',
  '.woff2': 'font/woff2', '.ico': 'image/x-icon',
};

export async function streamArtifact(response, dir, relative) {
  let file;
  try {
    file = artifactPath(dir, relative);
    const info = await stat(file);
    if (!info.isFile()) throw new Error('not a file');
  } catch {
    return sendJson(response, 404, {error: 'artifact not found'});
  }
  const type = ARTIFACT_TYPES[path.extname(file).toLowerCase()] || 'application/octet-stream';
  response.writeHead(200, {'Content-Type': type, 'Cache-Control': 'no-store'});
  pipeFile(file, response);
}

// A directory, a vanished file or a read error must never take the server down:
// an unhandled 'error' on the stream is an uncaught exception in Node.
export function pipeFile(file, response) {
  const stream = createReadStream(file);
  stream.on('error', () => { try { response.destroy(); } catch { /* already closed */ } });
  stream.pipe(response);
}

// ----------------------------------------------------------------------------- http

export function sendJson(response, status, payload) {
  const body = JSON.stringify(payload);
  response.writeHead(status, {'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store'});
  response.end(body);
}

export async function readBody(request, limit = 1 << 20) {
  const chunks = [];
  let size = 0;
  for await (const chunk of request) {
    size += chunk.length;
    if (size > limit) throw httpError(413, 'body too large');
    chunks.push(chunk);
  }
  return JSON.parse(Buffer.concat(chunks).toString('utf8') || '{}');
}
