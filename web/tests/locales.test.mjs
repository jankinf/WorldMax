import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {join, dirname} from 'node:path';
import {fileURLToPath} from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const zh = JSON.parse(readFileSync(join(root, 'src/locales/zh-CN.json'), 'utf8'));
const en = JSON.parse(readFileSync(join(root, 'src/locales/en.json'), 'utf8'));
const keysSource = readFileSync(join(root, 'src/locales/keys.ts'), 'utf8');

function flatten(object, prefix = '') {
  const entries = [];
  for (const [key, value] of Object.entries(object)) {
    const path = prefix ? `${prefix}.${key}` : key;
    if (value && typeof value === 'object') entries.push(...flatten(value, path));
    else entries.push([path, value]);
  }
  return entries;
}

const isPlural = (key) => /_(one|other)$/.test(key);
const base = (key) => key.replace(/_(one|other)$/, '');

test('zh-CN and en carry the same base translation keys', () => {
  const zhBase = new Set(flatten(zh.translation).map(([key]) => key).filter((key) => !isPlural(key)));
  const enBase = new Set(flatten(en.translation).map(([key]) => key).filter((key) => !isPlural(key)));
  assert.deepEqual([...zhBase].sort(), [...enBase].sort());
});

test('plural variants only exist with their base key', () => {
  for (const [locale, resources] of [['zh-CN', zh], ['en', en]]) {
    const keys = new Set(flatten(resources.translation).map(([key]) => key));
    for (const key of keys) {
      if (!isPlural(key)) continue;
      assert.ok(keys.has(base(key)), `${locale}: ${key} has no base key`);
      if (/_one$/.test(key)) assert.ok(keys.has(`${base(key)}_other`), `${locale}: ${key} has no _other`);
    }
  }
});

test('no empty or single-brace messages (i18next v27 needs {{name}})', () => {
  for (const [locale, resources] of [['zh-CN', zh], ['en', en]]) {
    for (const [key, value] of [...flatten(resources.translation), ...flatten(resources.catalog)]) {
      assert.equal(typeof value, 'string', `${locale}: ${key} is not a string`);
      assert.ok(value.trim(), `${locale}: ${key} is empty`);
      const stray = value.replace(/\{\{\w+\}\}/g, '').match(/\{\w+\}/);
      assert.ok(!stray, `${locale}: ${key} uses single-brace placeholder ${stray}`);
    }
  }
});

test('catalog keys are backend source text without dots', () => {
  for (const key of Object.keys(en.catalog)) {
    assert.ok(!key.includes('.'), `catalog key contains a dot: ${key}`);
  }
  for (const key of Object.keys(zh.catalog)) {
    assert.ok(key in en.catalog, `zh-CN catalog key missing in en: ${key}`);
  }
});

test('both locales interpolate the same placeholders for every shared key', () => {
  const placeholders = (text) => [...new Set([...text.matchAll(/\{\{\s*(\w+)\s*\}\}/g)].map((match) => match[1]))].sort();
  for (const namespace of ['translation', 'catalog']) {
    const zhKeys = new Map(flatten(zh[namespace] || {}));
    const enKeys = new Map(flatten(en[namespace] || {}));
    for (const [key, value] of zhKeys) {
      if (!enKeys.has(key)) continue;
      assert.deepEqual(placeholders(value), placeholders(enKeys.get(key)), `${namespace}.${key}`);
    }
  }
});

test('keys.ts matches the translation resources', () => {
  const declared = new Set([...keysSource.matchAll(/'([^']+)'/g)].map((match) => match[1]));
  const resources = new Set(flatten(zh.translation).map(([key]) => key).filter((key) => !isPlural(key)));
  assert.deepEqual([...declared].sort(), [...resources].sort());
});