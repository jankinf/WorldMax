import {createServer} from 'vite';
import {watch} from 'node:fs';

const [target, host, port] = process.argv.slice(2);
let watcher;
try {
  watch('.', {persistent: false}).close();
} catch (error) {
  if (!['EMFILE', 'ENOSPC'].includes(error.code)) throw error;
  watcher = {usePolling: true, interval: 500};
}
const vite = await createServer({
  optimizeDeps: {noDiscovery: true, include: ["react", "react-dom/client", "react/jsx-runtime", "react/jsx-dev-runtime", "lucide-react"]},
  server: {host, port: Number(port), strictPort: true, watch: watcher, proxy: {'/api': target}},
});
await vite.listen();
console.log(`WorldMax web: http://${host}:${vite.httpServer.address().port}`);
process.stdin.resume();
process.stdin.on('end', () => vite.close());
