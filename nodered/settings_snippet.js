/**
 * PlantPulse v2 - Phase 4 - Node-RED settings for the SEPARATE v2 instance.
 *
 * Used by scripts/start-nodered.ps1:
 *   node-red --userDir nodered/userdir --settings nodered/settings_snippet.js
 * v1's own C:\Users\User\.node-red\settings.js is NOT used and NOT changed, so v1 keeps working.
 * (CLAUDE.md calls this a "snippet": these are the hardening keys; they are complete enough to be
 *  used as the whole settings file, so nothing has to be merged by hand.)
 *
 * Hardening - fixes v1's "open Node-RED editor" problem:
 *   adminAuth        the editor and admin API need a login (user "admin"; bcrypt hash from env)
 *   credentialSecret node credentials (e.g. the e-mail password) are encrypted with this key (from env)
 *   uiHost           listen on 127.0.0.1 only - nothing on the network can reach the editor/dashboard
 *   contextStorage   flow context (edge seq numbers, replay guard) is saved to disk and survives
 *                    restarts (v1 lost its state on every restart)
 * Secrets are read from environment variables set by start-nodered.ps1 from config/nodered.env.
 * If one is missing, Node-RED refuses to start (fail closed) instead of starting unprotected.
 */
function required(name) {
    const value = process.env[name];
    if (!value) {
        throw new Error(name + " is not set. Start Node-RED with scripts/start-nodered.ps1 " +
                        "(and run python scripts/gen_secrets.py first).");
    }
    return value;
}

module.exports = {
    flowFile: "flows.json",
    flowFilePretty: true,
    credentialSecret: required("NODE_RED_CREDENTIAL_SECRET"),

    uiHost: "127.0.0.1",
    uiPort: 1880,

    adminAuth: {
        type: "credentials",
        users: [{ username: "admin", password: required("NODE_RED_ADMIN_HASH"), permissions: "*" }]
    },

    contextStorage: {
        default: { module: "localfilesystem" }
    },

    // Lets function nodes load modules in their Setup -> Modules tab (we only load Node's "crypto").
    functionExternalModules: true,
    functionTimeout: 0,

    // Do not expose environment variables / global context keys to the editor sidebar.
    exportGlobalContextKeys: false,

    logging: { console: { level: "info", metrics: false, audit: false } },

    editorTheme: {
        header: { title: "PlantPulse v2 (Node-RED)" },
        projects: { enabled: false }
    }
};
