import { BaseRunner } from './base.js';

export class ClaudeCodeAdapter extends BaseRunner {
  constructor(repoRoot) { super({ id: 'claude-code', label: 'Claude Code', repoRoot }); }

  buildCommand(prompt, opts = {}) {
    // NOTE: deliberately no --bare, so the local subscription/OAuth session is used.
    // --verbose is REQUIRED by current Claude Code when combining -p with
    // --output-format stream-json (omitting it exits immediately with an error).
    const args = ['-p', prompt, '--output-format', 'stream-json', '--verbose', '--permission-mode', 'acceptEdits'];
    if (opts.model) args.push('--model', opts.model);
    if (opts.variant) args.push('--effort', opts.variant);
    return { cmd: 'claude', args };
  }
}
