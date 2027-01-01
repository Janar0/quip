import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  findPrivateFileUrls,
  inlineHtmlArtifactMedia,
  resolveQuipMediaUrls,
} from './html-artifact';

describe('html-artifact media URL helpers', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('rewrites root-relative /api/images, /api/audio, and CSS url() to absolute origin URLs', () => {
    const raw = `
      <!doctype html>
      <html>
      <head><style>.hero{background-image:url('/api/images/bg-1.webp')}</style></head>
      <body>
        <img src="/api/images/2562a5a9-93ad-4549-982c-0738ff890ca1.jpg" alt="Trump">
        <audio src="/api/audio/track-1.mp3"></audio>
        <img src="https://cdn.example.test/ext.png">
        <img src="/api/images/../secret.png">
      </body>
      </html>
    `;

    const resolved = resolveQuipMediaUrls(raw, 'https://chat.janaro.ru');
    expect(resolved).toContain(
      'src="https://chat.janaro.ru/api/images/2562a5a9-93ad-4549-982c-0738ff890ca1.jpg"',
    );
    expect(resolved).toContain('src="https://chat.janaro.ru/api/audio/track-1.mp3"');
    expect(resolved).toContain("url('https://chat.janaro.ru/api/images/bg-1.webp')");
    expect(resolved).toContain('src="https://cdn.example.test/ext.png"');
    expect(resolved).toContain('src="/api/images/../secret.png"');
  });

  it('detects private /api/files URLs and inlines media as data URIs for standalone exports', async () => {
    const html = '<img src="/api/images/gen-1.jpg"><img src="/api/files/file-42">';
    expect(findPrivateFileUrls(html)).toEqual(['/api/files/file-42']);

    const fetchMock = vi.fn(async (url: RequestInfo | URL) => {
      const path = String(url);
      if (path === '/api/images/gen-1.jpg') {
        return new Response(new Uint8Array([0xff, 0xd8, 0xff]), {
          status: 200,
          headers: { 'content-type': 'image/jpeg' },
        });
      }
      if (path === '/api/files/file-42') {
        return new Response(new Uint8Array([0x89, 0x50, 0x4e, 0x47]), {
          status: 200,
          headers: { 'content-type': 'image/png' },
        });
      }
      return new Response('not found', { status: 404 });
    });
    vi.stubGlobal('fetch', fetchMock);

    // Default (preview): only fetches private /api/files, keeps /api/images as absolute URL
    const forPreview = await inlineHtmlArtifactMedia(html, {
      includePublic: false,
      origin: 'https://chat.janaro.ru',
    });
    expect(forPreview).toContain('src="https://chat.janaro.ru/api/images/gen-1.jpg"');
    expect(forPreview).toMatch(/src="data:image\/png;base64,/);

    // Standalone download: inlines both /api/images and /api/files
    const forDownload = await inlineHtmlArtifactMedia(html, {
      includePublic: true,
      origin: 'https://chat.janaro.ru',
    });
    expect(forDownload).toMatch(/src="data:image\/jpeg;base64,/);
    expect(forDownload).toMatch(/src="data:image\/png;base64,/);
  });
});
