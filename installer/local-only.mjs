// The whiteboard's server has no login and allows every origin: any website open in the browser, and any other account of the computer, could
// read or wipe the board. excalidraw_run.py loads this file through NODE_OPTIONS into every process that can become the board or talk to it;
// without it Node starts nothing. It refuses
//   - connections of another account, and a board of another account on the port (Linux: only there the kernel tells everybody whose a socket is)
//   - requests that name another host (a name made to point at 127.0.0.1) or come from another origin
//   - being framed by another page, where one click could clear the board
//   - requests of the board's page to other computers; local-page.mjs answers the page with the fonts it would fetch there
import fs from 'node:fs';
import http from 'node:http';
import { served } from './local-page.mjs';

const board = new URL(process.env.EXPRESS_SERVER_URL);
const linux = process.platform === 'linux';

// 127.0.0.1 as the kernel writes it, also for a program that reaches it through an IPv6 socket
const at = (port) => `(?:0{16}F{4}0{4})?0100007F:${Number(port).toString(16).toUpperCase().padStart(4, '0')}`;
const table = (name) => { try { return fs.readFileSync(`/proc/net/${name}`, 'latin1'); } catch { return ''; } };

/** Every socket that `row` finds belongs to this account. None found counts as no; a closed one has no inode and says account 0. */
function mine(row) {
  for (let i = 0; i < 3; i += 1) { // a table that changes while it is read can miss a row
    const found = [...(table('tcp') + table('tcp6')).matchAll(row)];
    if (found.length) return found.every(([, uid, inode]) => Number(uid) === process.getuid() && inode !== '0');
  }
  return false;
}

// Asked once per connection, so a WebSocket or a kept connection costs nothing more. Only 127.0.0.1 itself: from 127.0.0.2 somebody could come
// with the port number of a connection that the owner has open, and its row would answer for them.
const sameAccount = ({ remoteAddress, remotePort, localPort }) => remoteAddress === '127.0.0.1'
  && mine(new RegExp(`: ${at(remotePort)} ${at(localPort)} (?:\\S+ +){4}(\\d+) +\\d+ +(\\d+)`, 'g'));

const { emit } = http.Server.prototype;
http.Server.prototype.emit = function (event, req, res, ...rest) {
  if (event === 'connection' && linux && !sameAccount(req)) { // for a connection the first argument is the socket
    req.destroy();
    return true;
  }
  if (event === 'request' || event === 'upgrade') {
    const { host, origin } = req.headers;
    if (host !== board.host || (origin && origin !== board.origin)) {
      if (event === 'upgrade') res.destroy(); // for an upgrade the second one is the socket
      else res.writeHead(403).end();
      return true;
    }
    if (event === 'request' && served(req, res)) return true;
  }
  return emit.call(this, event, req, res, ...rest);
};

const RULES = `frame-ancestors 'none'; font-src 'self' data:; connect-src 'self' ws://${board.host} data: blob:`;
const { writeHead } = http.ServerResponse.prototype;
http.ServerResponse.prototype.writeHead = function (...args) { // here and not at the request: an error page drops what was set before
  this.setHeader('X-Frame-Options', 'DENY');
  this.setHeader('Content-Security-Policy', [].concat(this.getHeader('Content-Security-Policy') ?? [], RULES));
  return writeHead.apply(this, args);
};

// The MCP server lives as long as a session. When the board stops meanwhile, another account can take the port and wait for the drawings.
const ask = globalThis.fetch;
globalThis.fetch = async (url, ...rest) => {
  if (linux && String(url).startsWith(board.origin) && !mine(new RegExp(`: ${at(board.port)} 0+:0000 0A (?:\\S+ +){3}(\\d+) +\\d+ +(\\d+)`, 'g'))) {
    throw new TypeError(`fetch failed: no board of this account listens on ${board.host}`);
  }
  return ask(url, ...rest);
};
