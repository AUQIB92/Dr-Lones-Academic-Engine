import { db } from './db';
import { ensureDiscountSchema } from './discount-schema.mjs';

let ready: Promise<void> | null = null;

/** Apply additive local schema upgrades once per server process. */
export function ensureSchema(): Promise<void> {
  if (!ready) ready = ensureDiscountSchema(db).catch(() => { /* next query surfaces real DB errors */ });
  return ready;
}
