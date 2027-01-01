import { cleanup, fireEvent, render, screen } from '@testing-library/svelte';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { get } from 'svelte/store';
import InlineArtifact from './InlineArtifact.svelte';
import HtmlRenderer from './HtmlRenderer.svelte';
import ArtifactPanel from './ArtifactPanel.svelte';
import { messages, type Artifact, type MessageInfo } from '$lib/stores/chat';
import { selectedArtifactId } from '$lib/stores/artifacts';
import { activeDrawer } from '$lib/stores/drawer';

const newsHtml = `<!doctype html>
<html lang="ru">
<head>
  <meta charset="utf-8">
  <style>body{background:#f3f5f8;color:#172033;margin:0}</style>
</head>
<body>
  <h1>Городской Вестник</h1>
  <img src="/api/images/2562a5a9-93ad-4549-982c-0738ff890ca1.jpg" alt="Иллюстрация">
</body>
</html>`;

const htmlArtifact: Artifact = {
  id: 'art-news-1',
  identifier: 'mock-news',
  type: 'html',
  title: 'Городской Вестник',
  content: newsHtml,
  version: 1,
};

describe('HTML website artifacts UX and media rendering', () => {
  beforeEach(() => {
    messages.set([
      {
        id: 'assistant-news',
        chat_id: 'chat-1',
        role: 'assistant',
        content: 'Готово — сделал новостной сайт.',
        artifacts: [htmlArtifact],
        created_at: '2027-01-01T00:00:00Z',
      } as MessageInfo,
    ]);
    selectedArtifactId.set(null);
    activeDrawer.set(null);
  });

  afterEach(() => {
    cleanup();
    messages.set([]);
    selectedArtifactId.set(null);
    activeDrawer.set(null);
  });

  it('renders a clickable site link card in chat and opens the right-side artifact panel', async () => {
    const { container } = render(InlineArtifact, { props: { artifact: htmlArtifact } });

    // Site cards stay compact in the chat thread instead of embedding a giant iframe inline.
    expect(container.querySelector('iframe')).toBeNull();
    expect(screen.getByText('Городской Вестник')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'artifacts.openNewTab' })).toBeTruthy();

    await fireEvent.click(screen.getByRole('button', { name: 'artifacts.openPanel' }));
    expect(get(selectedArtifactId)).toBe('art-news-1');
    expect(get(activeDrawer)).toBe('artifacts');
  });

  it('injects base theme styles before the website <style> and resolves /api/images/ URLs in srcdoc', () => {
    const { container } = render(HtmlRenderer, {
      props: { content: newsHtml, title: 'Городской Вестник', fillHeight: true },
    });

    const iframe = container.querySelector('iframe');
    expect(iframe).not.toBeNull();
    expect(iframe?.getAttribute('style')).toContain('height: 100%');

    const srcdoc = iframe?.getAttribute('srcdoc') ?? '';
    const baseStyleIdx = srcdoc.indexOf('color-scheme:');
    const siteStyleIdx = srcdoc.indexOf('background:#f3f5f8');
    expect(baseStyleIdx).toBeGreaterThan(-1);
    expect(siteStyleIdx).toBeGreaterThan(baseStyleIdx);
    expect(srcdoc).toContain(
      `src="${window.location.origin}/api/images/2562a5a9-93ad-4549-982c-0738ff890ca1.jpg"`,
    );
  });

  it('supports Preview and Code tabs plus full-height iframe inside ArtifactPanel', async () => {
    selectedArtifactId.set('art-news-1');
    activeDrawer.set('artifacts');

    const { container } = render(ArtifactPanel);
    expect(container.querySelector('iframe')).not.toBeNull();
    expect(screen.getByRole('tab', { name: 'artifacts.preview' }).getAttribute('aria-selected')).toBe('true');

    await fireEvent.click(screen.getByRole('tab', { name: 'artifacts.code' }));
    expect(container.querySelector('iframe')).toBeNull();
    expect(container.textContent).toContain('Городской Вестник');
    expect(screen.getByRole('tab', { name: 'artifacts.code' }).getAttribute('aria-selected')).toBe('true');
  });
});
