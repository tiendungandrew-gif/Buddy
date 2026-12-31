import assert from "node:assert/strict";
import { destinationAfterLogin } from "./login-destination.ts";

assert.equal(destinationAfterLogin({ role: "employee", wanted: "", firstLogin: true }), "/me/preparing");
assert.equal(destinationAfterLogin({ role: "employee", wanted: "/me/checklist", firstLogin: true }), "/me/preparing");
assert.equal(destinationAfterLogin({ role: "employee", wanted: "", firstLogin: false }), "/me");
assert.equal(destinationAfterLogin({ role: "employee", wanted: "/me/checklist", firstLogin: false }), "/me/checklist");
assert.equal(destinationAfterLogin({ role: "employee", wanted: "https://example.com", firstLogin: false }), "/me");
assert.equal(destinationAfterLogin({ role: "hr", wanted: "", firstLogin: true }), "/hr");
assert.equal(destinationAfterLogin({ role: "approver", wanted: "", firstLogin: true }), "/approver/credentials");
assert.equal(destinationAfterLogin({ role: "approver", wanted: "/approver/reviews", firstLogin: false }), "/approver/reviews");
assert.equal(destinationAfterLogin({ role: "employee", wanted: "", firstLogin: true, mustChangePassword: true }), "/me/change-password");
assert.equal(destinationAfterLogin({ role: "employee", wanted: "/me/checklist", firstLogin: false, mustChangePassword: true }), "/me/change-password");
assert.equal(destinationAfterLogin({ role: "employee", wanted: "/me/preparing", firstLogin: true, mustChangePassword: true }), "/me/change-password");
