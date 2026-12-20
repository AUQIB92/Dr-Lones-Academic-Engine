#!/usr/bin/env node
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { signCourseEntitlement } from '../../shared/course-entitlement.mjs';

function arg(name) {
  const i = process.argv.indexOf(`--${name}`);
  return i >= 0 ? process.argv[i + 1] : undefined;
}

const installationId = arg('installation-id');
const extraCourses = Number(arg('extra-courses') || 0);
const unlimitedCourses = process.argv.includes('--unlimited');
const days = arg('days') == null ? null : Number(arg('days'));
const keyFile = process.env.COURSE_LICENSE_PRIVATE_KEY_FILE;
if (!installationId || !/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(installationId)) throw new Error('Provide --installation-id <UUID> from the app settings.');
if (!keyFile) throw new Error('Set COURSE_LICENSE_PRIVATE_KEY_FILE to the private key file path.');
if (!Number.isSafeInteger(extraCourses) || extraCourses < 0 || extraCourses > 1000) throw new Error('--extra-courses must be an integer from 0 to 1000.');
if (unlimitedCourses === (extraCourses > 0)) throw new Error('Choose exactly one of --unlimited or --extra-courses <positive integer>.');
if (days != null && (!Number.isSafeInteger(days) || days < 1 || days > 3650)) throw new Error('--days must be an integer from 1 to 3650.');

const privateKey = crypto.createPrivateKey(fs.readFileSync(path.resolve(keyFile)));
if (privateKey.asymmetricKeyType !== 'ed25519') throw new Error('The private key must be Ed25519.');
const issuedAt = new Date();
const payload = {
  issuer: 'acadeng-course-entitlement',
  version: 1,
  licenseId: crypto.randomUUID(),
  installationId,
  issuedAt: issuedAt.toISOString(),
  expiresAt: days == null ? null : new Date(issuedAt.getTime() + days * 86400000).toISOString(),
  source: 'paid',
  extraCourses,
  unlimitedCourses,
};
const token = signCourseEntitlement(payload, privateKey);
console.log(`License ID: ${payload.licenseId}`);
console.log(`Installation: ${installationId}`);
console.log(`Entitlement: ${unlimitedCourses ? 'unlimited courses' : `${extraCourses} additional course(s)`}`);
console.log(`Expires: ${payload.expiresAt || 'never'}`);
console.log(`\n${token}`);
