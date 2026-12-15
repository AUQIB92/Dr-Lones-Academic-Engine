/**
 * AES-256-GCM encryption for stored secrets (LLM API keys saved per
 * instructor profile). The key is derived from the app auth secret, so
 * ciphertexts never leave the machine in plaintext and survive restarts.
 * Format: v1.<iv>.<tag>.<ciphertext> (base64url parts). Decrypt returns
 * null on any tamper/format error — never throws into the request path.
 */
import crypto from 'node:crypto';

function deriveKey(secret) {
  return crypto.createHash('sha256').update(String(secret || '')).digest();
}

export function encryptSecret(plaintext, secret) {
  const iv = crypto.randomBytes(12);
  const cipher = crypto.createCipheriv('aes-256-gcm', deriveKey(secret), iv);
  const data = Buffer.concat([cipher.update(String(plaintext), 'utf8'), cipher.final()]);
  const tag = cipher.getAuthTag();
  return ['v1', iv.toString('base64url'), tag.toString('base64url'), data.toString('base64url')].join('.');
}

export function decryptSecret(encoded, secret) {
  try {
    const [version, ivB64, tagB64, dataB64] = String(encoded || '').split('.');
    if (version !== 'v1' || !ivB64 || !tagB64 || !dataB64) return null;
    const decipher = crypto.createDecipheriv('aes-256-gcm', deriveKey(secret), Buffer.from(ivB64, 'base64url'));
    decipher.setAuthTag(Buffer.from(tagB64, 'base64url'));
    const plain = Buffer.concat([decipher.update(Buffer.from(dataB64, 'base64url')), decipher.final()]);
    return plain.toString('utf8');
  } catch {
    return null;
  }
}

/** Last-4 hint shown in the UI; never reveals more than 4 chars of a key. */
export function keyHint(apiKey) {
  const k = String(apiKey || '').trim();
  return k.length > 4 ? `…${k.slice(-4)}` : '…';
}
