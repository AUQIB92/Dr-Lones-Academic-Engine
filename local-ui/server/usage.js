import fs from 'node:fs';
import path from 'node:path';

/**
 * Token & cost tracking for every skill run.
 *  - createUsageAccumulator(): consumes raw runner JSON lines
 *      · Claude Code stream-json: assistant message usage + final result usage/total_cost_usd
 *      · OpenCode --format json:  step_finish tokens {input,output,reasoning,cache{read,write}} + cost
 *      · Codex --json:            turn.completed usage
 *  - recordUsage()/loadUsage(): durable ledger at <workspace>/.studio/usage.json
 */

const num = (v) => (typeof v === 'number' && Number.isFinite(v) ? v : 0);
const numOrNull = (v) => (typeof v === 'number' && Number.isFinite(v) ? v : null);
const round6 = (n) => Math.round((num(n) + Number.EPSILON) * 1e6) / 1e6;

const emptyTokens = () => ({ inputTokens: 0, outputTokens: 0, reasoningTokens: 0, cacheReadTokens: 0, cacheWriteTokens: 0, totalTokens: 0 });

export function createUsageAccumulator() {
  const summed = emptyTokens();
  let summedCost = 0;
  let summedRequests = 0;
  let finalTokens = null;
  let finalCost = null;
  const seenAssistant = new Set();

  const add = (t) => {
    summed.inputTokens += num(t.inputTokens);
    summed.outputTokens += num(t.outputTokens);
    summed.reasoningTokens += num(t.reasoningTokens);
    summed.cacheReadTokens += num(t.cacheReadTokens);
    summed.cacheWriteTokens += num(t.cacheWriteTokens);
  };

  return {
    consumeLine(line) {
      if (!line || typeof line !== 'string') return;
      let obj;
      try { obj = JSON.parse(line); } catch { return; }
      if (!obj || typeof obj !== 'object') return;

      // Claude Code — per-assistant-message usage (dedupe by message id).
      if (obj.type === 'assistant' && obj.message && obj.message.usage) {
        const id = obj.message.id || null;
        if (id && seenAssistant.has(id)) return;
        if (id) seenAssistant.add(id);
        const u = obj.message.usage;
        add({
          inputTokens: u.input_tokens,
          outputTokens: u.output_tokens,
          cacheReadTokens: u.cache_read_input_tokens,
          cacheWriteTokens: u.cache_creation_input_tokens,
        });
        summedRequests += 1;
        return;
      }

      // Claude Code — final result carries aggregate usage + cost (authoritative).
      if (obj.type === 'result') {
        const u = obj.usage || {};
        finalTokens = {
          inputTokens: num(u.input_tokens),
          outputTokens: num(u.output_tokens),
          reasoningTokens: 0,
          cacheReadTokens: num(u.cache_read_input_tokens),
          cacheWriteTokens: num(u.cache_creation_input_tokens),
        };
        finalCost = numOrNull(obj.total_cost_usd ?? obj.cost_usd);
        return;
      }

      // OpenCode --format json — one step_finish per model step, each with cost + tokens.
      if (obj.type === 'step_finish' || obj.part?.type === 'step-finish') {
        const part = obj.part || obj;
        const t = part.tokens || {};
        const cache = t.cache || {};
        add({
          inputTokens: t.input,
          outputTokens: t.output,
          reasoningTokens: t.reasoning,
          cacheReadTokens: cache.read,
          cacheWriteTokens: cache.write,
        });
        if (typeof part.cost === 'number' && Number.isFinite(part.cost)) summedCost += part.cost;
        summedRequests += 1;
        return;
      }

      // Codex CLI (--json) — turn.completed carries usage.
      if (obj.type === 'turn.completed' && obj.usage) {
        const u = obj.usage;
        add({
          inputTokens: u.input_tokens,
          outputTokens: u.output_tokens,
          cacheReadTokens: u.cached_input_tokens ?? u.cache_read_input_tokens,
        });
        summedRequests += 1;
      }
    },

    summary() {
      const base = finalTokens && (finalTokens.inputTokens + finalTokens.outputTokens + finalTokens.cacheReadTokens + finalTokens.cacheWriteTokens) > 0
        ? finalTokens
        : summed;
      const totalTokens = base.inputTokens + base.outputTokens + base.reasoningTokens + base.cacheReadTokens + base.cacheWriteTokens;
      const costUsd = round6(finalCost !== null ? finalCost : summedCost);
      return {
        ...base,
        totalTokens,
        costUsd,
        requests: Math.max(summedRequests, seenAssistant.size),
      };
    },
  };
}

/* ------------------------------------------------------------------ */
/* Durable ledger: <workspace>/.studio/usage.json                      */
/* ------------------------------------------------------------------ */

const LEDGER_REL = path.join('.studio', 'usage.json');
const emptyTotals = () => ({ jobs: 0, ...emptyTokens(), costUsd: 0 });

function normalizeTotals(t = {}) {
  return {
    jobs: num(t.jobs),
    inputTokens: num(t.inputTokens),
    outputTokens: num(t.outputTokens),
    reasoningTokens: num(t.reasoningTokens),
    cacheReadTokens: num(t.cacheReadTokens),
    cacheWriteTokens: num(t.cacheWriteTokens),
    totalTokens: num(t.totalTokens),
    costUsd: round6(t.costUsd),
  };
}

function normalizeLedger(raw) {
  const byCourse = {}; const byRunner = {};
  for (const [k, v] of Object.entries(raw?.byCourse || {})) byCourse[k] = normalizeTotals(v);
  for (const [k, v] of Object.entries(raw?.byRunner || {})) byRunner[k] = normalizeTotals(v);
  return {
    updatedAt: raw?.updatedAt || null,
    total: normalizeTotals(raw?.total || {}),
    byCourse,
    byRunner,
    entries: Array.isArray(raw?.entries) ? raw.entries.slice(0, 200) : [],
  };
}

export function usageLedgerPath(repoRoot) {
  return path.join(repoRoot, LEDGER_REL);
}

export function loadUsage(repoRoot) {
  try {
    return normalizeLedger(JSON.parse(fs.readFileSync(usageLedgerPath(repoRoot), 'utf8')));
  } catch {
    return normalizeLedger({});
  }
}

function bumpTotals(bucket, entry) {
  bucket.jobs += 1;
  bucket.inputTokens += num(entry.tokens?.inputTokens);
  bucket.outputTokens += num(entry.tokens?.outputTokens);
  bucket.reasoningTokens += num(entry.tokens?.reasoningTokens);
  bucket.cacheReadTokens += num(entry.tokens?.cacheReadTokens);
  bucket.cacheWriteTokens += num(entry.tokens?.cacheWriteTokens);
  bucket.totalTokens += num(entry.tokens?.totalTokens);
  bucket.costUsd = round6(bucket.costUsd + num(entry.costUsd));
}

/** Append one finished run to the ledger (atomic write, best effort). */
export function recordUsage(repoRoot, { id, at, courseCode, workflow, runner, model, variant, label, status, usage }) {
  if (!repoRoot) return null;
  const ledger = loadUsage(repoRoot);
  const tokens = {
    inputTokens: num(usage?.inputTokens), outputTokens: num(usage?.outputTokens), reasoningTokens: num(usage?.reasoningTokens),
    cacheReadTokens: num(usage?.cacheReadTokens), cacheWriteTokens: num(usage?.cacheWriteTokens),
    totalTokens: num(usage?.totalTokens ?? (num(usage?.inputTokens) + num(usage?.outputTokens) + num(usage?.reasoningTokens) + num(usage?.cacheReadTokens) + num(usage?.cacheWriteTokens))),
  };
  const entry = {
    id: String(id || ''), at: at || new Date().toISOString(), courseCode: String(courseCode || 'GENERAL'),
    workflow: String(workflow || ''), runner: String(runner || ''),
    model: String(model || ''), variant: String(variant || ''),
    label: String(label || '').slice(0, 120),
    status: status || 'done', tokens, costUsd: round6(usage?.costUsd),
  };
  bumpTotals(ledger.total, entry);
  const courseKey = entry.courseCode;
  ledger.byCourse[courseKey] = ledger.byCourse[courseKey] || emptyTotals();
  bumpTotals(ledger.byCourse[courseKey], entry);
  const runnerKey = entry.runner || 'unknown';
  ledger.byRunner[runnerKey] = ledger.byRunner[runnerKey] || emptyTotals();
  bumpTotals(ledger.byRunner[runnerKey], entry);
  ledger.entries.unshift(entry);
  ledger.entries = ledger.entries.slice(0, 200);
  ledger.updatedAt = new Date().toISOString();
  try {
    const file = usageLedgerPath(repoRoot);
    fs.mkdirSync(path.dirname(file), { recursive: true });
    const tmp = `${file}.tmp`;
    fs.writeFileSync(tmp, JSON.stringify(ledger, null, 2), 'utf8');
    fs.renameSync(tmp, file);
  } catch { /* tracking is best-effort; never fail a job for it */ }
  return entry;
}
