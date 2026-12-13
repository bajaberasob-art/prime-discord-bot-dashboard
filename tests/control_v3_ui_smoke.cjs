// Minimal DOM harness for the actual workspace functions. Real browser testing remains separate.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const source = fs.readFileSync(path.join(__dirname, "../dashboard/app.js"), "utf8");
const fragment = (start, end) => {
  const a = source.indexOf(start);
  const b = source.indexOf(end, a + start.length);
  assert.ok(a >= 0 && b > a, "source fragment not found");
  return source.slice(a, b);
};
const sections = fragment("  const pc3SectionSelection = new Map();", "  function settingsView()");
const notices = fragment("  const workspaceNotices = new Map();", "  function openWorkspaceNotices()");
function el(tag, props = {}, ...children) {
  const n = {
    tag, props: {...props}, children: children.flat(), dataset: {}, hidden: !!props.hidden,
    classList: { toggle(k, v) { n[k] = v; } },
    setAttribute(k, v) { n.props[k] = v; },
    querySelectorAll(selector) {
      const m = selector.match(/data-([\w-]+)/);
      return m ? n.children.filter(c => c?.props && Object.hasOwn(c.props, "data-" + m[1])) : [];
    },
  };
  for (const [k, v] of Object.entries(props)) {
    if (k.startsWith("data-")) n.dataset[k.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase())] = v;
  }
  n.append = (...items) => n.children.push(...items);
  return n;
}
const state = {guild: {id: "A"}};
const run = new Function("state", "el", "document", sections + notices +
  "return {workspaceSections,currentNotices,recordWorkspaceNotice};");
const api = run(state, el, {querySelectorAll: () => []});
const form = {value: "unsaved"};
const [tabs, panels] = api.workspaceSections("settings", [
  ["general", "عام", form], ["security", "الحماية", {value: "security"}],
]).children;
assert.equal(panels.children[0].hidden, false);
assert.equal(panels.children[1].hidden, true);
tabs.children[1].props.onClick();
assert.equal(panels.children[0].hidden, true);
assert.equal(panels.children[1].hidden, false);
tabs.children[0].props.onClick();
assert.equal(panels.children[0].children[0], form);
assert.equal(form.value, "unsaved");
api.recordWorkspaceNotice("one", "success");
api.recordWorkspaceNotice("one", "success");
assert.equal(api.currentNotices().length, 1);
state.guild.id = "B";
assert.equal(api.currentNotices().length, 0);
api.recordWorkspaceNotice("two", "error");
state.guild.id = "A";
assert.equal(api.currentNotices()[0].text, "one");
for (let i = 0; i < 45; i++) api.recordWorkspaceNotice("message " + i, "info");
assert.equal(api.currentNotices().length, 40);
console.log("PASS: tabs, form preservation, notification deduplication and guild isolation");
