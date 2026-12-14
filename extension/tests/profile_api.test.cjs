const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../services/api.js"), "utf8")
  .replace('import { validateDocument } from "./document.js";', "")
  .replace("export async function matchVerifiedProfile", "async function matchVerifiedProfile")
  .replace("export async function uploadDocument", "async function uploadDocument");

function loadApi(fetchMock) {
  const context = {
    fetch: fetchMock,
    FormData: class {},
    XMLHttpRequest: class {},
    validateDocument() {},
  };
  context.globalThis = context;
  vm.runInNewContext(`${source}\nglobalThis.matchVerifiedProfile = matchVerifiedProfile;`, context);
  return context.matchVerifiedProfile;
}

test("sends only detected metadata to the local verified-profile match endpoint", async () => {
  let sent;
  const matchVerifiedProfile = loadApi(async (url, options) => {
    sent = { url, options };
    return { ok: true, json: async () => ({ matches: [] }) };
  });
  const inspection = {
    fields: [{ field_id: "field-1", label: "Full Name", id: "full-name" }],
    skipped: [{ control_type: "input", reason: "sensitive" }],
  };
  const result = await matchVerifiedProfile(inspection);
  assert.deepEqual(result.matches, []);
  assert.equal(sent.url, "http://127.0.0.1:8000/forms/match");
  assert.equal(sent.options.credentials, "omit");
  assert.equal(sent.options.cache, "no-store");
  assert.deepEqual(JSON.parse(sent.options.body), inspection);
});

test("reports backend matching errors and invalid responses", async () => {
  const failed = loadApi(async () => ({
    ok: false,
    json: async () => ({ detail: "Semantic matching model is unavailable." }),
  }));
  await assert.rejects(failed({ fields: [], skipped: [] }), /Semantic matching model is unavailable/);

  const invalid = loadApi(async () => ({ ok: true, json: async () => { throw new Error("bad json"); } }));
  await assert.rejects(invalid({ fields: [], skipped: [] }), /invalid response/);
});
