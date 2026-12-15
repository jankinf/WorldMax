import {spawn} from 'node:child_process';
import {createInterface} from 'node:readline';

// A rebuild process owns the same file lock through preflight, archive and run.
// Its stdout is a JSON acknowledgement channel. Logs always go to stderr.
export function pipelineManager({python, repoRoot, jobDir, broadcast, httpError}) {
  const runs = new Map();

  function startPipeline(job, flags, rebuild = null) {
    if (runs.get(job)?.child) throw httpError(409, 'the job is running; stop it before editing');
    const args = rebuild ? ['-m', 'agents.web_rebuild', jobDir(job)]
      : ['-m', 'agents.pipeline', '--job', jobDir(job), ...flags];
    const child = spawn(python, args, {
      cwd: repoRoot, env: {...process.env, PYTHONUNBUFFERED: '1', PYTHONIOENCODING: 'utf-8'},
      stdio: [rebuild ? 'pipe' : 'ignore', 'pipe', 'pipe'],
    });
    const run = {child, lines: [], error: ''};
    runs.set(job, run);
    broadcast({type: 'jobs_changed'});
    function log(line) {
      if (!line.trim()) return;
      run.lines.push(line);
      if (run.lines.length > 4000) run.lines.splice(0, 1000);
      broadcast({type: 'log', job, line});
      const match = /^\[([a-z_]+)(?: [^\]]*)?\]\s*(.*)$/.exec(line);
      if (match) broadcast({type: 'progress', job, stage: match[1], detail: match[2]});
    }
    const stdout = createInterface({input: child.stdout});
    createInterface({input: child.stderr}).on('line', log);
    child.on('error', error => { run.error = error.message; });
    child.on('close', (code, signal) => {
      run.child = null;
      if (code !== 0 && !run.error) run.error = 'pipeline exited with code ' + (code ?? signal);
      log(run.error || '[web] pipeline finished');
      broadcast({type: 'jobs_changed'});
    });
    if (!rebuild) {
      stdout.on('line', log);
      return {started: true};
    }
    return new Promise((resolve, reject) => {
      stdout.on('line', line => {
        let result;
        try { result = JSON.parse(line); } catch { log(line); return; }
        if (result.ok) resolve(result);
        else {
          run.error = result.error;
          reject(httpError(422, run.error));
        }
      });
      child.once('close', () => reject(httpError(500, run.error || 'could not start')));
      child.stdin.on('error', error => reject(httpError(500, error.message)));
      child.stdin.end(JSON.stringify(rebuild));
    });
  }

  function stopPipeline(job) {
    const child = runs.get(job)?.child;
    if (!child || !child.kill('SIGTERM')) throw httpError(409, 'No active workspace process for this job.');
  }
  return {runs, startPipeline, stopPipeline};
}
