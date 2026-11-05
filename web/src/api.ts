export function artifactUrl(job: string, relative: string): string {
  return `/api/artifact?job=${encodeURIComponent(job)}&path=${encodeURIComponent(relative)}`;
}

export function shotUrl(job: string, relative: string, cacheKey?: string): string {
  const base = artifactUrl(job, relative);
  return cacheKey ? `${base}&v=${encodeURIComponent(cacheKey)}` : base;
}

/** POST JSON; throws an Error carrying the server's message. */
export async function postJson<T = unknown>(url: string, body: unknown): Promise<T> {
  const response = await fetch(url, {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(body),
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error((payload as {error?: string}).error || `HTTP ${response.status}`);
  }
  return payload as T;
}

export function readFileAsDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ''));
    reader.onerror = () => reject(new Error(`could not read ${file.name}`));
    reader.readAsDataURL(file);
  });
}

export function readFileAsText(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ''));
    reader.onerror = () => reject(new Error(`could not read ${file.name}`));
    reader.readAsText(file);
  });
}
