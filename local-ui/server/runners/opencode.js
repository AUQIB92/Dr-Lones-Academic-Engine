import { BaseRunner } from './base.js';

export class OpenCodeAdapter extends BaseRunner {
  constructor(repoRoot) { super({ id: 'opencode', label: 'OpenCode', repoRoot }); }

  buildCommand(prompt, opts = {}) {
    const args = ['run', prompt, '--format', 'json'];
    // OpenCode takes provider/model#variant in a single --model value.
    if (opts.model) args.push('--model', opts.variant ? `${opts.model}#${opts.variant}` : opts.model);
    return { cmd: 'opencode', args };
  }
}
