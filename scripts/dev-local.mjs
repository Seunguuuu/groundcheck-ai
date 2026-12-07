// Loopback-only Node development. Deployment still uses the Cloudflare config.
import {createServer} from 'vite';

process.env.GROUNDCHECK_LOCAL_NODE='1';
const port=Number(process.env.PORT || 3000);
if(!Number.isInteger(port) || port<1024 || port>65535)throw new Error('PORT must be an integer between 1024 and 65535.');
// Rebuild stale Vite dependency entries without deleting source or review data.
const server=await createServer({optimizeDeps:{force:process.argv.includes('--force')},
  server:{host:'127.0.0.1',port,strictPort:true}});
let closing=false;
async function close(){if(closing)return;closing=true;await server.close();process.exit(0);}
process.once('SIGINT',close);process.once('SIGTERM',close);
await server.listen();
server.printUrls();
console.log('GroundCheck local Node runtime · Cloudflare deployment unchanged · no model calls on startup.');
