const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const Module = require('node:module');

const load = Module._load;
let bridge;
try {
  Module._load = (id, ...args) => id === 'obsidian' ? { Plugin: class {} } : load(id, ...args);
  bridge = require('../deploy/obsidian-bridge/main.js')._test;
} finally { Module._load = load; }

const { attachExplorer, deliveryPrefix, managedFolder, orderedItems, cardDate, legacyDate } = bridge;
const folder = (name, parent) => ({ name, path: parent ? parent.path + '/' + name : name, parent, children: [] });

test('only marked delivery folders are managed, including nested Vaults', t => {
  const basePath = fs.mkdtempSync(path.join(os.tmpdir(), 'lr-test-'));
  t.after(() => fs.rmSync(basePath, { recursive: true }));
  const vault = { adapter: { basePath } };
  assert.equal(deliveryPrefix(vault), null);
  const root = path.join(basePath, 'Literature-Radar/System/delivery');
  fs.mkdirSync(root, { recursive: true });
  fs.writeFileSync(path.join(root, 'namespace.json'), JSON.stringify({ namespace: 'Literature-Radar', schema_version: 2 }));
  const prefix = deliveryPrefix(vault);
  assert.equal(prefix, 'Literature-Radar/');
  assert.ok(managedFolder(folder('Literature-Radar/Weekly'), prefix));
  assert.ok(!managedFolder(folder('Weekly'), prefix));
  assert.ok(!managedFolder(folder('WeeklyNotes'), ''));
  assert.ok(!managedFolder(folder('System'), ''));
  assert.ok(managedFolder(folder('Bootstrap/demo/HIGH'), ''));
  assert.ok(managedFolder(folder('Inbox/Literature'), ''));
});

test('date folders precede legacy folders and ties retain native order', () => {
  const input = ['demo', '2025-02-29', '2025-12-09', '2026-01-01', '2025-12-30'];
  const items = input.map(name => ({ file: folder(name) }));
  assert.deepEqual(orderedItems(items).map(x => x.file.name),
    ['2026-01-01', '2025-12-30', '2025-12-09', 'demo', '2025-02-29']);
  assert.deepEqual(items.map(x => x.file.name), input);
});

test('legacy dates come from the managed block only', () => {
  const date = legacyDate('<!-- AUTO-GENERATED:BEGIN -->\n- 发表时间：2024-03-01\n<!-- AUTO-GENERATED:END -->\n- 发表时间：2026-01-01');
  assert.equal(date, '2024-03-01');
  assert.equal(legacyDate('- 发表时间：2025-11-11'), '');
  const meta = { type: 'literature-review-card', delivery_date: '2026-01-01' };
  assert.equal(cardDate(meta, date), date);
  assert.equal(cardDate(meta), '2026-01-01');
  assert.equal(cardDate({ ...meta, publication_date: '2023-12-01' }, date), '2023-12-01');
  assert.equal(cardDate({}), '');
});

class Element {
  constructor() { this.children = []; this.events = {}; this.ownerDocument = { createElement: () => new Element() }; }
  appendChild(el) { this.children.push(el); el.parentElement = this; }
  addEventListener(name, cb) { this.events[name] = cb; }
  setAttribute() {}
  remove() { this.parentElement.children = this.parentElement.children.filter(x => x !== this); }
}

test('Folder Limit gets full date order, independent toggles, search and reveal', () => {
  const weekly = folder('Weekly');
  weekly.children = Array.from({ length: 9 }, (_, i) => folder('2025-01-0' + (i + 1), weekly));
  const first = weekly.children[0];
  first.children = Array.from({ length: 17 }, (_, i) => ({ parent: first, date: String(i + 10) }));
  const entry = () => ({ selfEl: new Element() });
  const view = {
    fileItems: { Weekly: entry(), [first.path]: entry() },
    tree: { setSearchFilter(value) { view.searchQuery = value; } },
    getSortedFolderItems(f) { return f.children.map(file => ({ file })); },
    requestSort() { this.sort(); },
    sort() { this.top = this.getSortedFolderItems(weekly); this.rows = this.getSortedFolderItems(first); },
    revealInFolder(file) { assert.ok(this.rows.some(x => x.file === file)); }
  };
  const original = view.getSortedFolderItems;
  const plugin = {
    folderStates: {}, settings: { limit: 8 }, triggerSort: () => view.sort(),
    limitSortedItems(folder, items) {
      assert.equal(items.length, folder.children.length);
      return this.folderStates[folder.path] ? items : items.slice(0, this.settings.limit);
    }
  };
  let provider = plugin;
  const dispose = attachExplorer(view, f => f.date, '', () => provider);
  const bar = view.fileItems.Weekly.selfEl.children[0];
  assert.equal(view.top[0].file.name, '2025-01-09');
  assert.equal(view.top.length, 8);
  bar.events.click();
  assert.equal(view.top.length, 9);
  assert.equal(view.rows.length, 8);
  assert.equal(view.rows[0].file.date, '26');
  view.tree.setSearchFilter('match');
  assert.equal(view.top.length, 9);
  assert.equal(view.rows.length, 17);
  assert.ok(bar.hidden);
  view.tree.setSearchFilter(null);
  assert.equal(view.top.length, 9);
  bar.events.click();
  assert.equal(view.top.length, 8);
  view.revealInFolder(first.children[0]);
  assert.equal(view.top.length, 9);
  assert.equal(view.rows.length, 17);
  view.fileItems[first.path].selfEl.children[0].events.click();
  assert.equal(view.rows.length, 8);
  plugin.settings.limit = 7;
  view.sort();
  assert.equal(view.rows.length, 7);
  assert.equal(view.top.length, 9);
  plugin.settings.limit = 8;
  first.children.splice(0, 9);
  view.sort();
  assert.equal(view.rows.length, 8);
  assert.equal(view.fileItems[first.path].selfEl.children.length, 0);
  provider = null;
  view.sort();
  assert.equal(view.top.length, 9);
  assert.equal(view.top[0].file.name, '2025-01-09');
  assert.equal(view.fileItems.Weekly.selfEl.children.length, 0);
  dispose();
  assert.equal(view.getSortedFolderItems, original);
  assert.equal(view.fileItems.Weekly.selfEl.children.length, 0);
  assert.equal(view.rows.length, 8);
  assert.equal(attachExplorer({}, () => '', '', () => plugin), null);
});

test('Topic pointers only resolve a matching Weekly card and never act as cards', async () => {
  const file = { path: 'Topics/demo/HIGH/Example.lrref', extension: 'lrref' };
  const target = { path: 'Weekly/2026-09-15/demo/HIGH/Example.md' };
  const ref = { format: 'literature-radar/1', paper_id: 'demo-id', target: target.path };
  const vault = {
    cachedRead: async row => row === file ? JSON.stringify(ref) :
      '---\ntype: literature-review-card\npaper_id: demo-id\ntopic_id: demo\ncurrent_attention: HIGH\n---\n',
    getAbstractFileByPath: () => target
  };
  assert.equal(bridge.reviewPath(file.path), null);
  assert.ok(managedFolder(folder('Topics/demo/HIGH'), ''));
  assert.ok(!managedFolder(folder('TopicsArchive/demo'), ''));
  assert.equal(await bridge.topicTarget(vault, file, ''), target);
  ref.paper_id = 'other';
  assert.equal(await bridge.topicTarget(vault, file, ''), null);
  ref.paper_id = 'demo-id';
  for (const invalid of ['Weekly/other/HIGH/Example.md', 'Bootstrap/demo/HIGH/Example.md', '../Example.md']) {
    target.path = ref.target = invalid;
    assert.equal(await bridge.topicTarget(vault, file, ''), null);
  }
});
