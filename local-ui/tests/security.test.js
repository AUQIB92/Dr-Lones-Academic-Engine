import { test } from 'node:test';
import assert from 'node:assert/strict';
import path from 'node:path';
import { generateToken, isValidToken, resolveWithin, HttpError, isLoopbackAddress } from '../server/security.js';

test('token: generated tokens validate, wrong/empty tokens do not', () => {
  const t = generateToken();
  assert.equal(t.length, 64);
  assert.equal(isValidToken(t, t), true);
  assert.equal(isValidToken('wrong-token', t), false);
  assert.equal(isValidToken('', t), false);
  assert.equal(isValidToken(undefined, t), false);
  assert.notEqual(generateToken(), generateToken());
});

test('resolveWithin: paths inside the root resolve fine', () => {
  const root = '/repo';
  assert.equal(resolveWithin(root, 'Slides/CS502/01-intro.tex'), path.join(root, 'Slides/CS502/01-intro.tex'));
  assert.equal(resolveWithin(root, '/repo/Slides/CS502/01-intro.tex'), path.join(root, 'Slides/CS502/01-intro.tex'));
});

test('resolveWithin: traversal and absolute escapes are rejected with 403', () => {
  const root = '/repo';
  for (const bad of ['../secret.txt', 'Slides/../../etc/passwd', '..%2fsecret', '/etc/passwd', 'Slides/%2e%2e/%2e%2e/secret']) {
    assert.throws(() => resolveWithin(root, bad), (e) => e instanceof HttpError && e.status === 403, bad);
  }
  assert.throws(() => resolveWithin(root, ''), (e) => e.status === 400);
});

test('loopback check accepts only loopback addresses', () => {
  assert.equal(isLoopbackAddress('127.0.0.1'), true);
  assert.equal(isLoopbackAddress('::1'), true);
  assert.equal(isLoopbackAddress('192.168.1.10'), false);
  assert.equal(isLoopbackAddress('10.0.0.5'), false);
});
