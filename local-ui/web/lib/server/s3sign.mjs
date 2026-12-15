/**
 * Minimal AWS Signature V4 signer for S3-compatible object storage
 * (AWS S3, MinIO, R2, Spaces…). Pure + deterministic for a fixed date,
 * so it is unit-testable without any network or SDK dependency.
 */
import crypto from 'node:crypto';

const sha256 = (s) => crypto.createHash('sha256').update(s).digest('hex');
const hmac = (key, s) => crypto.createHmac('sha256', key).update(s).digest();

export function amzDate(date = new Date()) {
  const iso = date.toISOString().replace(/[:-]|\.\d{3}/g, '');
  return { datetime: iso, date: iso.slice(0, 8) };
}

export function canonicalRequest({ method, path, query = '', headers, payloadHash }) {
  const names = Object.keys(headers).sort();
  const canonicalHeaders = names.map((n) => `${n}:${String(headers[n]).trim()}\n`).join('');
  return [method.toUpperCase(), path, query, canonicalHeaders, names.join(';'), payloadHash].join('\n');
}

export function signS3Request({ method, path, query = '', region = 'us-east-1', service = 's3', accessKeyId, secretAccessKey, payload = Buffer.alloc(0), date = new Date(), headers = {} }) {
  if (!accessKeyId || !secretAccessKey) throw new Error('S3 credentials required (S3_ACCESS_KEY_ID / S3_SECRET_ACCESS_KEY)');
  const { datetime, date: shortDate } = amzDate(date);
  const payloadHash = sha256(payload);
  const allHeaders = {
    host: headers.host,
    'x-amz-content-sha256': payloadHash,
    'x-amz-date': datetime,
    ...Object.fromEntries(Object.entries(headers).filter(([k]) => k !== 'host').map(([k, v]) => [k.toLowerCase(), v])),
  };
  const canon = canonicalRequest({ method, path, query, headers: allHeaders, payloadHash });
  const signedHeaders = Object.keys(allHeaders).sort().join(';');
  const scope = `${shortDate}/${region}/${service}/aws4_request`;
  const stringToSign = ['AWS4-HMAC-SHA256', datetime, scope, sha256(canon)].join('\n');
  const kDate = hmac(`AWS4${secretAccessKey}`, shortDate);
  const kRegion = hmac(kDate, region);
  const kService = hmac(kRegion, service);
  const kSigning = hmac(kService, 'aws4_request');
  const signature = crypto.createHmac('sha256', kSigning).update(stringToSign).digest('hex');
  return {
    authorization: `AWS4-HMAC-SHA256 Credential=${accessKeyId}/${scope}, SignedHeaders=${signedHeaders}, Signature=${signature}`,
    headers: { ...allHeaders, authorization: `AWS4-HMAC-SHA256 Credential=${accessKeyId}/${scope}, SignedHeaders=${signedHeaders}, Signature=${signature}` },
    signature,
    signedHeaders,
    canonicalRequest: canon,
  };
}
