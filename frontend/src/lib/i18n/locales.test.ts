import english from './locales/en.json';
import russian from './locales/ru.json';
import { describe, expect, it } from 'vitest';

describe('chat UI translations', () => {
  it.each([
    ['English', english],
    ['Russian', russian],
  ])('provides visible model and drawer labels in %s', (_language, messages) => {
    expect(messages['common.close']).toBeTruthy();
    expect(messages['models.search']).toBeTruthy();
    expect(messages['models.noSearchResults']).toBeTruthy();
    expect(messages['models.nextResponse']).toBeTruthy();
    expect(messages['artifacts.panelLabel']).toBeTruthy();
  });

  it('has exact bidirectional key parity between English and Russian locales', () => {
    expect(Object.keys(english).sort()).toEqual(Object.keys(russian).sort());
  });

  it.each([
    ['English', english],
    ['Russian', russian],
  ])('includes required branch and UI redesign keys in %s', (_language, messages: Record<string, string>) => {
    const requiredKeys = [
      'chat.editBranch',
      'chat.editBranchHint',
      'chat.branchOf',
      'chat.branchAlt',
      'chat.prevBranch',
      'chat.nextBranch',
      'home.greeting',
      'chat.addMenu',
      'chat.attachFilesHint',
      'research.modeHint',
      'models.default',
      'models.setDefault',
      'code.copy',
      'code.copied',
      'code.copyFailed',
    ];
    for (const key of requiredKeys) {
      expect(messages[key], `Missing key: ${key}`).toBeTruthy();
    }
  });

  it.each([
    ['English', english],
    ['Russian', russian],
  ])('scrubs internal codenames from user-facing voice strings and admin delegation in %s', (_language, messages: Record<string, string>) => {
    for (const [key, value] of Object.entries(messages)) {
      if (key.startsWith('voice.')) {
        expect(value, `${key} should not mention Luna`).not.toMatch(/luna/i);
        expect(value, `${key} should not mention Qwen`).not.toMatch(/qwen/i);
      }
      if (key.startsWith('admin.voice.')) {
        expect(value, `${key} should not mention Luna`).not.toMatch(/luna/i);
      }
    }
  });

  it.each([
    ['English', english],
    ['Russian', russian],
  ])('does not contain removed Roki keys in %s', (_language, messages: Record<string, string>) => {
    for (const key of Object.keys(messages)) {
      expect(key).not.toMatch(/^roki\./);
      expect(key).not.toBe('nav.roki');
      expect(key).not.toBe('admin.tabs.roki');
      expect(key).not.toMatch(/^admin\.roki\./);
    }
  });
});
