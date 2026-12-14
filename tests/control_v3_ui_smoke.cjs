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

const liveSource = fragment("  function refreshLiveActionPanels() {", "  function operationsView(view)");
const mockNodes = {
  ".overview-stream-card": { replacements: 0, replaceWith() { this.replacements++; } },
  ".pc3-operations-activity": { replacements: 0, replaceWith() { this.replacements++; } },
};
const live = new Function("state", "$", "overviewActivityStream", "operationsActivityList",
  liveSource + "return refreshLiveActionPanels;")(state, key => mockNodes[key], () => ({}), () => ({}));
state.activeView = "broadcast";
live();
assert.equal(mockNodes[".overview-stream-card"].replacements, 0);
assert.equal(mockNodes[".pc3-operations-activity"].replacements, 0);
state.activeView = "overview";
live();
assert.equal(mockNodes[".overview-stream-card"].replacements, 1);
state.activeView = "moderation";
live();
assert.equal(mockNodes[".pc3-operations-activity"].replacements, 1);
assert.ok(source.includes('workspaceSections("clan",'));
assert.ok(source.includes('workspaceSections("broadcast",'));
assert.ok(source.includes('pc3SectionSelection.set(String(state.guild?.id || "") + ":broadcast", "editor")'));
console.log("PASS: read-only live updates, independent clan and broadcast workspaces");

const storage = new Map();
state.session = {user_id:"user-a"};
const preferences = new Function("state","localStorage", fragment("  const pc3LayoutDefaults", "  function pc3SyncBrand") + "return {pc3Layout,pc3LayoutKey,pc3ReadBrand,pc3BrandKey};")(state,{getItem:k=>storage.get(k)});
assert.equal(preferences.pc3Layout().order.length,7);
storage.set(preferences.pc3LayoutKey(),JSON.stringify({order:["channels","channels","invalid"],hidden:["kpis","invalid"]}));
assert.equal(preferences.pc3Layout().order[0],"channels");
assert.equal(preferences.pc3Layout().order.length,7);
assert.deepEqual(preferences.pc3Layout().hidden,["kpis"]);
storage.set(preferences.pc3BrandKey(),JSON.stringify({name:"CUSTOM",logo:"data:image/png;base64,AAAA"}));
assert.equal(preferences.pc3ReadBrand().name,"CUSTOM");
assert.equal(preferences.pc3ReadBrand().logo,"data:image/png;base64,AAAA");
state.guild.id="B";
assert.equal(preferences.pc3ReadBrand().name,"");
state.guild.id="A";
state.session.user_id="user-b";
assert.equal(preferences.pc3ReadBrand().name,"");
storage.set(preferences.pc3BrandKey(),JSON.stringify({name:"Test",logo:"https://example.com/tracker.png"}));
assert.equal(preferences.pc3ReadBrand().logo,"");
console.log("PASS: personal layout and logo validation, guild and account isolation");

const measureDock = new Function(fragment("  function pc3MeasureSaveDock", "  function pc3ObserveSaveDock") + "return pc3MeasureSaveDock;")();
const sizes = new Map();
const style = {setProperty: (k,v) => sizes.set(k,v), removeProperty: k => sizes.delete(k)};
let navHeight = 73.2, dockHeight = 96.1;
const nav = {getBoundingClientRect: () => ({height: navHeight})};
const dock = {getBoundingClientRect: () => ({height: dockHeight})};
measureDock(nav, dock, style);
assert.equal(sizes.get("--pc3-mobile-nav-height"), "74px");
assert.equal(sizes.get("--pc3-save-dock-height"), "97px");
navHeight = 102; dockHeight = 126;
measureDock(nav, dock, style);
assert.equal(sizes.get("--pc3-mobile-nav-height"), "102px");
assert.equal(sizes.get("--pc3-save-dock-height"), "126px");
navHeight = 0;
measureDock(nav, dock, style);
assert.equal(sizes.has("--pc3-mobile-nav-height"), false);
assert.ok(source.includes('pc3ObserveSaveDock(d);'));
console.log("PASS: responsive save dock dimensions, rotation and text scaling measurements");

const navPrefsSource = fragment("  const pc31DefaultQuick", "  function pc31RecentViews");
const navValues = {overview:{},tickets:{},commands:{},security:{},gaming:{}};
const navStorage = new Map();
const prefs = new Function("viewLabels","localStorage","pc3LayoutKey",navPrefsSource+"return {pc31ReadViews,pc31QuickViews,pc31NavKey};")(navValues,{getItem:k=>navStorage.get(k)},()=>"account:guild");
assert.deepEqual(prefs.pc31QuickViews(),["overview","tickets","commands"]);
navStorage.set(prefs.pc31NavKey("quick"),JSON.stringify(["gaming","gaming","invalid","security"]));
assert.deepEqual(prefs.pc31QuickViews(),["gaming","security","overview"]);
navStorage.set(prefs.pc31NavKey("quick"),"bad");
assert.deepEqual(prefs.pc31QuickViews(),["overview","tickets","commands"]);
assert.ok(source.includes('workspaceSections("security",'));
assert.ok(source.includes('workspaceSections("appearance",'));
assert.ok(source.includes('pc3ObserveSaveDock(dock)'));
console.log("PASS: configurable mobile shortcuts, invalid preferences, focused security and appearance workspaces");

const pendingAfterSave=new Function(fragment("  function pc31PendingAfterSave","  async function saveAll")+"return pc31PendingAfterSave;")();
const equal=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
assert.deepEqual(pendingAfterSave(["prefix","welcome","theme"],{prefix:"?",welcome:"new",theme:{x:1}},{prefix:"?",welcome:"old",theme:{x:1}},equal),{welcome:"new"});
assert.deepEqual(pendingAfterSave(["prefix","welcome"],{prefix:"!",welcome:"new"},{prefix:"?",welcome:"new"},equal),{prefix:"!"});
console.log("PASS: preserve unrelated drafts and changes made while saving");
