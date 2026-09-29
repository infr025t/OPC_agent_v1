import assert from 'node:assert/strict';
import { connectWS, api } from '../frontend/src/api.js';

globalThis.location = { protocol: 'http:', host: 'localhost' };
const sockets = [];
globalThis.WebSocket = class {
  constructor() { sockets.push(this); }
  close() { this.onclose?.(); }
};
let reconnect;
let cleared = false;
globalThis.setTimeout = (fn) => { reconnect = fn; return 7; };
globalThis.clearTimeout = (id) => { cleared = id === 7; };
const close = connectWS('aaaaaaaaaa', () => {}, () => {});
sockets[0].onclose();
close();
assert.equal(cleared, true);
reconnect();
assert.equal(sockets.length, 1, 'unmounted socket must not reconnect');

globalThis.fetch = async () => ({ ok: false, status: 422, statusText: 'Invalid',
  json: async () => ({ detail: [{ loc: ['body', 'school'], msg: 'Required' }] }) });
await assert.rejects(api.getSession('test'), (error) => error.status === 422 && error.message === 'school: Required');
console.log('PASS: reconnect cleanup and validation error formatting');
