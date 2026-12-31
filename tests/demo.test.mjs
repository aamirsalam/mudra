// Demo data belongs to the TEST build only. Run: node --test tests/demo.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { cpSync, existsSync, mkdtempSync, readFileSync, readdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { demoData } from '../demo/demo-data.js';
import { sanitizeBackup } from '../public/backup.js';

const ROOT = fileURLToPath(new URL('..', import.meta.url));
const copy = () => {
  const d = mkdtempSync(join(tmpdir(), 'mudra-build-'));
  for (const x of ['public', 'env', 'tools', 'demo']) cpSync(join(ROOT, x), join(d, x), { recursive: true });
  return d;
};
const build = (d, target) => spawnSync('bash', [join(d, 'tools/build.sh'), target, 'abc1234'], { encoding: 'utf8' });
const allText = d => readdirSync(join(d, 'public')).map(f => readFileSync(join(d, 'public', f), 'utf8')).join('\n');

test('PROD build has no demo data', () => {
  const d = copy(), r = build(d, 'prod');
  assert.equal(r.status, 0, r.stderr);
  assert.ok(!existsSync(join(d, 'public/demo-data.js')));
  const text = allText(d);
  for (const s of demoData('2026-12-31').students) if (s.name.includes(' ')) assert.ok(!text.includes(s.name), s.name);
  assert.match(readFileSync(join(d, 'public/config.js'), 'utf8'), /projectId: 'mudra-academy'/);
});

test('TEST build has it', () => {
  const d = copy(), r = build(d, 'test');
  assert.equal(r.status, 0, r.stderr);
  assert.ok(existsSync(join(d, 'public/demo-data.js')));
  assert.match(readFileSync(join(d, 'public/app.js'), 'utf8'), /demo-data\.js\?v=abc1234/);
});

test('PROD build stops if demo data was put in public/, under any name', () => {
  for (const name of ['demo-data.js', 'renamed.js']) {
    const d = copy();
    cpSync(join(d, 'demo/demo-data.js'), join(d, 'public', name));
    assert.notEqual(build(d, 'prod').status, 0, name);
  }
});

test('a TEST build pointed at the live project stops', () => {
  const d = copy();
  writeFileSync(join(d, 'env/test.js'), readFileSync(join(d, 'env/prod.js'), 'utf8'));
  assert.notEqual(build(d, 'test').status, 0);
  assert.ok(!existsSync(join(d, 'public/demo-data.js')));
});

test('demo data is valid on any day, and marked as demo', () => {
  for (const today of ['2026-12-31', '2027-01-01', '2027-02-28', '2027-03-15', '2028-02-29']) {
    const d = demoData(today), out = sanitizeBackup(d, { defaultFee: 1000, dueDay: 15 });
    assert.equal(out.payments.length, d.payments.length, today);
    assert.deepEqual(out.attendance, d.attendance, today);
    for (const x of [...d.batches, ...d.students, ...d.payments]) assert.match(x.id, /^demo-/);
    for (const s of d.students) { assert.match(s.phone, /^(1\d{9})?$/); assert.ok(s.joined <= today, `${today} ${s.name}`); }
    for (const p of d.payments) assert.ok(p.date <= today, `${today} ${p.date}`);
    for (const k of [...Object.keys(d.attendance), ...Object.keys(d.off)]) assert.ok(k.slice(0, 10) <= today);
    assert.equal(new Set(d.payments.map(p => p.studentId + p.month)).size, d.payments.length, 'one payment per month');
  }
});
