'use strict';
const http = require('http'); const fs = require('fs'); const path = require('path'); const B = require('./board');
const [port, state] = process.argv.slice(2);
const page = fs.readFileSync(path.join(__dirname, 'index.html'));
http.createServer((req, res) => {
  if (req.method === 'GET' && req.url === '/') { res.writeHead(200, {'content-type': 'text/html'}); return res.end(page); }
  if (req.method === 'GET' && req.url === '/api/board') { res.writeHead(200, {'content-type': 'application/json'}); return res.end(JSON.stringify(B.load(state))); }
  if (req.method === 'POST' && req.url === '/api/op') {
    let body = ''; req.on('data', d => body += d); req.on('end', () => {
      const b = B.load(state); let r; try { r = B.apply(b, JSON.parse(body)); } catch { r = {ok: false, error: 'invalid'}; }
      if (r.ok) B.save(state, b); res.writeHead(200, {'content-type': 'application/json'}); res.end(JSON.stringify({result: r, board: b}));
    }); return;
  }
  res.writeHead(404); res.end();
}).listen(+port, '127.0.0.1');
