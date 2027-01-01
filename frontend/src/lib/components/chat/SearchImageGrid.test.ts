import { cleanup, fireEvent, render } from '@testing-library/svelte';
import { afterEach, describe, expect, it } from 'vitest';
import SearchImageGrid from './SearchImageGrid.svelte';
import MessageBubble from './MessageBubble.svelte';
import type { MessageInfo } from '$lib/stores/chat';

afterEach(() => {
  cleanup();
});

function makeMessage(overrides: Partial<MessageInfo>): MessageInfo {
  return {
    id: 'msg-img-1',
    chat_id: 'chat-1',
    role: 'assistant',
    content: 'Some answer',
    created_at: '2027-01-01T00:00:00.000Z',
    ...overrides,
  };
}

describe('SearchImageGrid fallback and MessageBubble gallery behavior', () => {
  it('switches to /api/proxy/image on first error and hides on second error', async () => {
    const { container } = render(SearchImageGrid, {
      props: {
        images: [
          {
            img_src: 'https://img.example.test/photo.jpg',
            thumbnail_src: 'https://img.example.test/thumb.jpg',
            source_url: 'https://example.test/page',
            title: 'Sample photo',
          },
        ],
      },
    });

    const firstImg = container.querySelector('img');
    expect(firstImg).not.toBeNull();
    expect(firstImg?.getAttribute('src')).toBe('https://img.example.test/photo.jpg');

    await fireEvent.error(firstImg!);
    const proxiedImg = container.querySelector('img');
    expect(proxiedImg).not.toBeNull();
    expect(proxiedImg?.getAttribute('src')).toBe(
      '/api/proxy/image?url=https%3A%2F%2Fimg.example.test%2Fphoto.jpg&fallback=https%3A%2F%2Fimg.example.test%2Fthumb.jpg',
    );

    await fireEvent.error(proxiedImg!);
    expect(container.querySelector('img')).toBeNull();
  });

  it('does not auto-display unsolicited top SearchImageGrid when no search-image marker is used', () => {
    const { container } = render(MessageBubble, {
      props: {
        message: makeMessage({
          content: 'Overview without inline marker.',
          searchImages: [
            {
              img_src: 'https://img.example.test/one.jpg',
              source_url: 'https://example.test/one',
              title: 'Single image',
            },
          ],
        }),
      },
    });

    expect(container.querySelector('button[aria-label="search.openImage"]')).toBeNull();
  });

  it('displays top SearchImageGrid when explicit search-image:all gallery marker is used', () => {
    const { container } = render(MessageBubble, {
      props: {
        message: makeMessage({
          content: '![](search-image:all)\n\nGallery overview.',
          searchImages: [
            {
              img_src: 'https://img.example.test/one.jpg',
              source_url: 'https://example.test/one',
              title: 'Single image',
            },
          ],
        }),
      },
    });

    const gridImg = container.querySelector('button[aria-label="search.openImage"] img');
    expect(gridImg).not.toBeNull();
    expect(gridImg?.getAttribute('src')).toBe('https://img.example.test/one.jpg');
  });

  it('hides top SearchImageGrid when inline search-image:1 is used and proxies failed inline images', async () => {
    const { container } = render(MessageBubble, {
      props: {
        message: makeMessage({
          content: 'Paragraph with photo.\n\n![Cat](search-image:1)',
          searchImages: [
            {
              img_src: 'https://img.example.test/cat.jpg',
              thumbnail_src: 'https://img.example.test/cat-thumb.jpg',
              source_url: 'https://example.test/cat',
              title: 'Cat',
            },
          ],
        }),
      },
    });

    expect(container.querySelector('button[aria-label="search.openImage"]')).toBeNull();
    const inlineImg = container.querySelector<HTMLImageElement>('figure.search-float-right img');
    expect(inlineImg).not.toBeNull();
    expect(inlineImg?.getAttribute('src')).toBe('https://img.example.test/cat.jpg');

    await fireEvent.error(inlineImg!);
    expect(inlineImg?.getAttribute('src')).toBe(
      '/api/proxy/image?url=https%3A%2F%2Fimg.example.test%2Fcat.jpg&fallback=https%3A%2F%2Fimg.example.test%2Fcat-thumb.jpg',
    );

    await fireEvent.error(inlineImg!);
    const figure = inlineImg?.closest('figure');
    expect(figure?.hidden || figure?.style.display === 'none').toBe(true);
  });
});
