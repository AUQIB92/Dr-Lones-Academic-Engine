import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {
  DEFAULT_VOICE_SETTINGS, KOKORO_VOICES, sanitizeVoiceSettings,
  loadVoiceSettings, saveVoiceSettings, voiceEnvFor, resolveEngineHome,
} from '../server/voice-settings.js';

function tmpRepo() {
  return fs.mkdtempSync(path.join(os.tmpdir(), 'acadeng-voice-'));
}

test('defaults: kokoro bm_george int8 en', () => {
  assert.equal(DEFAULT_VOICE_SETTINGS.backend, 'kokoro');
  assert.ok(KOKORO_VOICES.includes(DEFAULT_VOICE_SETTINGS.voice));
});

test('sanitize: backend enum, speed clamp, lang enum, voice cleanup', () => {
  assert.throws(() => sanitizeVoiceSettings({ backend: 'nope' }), /Unknown voice backend/);
  const s = sanitizeVoiceSettings({ backend: 'EDGE', speed: 9, lang: 'xx', voice: 'en-US-GuyNeural', weights: 'full' });
  assert.equal(s.backend, 'edge');
  assert.equal(s.speed, 1.6);
  assert.equal(s.lang, 'en'); // unknown lang keeps current
  assert.equal(s.voice, 'en-US-GuyNeural');
  assert.equal(s.weights, 'full');
  assert.equal(sanitizeVoiceSettings({ speed: 0.2 }).speed, 0.7);
});

test('storage roundtrip under .studio/voice-settings.json', () => {
  const root = tmpRepo();
  assert.deepEqual(loadVoiceSettings(root), DEFAULT_VOICE_SETTINGS);
  const saved = saveVoiceSettings(root, { backend: 'edge', voice: 'hi-IN-MadhurNeural', lang: 'hi-en', speed: 1.1 });
  assert.equal(saved.backend, 'edge');
  assert.deepEqual(loadVoiceSettings(root), saved);
  assert.ok(fs.existsSync(path.join(root, '.studio', 'voice-settings.json')));
});

test('env mapping: kokoro gets model+voice+speed+lang, edge gets edge voice', () => {
  const root = tmpRepo();
  saveVoiceSettings(root, { backend: 'kokoro', voice: 'af_bella', speed: 1.05, lang: 'en', weights: 'int8' });
  let env = voiceEnvFor(root, {});
  assert.equal(env.P2R_TTS_BACKEND, 'kokoro');
  assert.equal(env.P2R_KOKORO_VOICE, 'af_bella');
  assert.equal(env.P2R_KOKORO_MODEL, 'kokoro-v1.0.int8.onnx');
  assert.equal(env.P2R_KOKORO_SPEED, '1.05');
  assert.equal(env.P2R_TTS_LANG, 'en');

  saveVoiceSettings(root, { backend: 'edge', voice: 'hi-IN-MadhurNeural', weights: 'full' });
  env = voiceEnvFor(root, {});
  assert.equal(env.P2R_TTS_BACKEND, 'edge');
  assert.equal(env.P2R_EDGE_VOICE, 'hi-IN-MadhurNeural');
  assert.equal(env.P2R_KOKORO_MODEL, undefined);
});

test('llm sanitize: mode enum, model charset, endpoint URL guard', () => {
  const s = sanitizeVoiceSettings({ llmMode: 'DEEPSEEK', llmModel: 'deepseek-flash', llmEndpoint: 'http://127.0.0.1:11434/v1/' });
  assert.equal(s.llmMode, 'deepseek');
  assert.equal(s.llmModel, 'deepseek-flash');
  assert.equal(s.llmEndpoint, 'http://127.0.0.1:11434/v1');
  assert.equal(sanitizeVoiceSettings({ llmMode: 'bogus' }).llmMode, 'agent');
  assert.equal(sanitizeVoiceSettings({ llmEndpoint: 'not a url' }).llmEndpoint, '');
});

test('llm env mapping: agent sentinel only; harness sets provider + model env', () => {
  const root = tmpRepo();
  let env = voiceEnvFor(root, {});
  assert.equal(env.ACADENG_LLM_MODE, 'agent');
  assert.equal(env.P2R_RECIPE, 'off');
  assert.equal(env.P2R_WRITE_CAPTIONS, '1');
  assert.equal(env.P2R_MUX_CAPTIONS, '1');
  assert.equal(env.P2R_LLM_PROVIDER, undefined);

  saveVoiceSettings(root, { llmMode: 'deepseek', llmModel: 'deepseek-flash' });
  env = voiceEnvFor(root, {});
  assert.equal(env.ACADENG_LLM_MODE, 'harness');
  assert.equal(env.P2R_LLM_PROVIDER, 'deepseek');
  assert.equal(env.P2R_DEEPSEEK_MODELS, 'deepseek-flash');

  saveVoiceSettings(root, { llmMode: 'local', llmModel: 'qwen3:8b', llmEndpoint: 'http://127.0.0.1:11434/v1' });
  env = voiceEnvFor(root, {});
  assert.equal(env.P2R_LLM_PROVIDER, 'local');
  assert.equal(env.P2R_LOCAL_LLM_MODEL, 'qwen3:8b');
  assert.equal(env.P2R_LOCAL_LLM_ENDPOINT, 'http://127.0.0.1:11434/v1');
});

test('videoSpeed sanitize + env mapping (render quality tiers)', () => {
  assert.equal(sanitizeVoiceSettings({ videoSpeed: 'FAST' }).videoSpeed, 'fast');
  assert.equal(sanitizeVoiceSettings({ videoSpeed: 'bogus' }).videoSpeed, 'balanced');
  const root = tmpRepo();
  let env = voiceEnvFor(root, {});
  assert.equal(env.ACADENG_VIDEO_SPEED, 'balanced');
  assert.equal(env.P2R_MANIM_QUALITY, 'm');
  assert.equal(env.P2R_MAX_SCENE_ATTEMPTS, '2');
  saveVoiceSettings(root, { videoSpeed: 'fast' });
  env = voiceEnvFor(root, {});
  assert.equal(env.P2R_MANIM_QUALITY, 'l');
  assert.equal(env.P2R_MAX_SCENE_ATTEMPTS, '1');
  saveVoiceSettings(root, { videoSpeed: 'quality' });
  env = voiceEnvFor(root, {});
  assert.equal(env.P2R_MANIM_QUALITY, 'h');
  assert.equal(env.P2R_MAX_SCENE_ATTEMPTS, '3');
});

test('engine home resolution prefers env override with prompt2render.py', () => {
  const root = tmpRepo();
  const fake = tmpRepo();
  const fallen = resolveEngineHome(root, { PROMPT2RENDER_CODE_HOME: fake });
  assert.notEqual(fallen, fake); // env override without prompt2render.py is skipped
  if (fallen) assert.ok(fs.existsSync(path.join(fallen, 'prompt2render.py')));
  fs.writeFileSync(path.join(fake, 'prompt2render.py'), '# fake\n');
  assert.equal(resolveEngineHome(root, { PROMPT2RENDER_CODE_HOME: fake }), fake);
});
