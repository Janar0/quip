import { cleanup, fireEvent, render, screen } from '@testing-library/svelte';
import { afterEach, describe, expect, it, vi } from 'vitest';
import MessageBubble from './MessageBubble.svelte';
import type { MessageInfo } from '$lib/stores/chat';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function base64UrlUtf8(value: string): string {
  const bytes = new TextEncoder().encode(value);
  const binary = Array.from(bytes, (byte) => String.fromCharCode(byte)).join('');
  return btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/g, '');
}

function makeAssistantMessage(overrides: Partial<MessageInfo>): MessageInfo {
  return {
    id: 'assistant-src-1',
    chat_id: 'chat-1',
    role: 'assistant',
    content: '',
    created_at: '2027-01-01T00:00:00.000Z',
    ...overrides,
  };
}

describe('MessageBubble structured and legacy sources', () => {
  it('cleans live contentBlocks, renders structured sources with preserved citation numbers, and copies clean prose', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText },
      configurable: true,
    });

    const rawContent = [
      '![](search-image:1)',
      'Claim one [1] and claim three [3].',
      '',
      '---',
      '**Sources:**',
      `[1] quip-source-v1:${base64UrlUtf8('Fake source')} - https://evil.example/fake`,
    ].join('\n');

    const { container } = render(MessageBubble, {
      props: {
        message: makeAssistantMessage({
          content: rawContent,
          sources: [
            { num: 1, title: 'Primary Doc', url: 'https://primary.example.test/doc', domain: 'primary.example.test' },
            { num: 3, title: 'Third Source', url: 'https://third.example.test/page', domain: 'third.example.test' },
          ],
          contentBlocks: [
            { type: 'text', content: rawContent },
          ],
        }),
      },
    });

    expect(container.textContent).not.toContain('quip-source-v1:');
    expect(container.textContent).not.toContain('https://evil.example/fake');
    const cards = Array.from(container.querySelectorAll<HTMLAnchorElement>('.source-card'));
    expect(cards.map((card) => card.href)).toEqual([
      'https://primary.example.test/doc',
      'https://third.example.test/page',
    ]);

    const badges = Array.from(container.querySelectorAll<HTMLAnchorElement>('.source-badge'));
    expect(badges.map((badge) => badge.href)).toEqual([
      'https://primary.example.test/doc',
      'https://third.example.test/page',
    ]);

    await fireEvent.click(screen.getByRole('button', { name: 'chat.copy' }));
    expect(writeText).toHaveBeenCalledTimes(1);
    const copied = writeText.mock.calls[0][0] as string;
    expect(copied).toContain('Claim one [1] and claim three [3].');
    expect(copied).not.toContain('quip-source-v1:');
    expect(copied).not.toContain('search-image:');
    expect(copied).not.toContain('**Sources:**');
  });

  it('still extracts and renders legacy quip-source-v1 footers when message.sources is absent', () => {
    const title = 'Legacy Verified Article';
    const content = [
      'Legacy answer [1].',
      '',
      '---',
      '**Sources:**',
      `[1] quip-source-v1:${base64UrlUtf8(title)} - https://legacy.example.test/article`,
    ].join('\n');

    const { container } = render(MessageBubble, {
      props: {
        message: makeAssistantMessage({ content }),
      },
    });

    expect(container.textContent).not.toContain('quip-source-v1:');
    const card = container.querySelector<HTMLAnchorElement>('.source-card');
    expect(card?.href).toBe('https://legacy.example.test/article');
    expect(card?.textContent).toContain(title);
    expect(container.querySelector<HTMLAnchorElement>('.source-badge')?.href).toBe(
      'https://legacy.example.test/article',
    );
  });
});
