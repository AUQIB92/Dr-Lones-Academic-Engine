import fs from 'node:fs/promises';
import path from 'node:path';
import crypto from 'node:crypto';
// @ts-ignore plain-.mjs helper shared with workers/tests
import { signS3Request } from './s3sign.mjs';

/**
 * Object-storage abstraction.
 * Default (local-first): files under STUDIO_DATA_DIR (default web/.data/files).
 * Scale-out: set S3_BUCKET + S3_ACCESS_KEY_ID/S3_SECRET_ACCESS_KEY (+region/
 * endpoint for MinIO/R2) and objects go to S3-compatible storage instead —
 * the rest of the app never changes.
 */
export type StorageKind = 'local' | 's3';

function s3Config() {
  const bucket = process.env.S3_BUCKET;
  if (!bucket) return null;
  return {
    bucket,
    region: process.env.S3_REGION || 'us-east-1',
    endpoint: (process.env.S3_ENDPOINT || `https://s3.${process.env.S3_REGION || 'us-east-1'}.amazonaws.com`).replace(/\/$/, ''),
    accessKeyId: process.env.S3_ACCESS_KEY_ID || '',
    secretAccessKey: process.env.S3_SECRET_ACCESS_KEY || '',
  };
}

export function storageKind(): StorageKind {
  return s3Config() ? 's3' : 'local';
}

function localRoot() {
  return path.join(process.env.STUDIO_DATA_DIR || path.join(process.cwd(), '.data'), 'files');
}

function safeKey(key: string) {
  const cleaned = key.replace(/\\/g, '/').replace(/^\//, '');
  if (cleaned.split('/').includes('..')) throw new Error('invalid storage key');
  return cleaned;
}

export function makeStorageKey(workspaceSlug: string, courseId: string, filename: string) {
  const safe = path.basename(filename).replace(/[^\w.\-]+/g, '_').slice(0, 80) || 'file';
  return `${workspaceSlug}/${courseId}/${crypto.randomUUID()}-${safe}`;
}

export async function putObject(key: string, data: Buffer): Promise<{ kind: StorageKind; sizeBytes: number }> {
  const k = safeKey(key);
  const cfg = s3Config();
  if (cfg) {
    const host = new URL(cfg.endpoint).host;
    const signed = signS3Request({
      method: 'PUT', path: `/${cfg.bucket}/${k}`, region: cfg.region,
      accessKeyId: cfg.accessKeyId, secretAccessKey: cfg.secretAccessKey,
      payload: Buffer.from(data), headers: { host }, date: new Date(),
    });
    const headers: Record<string, string> = { 'content-type': 'application/octet-stream' };
    for (const [h, v] of Object.entries(signed.headers)) if (h !== 'host') headers[h] = String(v);
    const bodyBuf = data.buffer.slice(data.byteOffset, data.byteOffset + data.byteLength) as ArrayBuffer;
    const res = await fetch(`${cfg.endpoint}/${cfg.bucket}/${k}`, { method: 'PUT', headers, body: bodyBuf });
    if (!res.ok) throw new Error(`S3 PUT failed: ${res.status} ${await res.text().then((t) => t.slice(0, 200))}`);
    return { kind: 's3', sizeBytes: data.length };
  }
  const dest = path.join(localRoot(), k);
  await fs.mkdir(path.dirname(dest), { recursive: true });
  await fs.writeFile(dest, data);
  return { kind: 'local', sizeBytes: data.length };
}

export async function getObject(key: string, kind: StorageKind): Promise<Buffer> {
  const k = safeKey(key);
  const cfg = s3Config();
  if (kind === 's3' && cfg) {
    const host = new URL(cfg.endpoint).host;
    const signed = signS3Request({
      method: 'GET', path: `/${cfg.bucket}/${k}`, region: cfg.region,
      accessKeyId: cfg.accessKeyId, secretAccessKey: cfg.secretAccessKey,
      payload: Buffer.alloc(0), headers: { host }, date: new Date(),
    });
    const headers: Record<string, string> = {};
    for (const [h, v] of Object.entries(signed.headers)) if (h !== 'host') headers[h] = String(v);
    const res = await fetch(`${cfg.endpoint}/${cfg.bucket}/${k}`, { headers });
    if (!res.ok) throw new Error(`S3 GET failed: ${res.status}`);
    return Buffer.from(await res.arrayBuffer());
  }
  return fs.readFile(path.join(localRoot(), k));
}

export async function deleteObject(key: string, kind: StorageKind): Promise<void> {
  const k = safeKey(key);
  const cfg = s3Config();
  if (kind === 's3' && cfg) {
    const host = new URL(cfg.endpoint).host;
    const signed = signS3Request({
      method: 'DELETE', path: `/${cfg.bucket}/${k}`, region: cfg.region,
      accessKeyId: cfg.accessKeyId, secretAccessKey: cfg.secretAccessKey,
      payload: Buffer.alloc(0), headers: { host }, date: new Date(),
    });
    const headers: Record<string, string> = {};
    for (const [h, v] of Object.entries(signed.headers)) if (h !== 'host') headers[h] = String(v);
    await fetch(`${cfg.endpoint}/${cfg.bucket}/${k}`, { method: 'DELETE', headers }).catch(() => {});
    return;
  }
  await fs.rm(path.join(localRoot(), k), { force: true });
}
