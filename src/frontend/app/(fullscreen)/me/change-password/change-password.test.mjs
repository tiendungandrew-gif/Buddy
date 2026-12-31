import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import ts from "typescript";

const require = createRequire(import.meta.url);
const state = [];
let cursor = 0;

const react = {
  ...require("react"),
  useState(initial) {
    const index = cursor++;
    if (!(index in state)) state[index] = initial;
    return [
      state[index],
      (value) => {
        state[index] = typeof value === "function" ? value(state[index]) : value;
      },
    ];
  },
  useMemo(fn) {
    return fn();
  },
};

const source = ts.transpileModule(
  readFileSync(new URL("./page.tsx", import.meta.url), "utf8"),
  {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      jsx: ts.JsxEmit.ReactJSX,
      target: ts.ScriptTarget.ES2022,
    },
  }
).outputText;

const loadedModule = { exports: {} };
new Function("require", "exports", source)(
  (name) => {
    if (name === "react") return react;
    if (name === "@/components/layout/logo") return { Logo: () => null };
    if (name === "@/lib/employee") {
      return {
        changePassword: async () => ({ ok: true, message: "OK" }),
        logout: async () => {},
        useIdentity: () => ({
          data: {
            user_id: "u1",
            full_name: "Bác sĩ Nguyễn Văn A",
            role: "employee",
            title: "Bác sĩ Nội trú",
            department: "Khoa Nội",
          },
        }),
      };
    }
    if (name.endsWith(".css")) return {};
    return require(name);
  },
  loadedModule.exports
);

const ChangePasswordPage = loadedModule.exports.default;
cursor = 0;
const page = ChangePasswordPage();
assert.ok(page, "ChangePasswordPage rendered successfully");
console.log("ChangePasswordPage test passed: page rendered successfully");
