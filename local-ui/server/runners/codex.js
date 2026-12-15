import { BaseRunner } from './base.js';

export class CodexCliAdapter extends BaseRunner {
  constructor(repoRoot) { super({ id: 'codex', label: 'Codex CLI', repoRoot }); }

  buildCommand(prompt, opts = {}) {
    const args = ['exec', prompt, '--json', '--skip-git-repo-check', '--sandbox', 'workspace-write'];
    if (opts.model) args.push('--model', opts.model);
    if (opts.variant) args.push('-c', `model_reasoning_effort=${opts.variant}`);
    return { cmd: 'codex', args };
  }
}
