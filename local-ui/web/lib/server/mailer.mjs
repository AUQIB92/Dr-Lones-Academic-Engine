/**
 * Outbound mail, local-first:
 * - SMTP_URL set (e.g. smtp://user:pass@host:587 or smtps://…) → real SMTP
 *   delivery via nodemailer (loaded lazily, only when configured).
 * - Otherwise → durable local outbox: JSON + .eml under
 *   <STUDIO_DATA_DIR|web/.data>/outbox/. The invite token still works, and
 *   nothing leaves the machine. This is the default for local studios.
 */
import fs from 'node:fs/promises';
import path from 'node:path';
import crypto from 'node:crypto';

export function mailMode() {
  return process.env.SMTP_URL ? 'smtp' : 'file-outbox';
}

function outboxDir() {
  return path.join(process.env.STUDIO_DATA_DIR || path.join(process.cwd(), '.data'), 'outbox');
}

export async function sendMail({ to, subject, text }) {
  const from = process.env.MAIL_FROM || 'Academy Engine <no-reply@localhost>';
  if (process.env.SMTP_URL) {
    const nodemailer = (await import('nodemailer')).default;
    const transport = nodemailer.createTransport(process.env.SMTP_URL);
    const info = await transport.sendMail({ from, to, subject, text });
    return { mode: 'smtp', detail: info.messageId || 'accepted' };
  }
  const dir = outboxDir();
  await fs.mkdir(dir, { recursive: true });
  const id = `${Date.now()}-${crypto.randomUUID().slice(0, 8)}`;
  const record = { id, from, to, subject, text, at: new Date().toISOString() };
  await fs.writeFile(path.join(dir, `${id}.json`), JSON.stringify(record, null, 2), { mode: 0o600 });
  const eml = [`From: ${from}`, `To: ${to}`, `Subject: ${subject}`, `Date: ${record.at}`, '', text].join('\n');
  await fs.writeFile(path.join(dir, `${id}.eml`), eml, { mode: 0o600 });
  return { mode: 'file-outbox', detail: path.join(dir, `${id}.eml`) };
}

export async function sendInviteEmail({ to, token, workspaceName, inviterName, appUrl }) {
  const link = `${appUrl}/invite?token=${encodeURIComponent(token)}`;
  const text = [
    `Hi,`,
    ``,
    `${inviterName || 'A colleague'} invited you to join “${workspaceName}” on AcadEng.`,
    ``,
    `Accept your invite:`,
    link,
    ``,
    `Or sign up with this email (${to}) and call POST /api/v1/auth/accept-invite with token:`,
    token,
    ``,
    `This invite expires in 7 days. If you did not expect it, ignore this message.`,
  ].join('\n');
  return sendMail({ to, subject: `You’re invited to ${workspaceName} — AcadEng`, text });
}
