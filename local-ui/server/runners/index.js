import { ClaudeCodeAdapter } from './claude.js';
import { CodexCliAdapter } from './codex.js';
import { OpenCodeAdapter } from './opencode.js';

export const RUNNER_IDS = ['claude-code', 'codex', 'opencode'];

export function createRunner(runnerId, repoRoot) {
  switch (runnerId) {
    case 'claude-code': return new ClaudeCodeAdapter(repoRoot);
    case 'codex': return new CodexCliAdapter(repoRoot);
    case 'opencode': return new OpenCodeAdapter(repoRoot);
    default: return null;
  }
}

export function listRunnerMeta() {
  return [
    { id: 'claude-code', label: 'Claude Code', binary: 'claude' },
    { id: 'codex', label: 'Codex CLI', binary: 'codex' },
    { id: 'opencode', label: 'OpenCode', binary: 'opencode' },
  ];
}
