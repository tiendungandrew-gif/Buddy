import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import ts from "typescript";

const require = createRequire(import.meta.url);
const state = [];
const effects = [];
let cursor = 0;
let reducedMotion = false;
let tick;
const window = {
  setInterval(callback, delay) {
    assert.equal(delay, 6000);
    tick = callback;
    return 1;
  },
  clearInterval() { tick = undefined; },
};
const react = {
  ...require("react"),
  useState(initial) {
    const index = cursor++;
    if (!(index in state)) state[index] = initial;
    return [state[index], (value) => {
      state[index] = typeof value === "function" ? value(state[index]) : value;
    }];
  },
  useEffect: (callback) => effects.push(callback),
};
const source = ts.transpileModule(readFileSync(new URL("./page.tsx", import.meta.url), "utf8"), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, target: ts.ScriptTarget.ES2022 },
}).outputText;
const photos = ["one", "two", "three", "four", "five"];
const loadedModule = { exports: {} };
new Function("require", "exports", "window", source)((name) => {
  if (name === "react") return react;
  if (name === "next/link") return () => null;
  if (name === "@/components/layout/logo") return { Logo: () => null };
  if (name.endsWith("use-reduced-motion")) return { useReducedMotion: () => reducedMotion };
  if (name === "@/lib/employee") return { login: () => null };
  if (name === "@/lib/login-destination") return { destinationAfterLogin: () => "/me" };
  if (name === "@/lib/welcome-photos") return { welcomePhotos: photos };
  if (name.endsWith(".css")) return {};
  return require(name);
}, loadedModule.exports, window);

const LoginPage = loadedModule.exports.default;
let cleanup;
function render() {
  cleanup?.();
  cursor = 0;
  effects.length = 0;
  const page = LoginPage();
  cleanup = effects[0]?.();
  return page.props.children[0].props.children;
}

let images = render();
assert.equal(images.length, photos.length);
assert.equal(images.filter((image) => image.props.className.endsWith(" active")).length, 1);
assert.ok(images[0].props.className.endsWith(" active"));
for (let index = 1; index <= photos.length; index++) {
  tick();
  images = render();
  assert.ok(images[index % photos.length].props.className.endsWith(" active"));
}
reducedMotion = true;
render();
assert.equal(tick, undefined);
console.log("Login background checks passed: five photos, automatic rotation, wraparound and reduced motion.");
