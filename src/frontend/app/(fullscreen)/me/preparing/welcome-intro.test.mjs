import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { renderToStaticMarkup } from "react-dom/server";
import ts from "typescript";

// Hồ sơ và lộ trình như `/me` + `/me/checklist` trả về; `phaseGroups` suy ra chặng từ đây.
const PROFILE = {
  full_name: "Nguyễn Văn Nam",
  position: "Điều dưỡng",
  department: "Khoa Nội",
  // Ngày 3 của hành trình -> đang ở chặng "Tuần đầu tiên".
  start_date: new Date(Date.now() - 2 * 86400000).toISOString().slice(0, 10),
};
const ITEMS = [
  { id: "1", title: "Khám sức khoẻ", phase: "preboarding", status: "done", overdue: false },
  { id: "2", title: "Gặp người hướng dẫn", phase: "week1", status: "pending", overdue: false },
  { id: "3", title: "Tổng kết thử việc", phase: "day90", status: "pending", overdue: false },
];

const require = createRequire(import.meta.url);
const state = [];
const effects = [];
let cursor = 0;
let cleanups = [];
let reduced = false;
let frameId = 0;
const frames = new Map();
const listeners = new Map();
const document = {
  hidden: false,
  addEventListener: (name, callback) => listeners.set(name, callback),
  removeEventListener: (name) => listeners.delete(name),
};
const hooks = {
  ...require("react"),
  useState(initial) {
    const index = cursor++;
    if (!(index in state)) state[index] = initial;
    return [state[index], (value) => { state[index] = value; }];
  },
  useRef(initial) {
    const index = cursor++;
    if (!(index in state)) state[index] = { current: initial };
    return state[index];
  },
  useEffect: (callback) => effects.push(callback),
  useCallback: (callback) => callback,
  useMemo: (callback) => callback(),
};
const Button = () => null;
const TextPlaceholder = () => null;
function loadComponent(path) {
  const source = ts.transpileModule(readFileSync(new URL(path, import.meta.url), "utf8"), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  const compiledModule = { exports: {} };
  new Function("require", "exports", "document", "requestAnimationFrame", "cancelAnimationFrame", source)(
    (name) => {
      if (name === "react") return hooks;
      if (name === "@/lib/employee") return { useMe: () => ({ profile: PROFILE, items: ITEMS }) };
      if (name === "@/lib/plan") return loadComponent("../../../../lib/plan.ts");
      if (name === "@/lib/welcome-photos") return loadComponent("../../../../lib/welcome-photos.ts");
      // lib/plan.ts gọi lib/dates.ts bằng đường dẫn tương đối của chính nó, không phải của test.
      if (name === "@/lib/dates" || name === "./dates.ts") return loadComponent("../../../../lib/dates.ts");
      if (name.endsWith("use-reduced-motion")) return { useReducedMotion: () => reduced };
      if (name === "@/components/ui/button") return { Button };
      if (name === "@/components/ui/text-animate") return { TextAnimate: TextPlaceholder };
      if (name === "@/components/layout/logo") return { Logo: () => null };
      if (name === "@/lib/utils") return { cn: (...classes) => classes.filter(Boolean).join(" ") };
      return require(name);
    }, compiledModule.exports, document,
    (callback) => { frames.set(++frameId, callback); return frameId; },
    (id) => frames.delete(id),
  );
  return compiledModule.exports;
}
const { WelcomeIntro } = loadComponent("./welcome-intro.tsx");
function render() {
  cleanups.forEach((cleanup) => cleanup?.());
  effects.length = 0;
  cursor = 0;
  const tree = WelcomeIntro();
  cleanups = effects.map((effect) => effect());
  return tree;
}
function find(tree, predicate) {
  if (!tree || typeof tree !== "object") return undefined;
  if (predicate(tree)) return tree;
  return [tree.props?.children].flat(Infinity).map((child) => find(child, predicate)).find(Boolean);
}
function button(tree, className) {
  return find(tree, (node) => (node.type === Button || node.type === "button") && node.props.className?.includes(className));
}
function advance(now) {
  const [id, callback] = frames.entries().next().value;
  frames.delete(id);
  callback(now);
}

let tree = render();
assert.equal(find(tree, (node) => node.type === TextPlaceholder).props.children, "Xin chào Nam!");
assert.equal(button(tree, "film-previous").props.disabled, true);
assert.equal(button(tree, "film-previous").props["aria-label"], "Cảnh trước");
assert.ok(button(find(tree, (node) => node.type === "main"), "film-previous"));
assert.ok(!button(find(tree, (node) => node.type === "footer"), "film-previous"));
assert.equal(button(tree, "film-next").props["aria-label"], "Cảnh tiếp theo");
assert.ok(button(find(tree, (node) => node.type === "main"), "film-next"));
assert.ok(!button(find(tree, (node) => node.type === "footer"), "film-next"));
assert.equal(button(tree, "film-pause"), undefined);
const backgrounds = find(tree, (node) => node.props?.className === "welcome-backdrop").props.children;
assert.equal(backgrounds.length, 5);
assert.equal(new Set(backgrounds.map((node) => node.props.style.backgroundImage)).size, 5);
assert.equal(backgrounds.filter((node) => node.props.className.endsWith(" active")).length, 1);
assert.ok(backgrounds[0].props.className.endsWith(" active"));
advance(0);
advance(1500);
assert.equal(state[1], 1500);
advance(2500);
assert.equal(state[1], 2500);
// Returning to a hidden tab must not skip the story.
document.hidden = true;
listeners.get("visibilitychange")();
advance(20000);
document.hidden = false;
listeners.get("visibilitychange")();
advance(40000);
assert.equal(state[1], 2500);
advance(43500);
assert.equal(state[0], 1);
for (const duration of [8000, 10000, 12000]) {
  tree = render();
  advance(0);
  advance(duration);
}
tree = render();
assert.equal(state[0], 4);
assert.ok(find(tree, (node) => node.props?.className === "welcome-backdrop").props.children[4].props.className.endsWith(" active"));
assert.equal(button(tree, "film-next"), undefined);
assert.equal(frames.size, 0);
assert.ok(tree.props.className.includes("welcome-film"));
assert.ok(find(tree, (node) => node.props?.className === "film-footer"));
assert.ok(!find(tree, (node) => node.props?.className === "fullscreen-plan"));
const stops = find(tree, (node) => node.type === "ol" && node.props["aria-label"] === "Lộ trình onboarding 90 ngày").props.children;
assert.equal(stops.length, 6);
assert.equal(find(tree, (node) => node.type === "h2").props.children, "Tuần đầu tiên");
find(stops[5], (node) => node.type === "button").props.onClick();
tree = render();
assert.equal(find(tree, (node) => node.type === "h2").props.children, "Sẵn sàng đồng hành");
assert.ok(find(tree, (node) => node.props?.href === "/me"));
const finalSceneButton = find(tree, (node) => node.props?.["aria-label"] === "Cảnh 5: Lộ trình của bạn");
assert.equal(find(finalSceneButton, (node) => node.props?.style?.transform)?.props.style.transform, "scaleX(1)");
button(tree, "film-previous").props.onClick();
tree = render();
assert.equal(state[0], 3);
assert.equal(state[1], 0);
button(tree, "film-previous").props.onClick();
tree = render();
assert.equal(state[0], 2);
tree.props.onKeyDown({ key: "ArrowLeft", preventDefault() {} });
tree = render();
assert.equal(state[0], 1);
button(tree, "film-next").props.onClick();
tree = render();
assert.equal(state[0], 2);
assert.equal(state[1], 0);
assert.equal(find(tree, (node) => node.type === TextPlaceholder).props.progress, 0);
button(tree, "film-skip").props.onClick();
render();
assert.equal(frames.size, 0);

state.length = 0;
reduced = true;
tree = render();
assert.equal(frames.size, 0);
assert.equal(button(tree, "film-pause"), undefined);
button(tree, "film-next").props.onClick();
render();
assert.equal(state[0], 1);
assert.equal(frames.size, 0);

const { TextAnimate } = loadComponent("../../../../components/ui/text-animate.tsx");
function markup(props) {
  state.length = 0;
  effects.length = 0;
  cursor = 0;
  return renderToStaticMarkup(TextAnimate({ children: "Xin chào Nam!\n90 ngày", ...props }));
}
for (const effect of ["typewriter", "scramble", "rise", "highlight", "wave", "flip", "shimmer"]) {
  for (const by of ["char", "word", "line"]) {
    const html = markup({ effect, by, progress: 0 });
    assert.ok(html.includes("Xin chào Nam!\n90 ngày"));
    assert.ok(html.includes('aria-hidden="true"'));
    assert.ok(!html.includes("rotateX") && !html.includes("translateY") && !html.includes("background-image"));
  }
}
reduced = false;
assert.ok(markup({ effect: "shimmer", progress: 0.5 }).includes("background-position:50.000%"));
assert.ok(markup({ effect: "flip", progress: 1 }).includes("rotateX(0.00deg)"));
assert.ok(markup({ effect: "rise", progress: 0 }).includes("translateY(110.00%)"));
assert.ok(markup({ effect: "rise", progress: 2 }).includes("translateY(0.00%)"));
assert.ok(markup({ effect: "highlight", autoPlay: false }).includes("opacity:1"));
assert.ok(!markup({ children: "", progress: 0 }).includes("NaN"));
console.log("Film checks passed: auto scenes, previous/next, keyboard, hidden tabs, reduced motion and all seven text effects.");
