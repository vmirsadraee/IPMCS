import test from "node:test";
import assert from "node:assert/strict";
import { consumeAuthEntry, trustedGoogleAuthorizationUrl } from "../src/context/authEntry.js";

const proof = "a".repeat(43);
function consume(path) {
  const url = new URL(path, "https://officeapp.example.test");
  const history = { state: { index: 0 }, calls: [], replaceState(...args) { this.calls.push(args); } };
  return { entry: consumeAuthEntry(url, history), calls: history.calls };
}

test("registration proof is fragment-only and removed from history", () => {
  const result = consume("/register#token=" + proof);
  assert.deepEqual(result.entry, { mode: "complete", token: proof });
  assert.deepEqual(result.calls, [[{index: 0}, "", "/"]]);
});

test("missing, query, duplicate or malformed tokens are not accepted", () => {
  for (const url of ["/register", "/register?token=" + proof, "/register#token=x",
    "/register#token=" + proof + "&token=" + proof, "/register#token=" + proof + "&extra=x"]) {
    const result = consume(url);
    assert.deepEqual(result.entry, { mode: "register", message: "authProofInvalid" });
    assert.equal(result.calls[0][2], "/");
  }
});

test("Google callback never confers a session; result is scrubbed", () => {
  for (const [status, message] of [
    ["success", "authGoogleNoSession"], ["canceled", "authGoogleCanceled"],
    ["existing-account", "authGoogleExisting"], ["expired", "authAccessUnavailable"],
    ["unknown", "authGoogleFailed"], ["__proto__", "authGoogleFailed"],
  ]) {
    const result = consume("/#google=" + status);
    assert.deepEqual(result.entry, { mode: "login", message });
    assert.equal(result.calls[0][2], "/");
  }
});

test("normal deep links and unrelated fragments are untouched", () => {
  assert.deepEqual(consume("/projects/12?tab=wbs#cell"), { entry: null, calls: [] });
});

test("redirect restricted to Google's fixed HTTPS authorization endpoint", () => {
  const safe = "https://accounts.google.com/o/oauth2/v2/auth?state=synthetic";
  assert.equal(trustedGoogleAuthorizationUrl(safe), safe);
  for (const url of [
    "https://accounts.google.com.evil.test/o/oauth2/v2/auth",
    "http://accounts.google.com/o/oauth2/v2/auth",
    "https://accounts.google.com/other", "https://evil.test/",
    "https://u:p@accounts.google.com/o/oauth2/v2/auth", "javascript:alert(1)",
    "https://accounts.google.com:444/o/oauth2/v2/auth", safe + "#x", null,
  ]) assert.throws(() => trustedGoogleAuthorizationUrl(url));
});
