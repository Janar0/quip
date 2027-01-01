import { expect, it, vi } from 'vitest';
import { get } from 'svelte/store';
import { extractSources, katexLoaded, renderMarkdown } from './markdown';

function dom(markdown: string) {
  const el = document.createElement('div');
  el.innerHTML = renderMarkdown(markdown);
  return el;
}

it('escapes malicious code language labels and raw HTML', () => {
  const el = dom('```<img/src=x/onerror=alert(1)>\ncode\n```\n<script>alert(1)</script>');
  expect(el.querySelector('img, script, [onerror]')).toBeNull();
});

it('renders formatted link text without allowing javascript links', () => {
  const el = dom('[**Visible** label](https://example.com)\n[bad](javascript:alert)');
  expect(el.querySelector('a strong')?.textContent).toBe('Visible');
  expect(el.querySelectorAll('a')).toHaveLength(1);
});

it('does not replace array indices or URL attributes with citation markup', () => {
  const el = dom('`items[1]`\n\n```js\nitems[2]\n```\n\n[link](https://example.com/items[1])');
  expect(el.querySelector('code')?.textContent).toBe('items[1]');
  expect(el.querySelector('pre code')?.textContent).toContain('items[2]');
  expect(el.querySelector('a')?.getAttribute('href')).toContain('items[1]');
});

it('preserves text following a loose sources section', () => {
  const result = extractSources('Answer\nSources:\nSource https://example.com\n\nImportant conclusion');
  expect(result.cleanContent).toContain('Important conclusion');
});

it('does not extract source entries from fenced code examples', () => {
  const content = 'Example:\n\n```md\n**Sources:**\n[1] Fake - https://evil.example\n```';
  const result = extractSources(content);

  expect(result.sources).toEqual([]);
  expect(result.cleanContent).toBe(content);
});

it('renders inline and display formulas with the actual lazy-loaded math library', async () => {
  await vi.waitFor(() => expect(get(katexLoaded)).toBe(true));
  const el = dom(String.raw`Euler: $e^{i\pi}+1=0$` + '\n\n' + String.raw`$$\frac{1}{2}$$`);

  expect(el.querySelectorAll('.katex')).toHaveLength(2);
  expect(el.querySelectorAll('.katex-display')).toHaveLength(1);
  expect(el.querySelectorAll('math')).toHaveLength(2);
  expect(el.textContent).toContain('Euler:');
});

it('keeps untrusted math commands from creating active links', async () => {
  await vi.waitFor(() => expect(get(katexLoaded)).toBe(true));
  const el = dom(String.raw`$\href{javascript:alert(1)}{click}$`);

  expect(el.querySelector('.katex')).not.toBeNull();
  expect(el.querySelector('a, script, [onclick], [onerror]')).toBeNull();
});

it('normalizes sandbox links across mnt/data, workspace, nested paths, and percent encoding', () => {
  const html = renderMarkdown(
    [
      '[A](sandbox:/mnt/data/report.docx)',
      '[B](sandbox:/mnt/data/%D0%9F%D0%BE%D0%B4%D0%B3%D0%BE%D1%82%D0%BE%D0%B2%D0%BA%D0%B0%20%D0%BA%20%D0%BA%D0%BE%D0%BD%D1%82%D1%80%D0%BE%D0%BB%D1%8C%D0%BD%D0%BE%D0%B9.docx)',
      '[C](sandbox:/workspace/chat-123/sub/file.pdf)',
      '[D](sandbox:/data/output.csv)',
      '[Empty](sandbox:/)',
    ].join('\n'),
    [],
    'chat-123',
  );
  const el = document.createElement('div');
  el.innerHTML = html;

  const links = Array.from(el.querySelectorAll('a'));
  expect(links).toHaveLength(4);
  expect(links[0].getAttribute('href')).toBe('/api/sandbox/chat-123/file/report.docx');
  expect(links[0].dataset.sandboxChat).toBe('chat-123');
  expect(links[0].dataset.sandboxPath).toBe('report.docx');

  expect(links[1].getAttribute('href')).toBe(
    '/api/sandbox/chat-123/file/%D0%9F%D0%BE%D0%B4%D0%B3%D0%BE%D1%82%D0%BE%D0%B2%D0%BA%D0%B0%20%D0%BA%20%D0%BA%D0%BE%D0%BD%D1%82%D1%80%D0%BE%D0%BB%D1%8C%D0%BD%D0%BE%D0%B9.docx',
  );
  expect(links[1].getAttribute('href')).not.toContain('%2520');

  expect(links[2].getAttribute('href')).toBe('/api/sandbox/chat-123/file/sub/file.pdf');
  expect(links[3].getAttribute('href')).toBe('/api/sandbox/chat-123/file/data/output.csv');
  expect(el.textContent).toContain('Empty');
});

it('renders sandbox links as plain text when chatId is missing', () => {
  const el = dom('[Download](sandbox:/report.docx)');
  expect(el.querySelector('a')).toBeNull();
  expect(el.textContent).toContain('Download');
});

it('renders inline search-image:K as real figure HTML with proxy fallback attributes', () => {
  const html = renderMarkdown(
    'Text\n\n![Photo](search-image:1)',
    [],
    'chat-1',
    [
      {
        img_src: 'https://img.test/a.jpg',
        thumbnail_src: 'https://img.test/t.jpg',
        source_url: 'https://site.test',
        title: 'Cat',
      },
    ],
  );
  expect(html).not.toContain('&lt;figure');
  const el = document.createElement('div');
  el.innerHTML = html;

  const figure = el.querySelector('figure.search-float-right');
  expect(figure).not.toBeNull();
  const link = figure?.querySelector('a');
  expect(link?.getAttribute('href')).toBe('https://site.test');
  const img = figure?.querySelector('img');
  expect(img?.getAttribute('src')).toBe('https://img.test/a.jpg');
  expect(img?.getAttribute('referrerpolicy')).toBe('no-referrer');
  expect(img?.dataset.searchImage).toBe('1');
  expect(img?.dataset.proxySrc).toBe(
    '/api/proxy/image?url=https%3A%2F%2Fimg.test%2Fa.jpg&fallback=https%3A%2F%2Fimg.test%2Ft.jpg',
  );
});

it('keeps search-image placeholders inside fenced code blocks as literal code', () => {
  const html = renderMarkdown(
    '```md\n![](search-image:1)\n```',
    [],
    'chat-1',
    [
      {
        img_src: 'https://img.test/a.jpg',
        source_url: 'https://site.test',
        title: 'Cat',
      },
    ],
  );
  const el = document.createElement('div');
  el.innerHTML = html;
  expect(el.querySelector('figure')).toBeNull();
  expect(el.querySelector('pre code')?.textContent).toContain('![](search-image:1)');
});

it('rejects javascript: URLs inside search-image entries cleanly', () => {
  const html = renderMarkdown(
    '![Evil](search-image:1)',
    [],
    'chat-1',
    [
      {
        img_src: 'javascript:alert(1)',
        source_url: 'https://site.test',
        title: 'Bad',
      },
    ],
  );
  const el = document.createElement('div');
  el.innerHTML = html;
  expect(el.querySelector('figure, img, a')).toBeNull();
});
