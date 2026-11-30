'use strict';
const fs = require('fs'); const path = require('path'); const B = require('./board');
const [inp, out, state] = process.argv.slice(2);
const ops = JSON.parse(fs.readFileSync(inp, 'utf8')).ops; const b = B.load(state);
const results = ops.map(op => B.apply(b, op)); B.save(state, b);
fs.mkdirSync(out, {recursive: true}); fs.writeFileSync(path.join(out, 'result.json'), JSON.stringify({results, board: b}));
