// PlantPulse v2 - Phase 4 - run ONE Node-RED function node's code outside Node-RED.
// Used by the Python tests (tests/helpers.py: run_js). Reads a JSON request on stdin:
//   {code, msg, env: {NAME: value}, flow: {key: value}}
// and prints JSON: {result, flow, log: {status, warn, error}}.
// The code is wrapped exactly like Node-RED wraps it - as a function body with
// (msg, node, flow, env, RED, crypto, Buffer) - with small mocks for node / flow / env / RED.
// "crypto" stands in for the module loaded in the function node's Setup -> Modules tab.
"use strict";
const crypto = require("crypto");

let input = "";
process.stdin.setEncoding("utf8");
process.stdin.on("data", d => { input += d; });
process.stdin.on("end", () => {
    const req = JSON.parse(input);
    const store = req.flow || {};
    const log = { status: [], warn: [], error: [] };
    const node = {
        status: s => log.status.push(s),
        warn: m => log.warn.push(String(m)),
        error: m => log.error.push(String(m)),
        log: () => {},
        send: () => {},
        done: () => {}
    };
    const flow = { get: k => store[k], set: (k, v) => { store[k] = v; } };
    const env = { get: k => (req.env || {})[k] };
    const RED = { util: { cloneMessage: m => JSON.parse(JSON.stringify(m)) } };
    let result = null;
    try {
        const fn = new Function("msg", "node", "flow", "env", "RED", "crypto", "Buffer", req.code);
        result = fn(req.msg, node, flow, env, RED, crypto, Buffer);
        if (result === undefined) { result = null; }
    } catch (e) {
        log.error.push("THROWN: " + e.message);
    }
    process.stdout.write(JSON.stringify({ result: result, flow: store, log: log }));
});
