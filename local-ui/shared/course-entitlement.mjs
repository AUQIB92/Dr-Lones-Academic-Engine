import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';

export const COURSE_LICENSE_PUBLIC_KEY = `-----BEGIN PUBLIC KEY-----\nMCowBQYDK2VwAyEAuErZxzQTC/pItxF8f4sayIZWiA7C1VgrjX2QwVGgiSw=\n-----END PUBLIC KEY-----\n`;
const ISSUER = 'acadeng-course-entitlement';
const VERSION = 1;
const LICENSE_FILE = path.join('.studio', 'license.json');
const INSTALLATION_FILE = path.join('.studio', 'installation-id');
const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

function publicKeyFrom(options = {}) {
  return options.publicKey || process.env.COURSE_LICENSE_PUBLIC_KEY || COURSE_LICENSE_PUBLIC_KEY;
}

export function getCourseInstallationId(workspaceRoot) {
  const dir = path.join(workspaceRoot, '.studio');
  const file = path.join(workspaceRoot, INSTALLATION_FILE);
  fs.mkdirSync(dir, { recursive: true, mode: 0o700 });
  try {
    const current = fs.readFileSync(file, 'utf8').trim();
    if (UUID_RE.test(current)) return current;
  } catch { /* create below */ }
  const id = crypto.randomUUID();
  try {
    fs.writeFileSync(file, `${id}\n`, { mode: 0o600, flag: 'wx' });
    return id;
  } catch (e) {
    if (e?.code !== 'EEXIST') throw e;
    const existing = fs.readFileSync(file, 'utf8').trim();
    if (UUID_RE.test(existing)) return existing;
    throw new Error('The local installation ID is invalid. Contact AcadEng support.');
  }
}

export function signCourseEntitlement(payload, privateKey) {
  const encoded = Buffer.from(JSON.stringify(payload)).toString('base64url');
  const signature = crypto.sign(null, Buffer.from(encoded), privateKey).toString('base64url');
  return `AE1.${encoded}.${signature}`;
}

export function verifyCourseEntitlement(token, installationId, options = {}) {
  try {
    const parts = String(token || '').trim().split('.');
    if (parts.length !== 3 || parts[0] !== 'AE1' || String(token).length > 8192) return null;
    const [, encoded, sig] = parts;
    const payload = JSON.parse(Buffer.from(encoded, 'base64url').toString('utf8'));
    const key = crypto.createPublicKey(publicKeyFrom(options));
    if (key.asymmetricKeyType !== 'ed25519') return null;
    if (!crypto.verify(null, Buffer.from(encoded), key, Buffer.from(sig, 'base64url'))) return null;
    if (payload.issuer !== ISSUER || payload.version !== VERSION || payload.installationId !== installationId) return null;
    if (!UUID_RE.test(String(payload.licenseId || ''))) return null;
    const now = options.now ?? Date.now();
    const issuedAt = Date.parse(payload.issuedAt);
    if (!Number.isFinite(issuedAt) || issuedAt > now + 5 * 60_000) return null;
    if (payload.expiresAt != null) {
      const expiresAt = Date.parse(payload.expiresAt);
      if (!Number.isFinite(expiresAt) || expiresAt <= now) return null;
    }
    const extraCourses = Number(payload.extraCourses);
    if (!Number.isSafeInteger(extraCourses) || extraCourses < 0 || extraCourses > 1000) return null;
    if (typeof payload.unlimitedCourses !== 'boolean') return null;
    if (!['paid', 'discount'].includes(payload.source)) return null;
    return {
      unlimitedCourses: payload.unlimitedCourses,
      extraCourses,
      discountCode: '',
      discountCodeApplied: payload.source === 'discount',
      installationId,
      licenseId: payload.licenseId,
      expiresAt: payload.expiresAt || null,
      updatedAt: payload.issuedAt,
      verified: true,
    };
  } catch {
    return null;
  }
}

export function readInstalledCourseEntitlement(workspaceRoot, options = {}) {
  const installationId = getCourseInstallationId(workspaceRoot);
  try {
    const stored = JSON.parse(fs.readFileSync(path.join(workspaceRoot, LICENSE_FILE), 'utf8'));
    if (typeof stored.token !== 'string') return null;
    return verifyCourseEntitlement(stored.token, installationId, options);
  } catch {
    return null;
  }
}

export function installCourseEntitlement(token, workspaceRoot, options = {}) {
  const installationId = getCourseInstallationId(workspaceRoot);
  const entitlement = verifyCourseEntitlement(token, installationId, options);
  if (!entitlement) throw new Error('This signed license is invalid, expired, or issued for another installation.');
  const file = path.join(workspaceRoot, LICENSE_FILE);
  const dir = path.dirname(file);
  fs.mkdirSync(dir, { recursive: true, mode: 0o700 });
  const temp = `${file}.${crypto.randomUUID()}.tmp`;
  fs.writeFileSync(temp, `${JSON.stringify({ token: String(token).trim() }, null, 2)}\n`, { mode: 0o600, flag: 'wx' });
  fs.renameSync(temp, file);
  return entitlement;
}

export function emptyCourseEntitlement(installationId = '') {
  return {
    unlimitedCourses: false,
    extraCourses: 0,
    discountCode: '',
    discountCodeApplied: false,
    installationId,
    licenseId: null,
    expiresAt: null,
    updatedAt: null,
    verified: false,
  };
}
