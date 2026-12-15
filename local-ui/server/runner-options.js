import { execFile } from 'node:child_process';
import { augmentedPath } from './runners/base.js';

/**
 * Model / variant options shown in the app's Model picker.
 * Claude Code: --model alias|full-name + --effort low..max
 * OpenCode:    --model provider/model#variant (models discovered live from `opencode models`)
 * Codex CLI:   --model + -c model_reasoning_effort=...
 */

let cache = { at: 0, data: null };

function listOpenCodeModels() {
  return new Promise((resolve) => {
    execFile('opencode', ['models'], { env: { ...process.env, PATH: augmentedPath() }, timeout: 10000, maxBuffer: 512 * 1024, windowsHide: true },
      (err, stdout) => {
        if (err) return resolve([]);
        const models = String(stdout || '').split(/\r?\n/).map((s) => s.trim()).filter((s) => s && !/\s/.test(s));
        resolve(models);
      });
  });
}

export async function getRunnerOptions() {
  if (cache.data && Date.now() - cache.at < 5 * 60 * 1000) return cache.data;
  const opencodeModels = await listOpenCodeModels();
  const data = {
    runners: {
      'claude-code': {
        label: 'Claude Code',
        modelLabel: 'Model',
        variantLabel: 'Effort',
        models: [
          { value: '', label: 'CLI default (your Claude settings)' },
          { value: 'fable', label: 'fable — latest fast model' },
          { value: 'opus', label: 'opus — strongest' },
          { value: 'sonnet', label: 'sonnet — balanced' },
        ],
        variants: [
          { value: '', label: 'CLI default' },
          { value: 'low', label: 'low' },
          { value: 'medium', label: 'medium' },
          { value: 'high', label: 'high' },
          { value: 'xhigh', label: 'xhigh' },
          { value: 'max', label: 'max' },
        ],
      },
      opencode: {
        label: 'OpenCode',
        modelLabel: 'Model (provider/model)',
        variantLabel: 'Variant',
        models: [
          { value: '', label: 'CLI default' },
          ...opencodeModels.map((m) => ({ value: m, label: m })),
        ],
        variants: [
          { value: '', label: 'CLI default' },
          { value: 'low', label: 'low' },
          { value: 'medium', label: 'medium' },
          { value: 'high', label: 'high' },
          { value: 'max', label: 'max' },
        ],
      },
      codex: {
        label: 'Codex CLI',
        modelLabel: 'Model',
        variantLabel: 'Reasoning effort',
        models: [
          { value: '', label: 'CLI default' },
          { value: 'gpt-5-codex', label: 'gpt-5-codex' },
          { value: 'gpt-5', label: 'gpt-5' },
          { value: 'o3', label: 'o3' },
        ],
        variants: [
          { value: '', label: 'CLI default' },
          { value: 'minimal', label: 'minimal' },
          { value: 'low', label: 'low' },
          { value: 'medium', label: 'medium' },
          { value: 'high', label: 'high' },
        ],
      },
    },
  };
  cache = { at: Date.now(), data };
  return data;
}
