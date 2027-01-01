import { afterEach, describe, expect, it, vi } from 'vitest';
import { exportAsJSON, exportAsMarkdown } from './export';
import type { ChatInfo, MessageInfo } from '$lib/stores/chat';

function makeChat(title: string): ChatInfo {
  return {
    id: 'chat-1',
    workspace_id: 'ws-1',
    title,
    model: 'openai/gpt-6-luna',
    pinned: false,
    created_at: '2027-01-01T00:00:00Z',
    updated_at: '2027-01-01T00:00:00Z',
  };
}

const sampleMessages: MessageInfo[] = [
  {
    id: 'm1',
    chat_id: 'chat-1',
    role: 'user',
    content: 'погода мск',
    created_at: '2027-01-01T00:00:00Z',
  },
];

describe('chat export filenames', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  function captureDownloadFilename(run: () => void): string {
    const createObjectURL = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:mock');
    const revokeObjectURL = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {});
    const anchor = document.createElement('a');
    vi.spyOn(anchor, 'click').mockImplementation(() => {});
    const origCreateElement = document.createElement.bind(document);
    vi.spyOn(document, 'createElement').mockImplementation(((tag: string) => {
      if (tag === 'a') return anchor;
      return origCreateElement(tag);
    }) as typeof document.createElement);

    run();

    expect(createObjectURL).toHaveBeenCalledOnce();
    expect(revokeObjectURL).toHaveBeenCalledWith('blob:mock');
    return anchor.download;
  }

  it('preserves Cyrillic titles when exporting Markdown and JSON', () => {
    const mdName = captureDownloadFilename(() =>
      exportAsMarkdown(makeChat('Погода в Москве сегодня'), sampleMessages),
    );
    expect(mdName).toBe('Погода_в_Москве_сегодня.md');

    vi.restoreAllMocks();

    const jsonName = captureDownloadFilename(() =>
      exportAsJSON(makeChat('Новости и иллюстрация: выпуск №1'), sampleMessages),
    );
    expect(jsonName).toBe('Новости_и_иллюстрация_выпуск_1.json');
  });

  it('falls back to chat.md when title has no filename characters', () => {
    const mdName = captureDownloadFilename(() =>
      exportAsMarkdown(makeChat('!!! ✨ ???'), sampleMessages),
    );
    expect(mdName).toBe('chat.md');
  });
});
