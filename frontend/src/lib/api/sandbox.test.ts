import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { downloadSandboxFile, encodeSandboxPath, getFileUrl, normalizeSandboxPath } from './sandbox';

describe('sandbox URL helpers', () => {
  it('normalizes legacy and scheme-prefixed sandbox paths', () => {
    expect(normalizeSandboxPath('sandbox:/mnt/data/report.docx', 'chat-1')).toBe('report.docx');
    expect(
      normalizeSandboxPath('sandbox:/mnt/data/%D0%9F%D0%BE%D0%B4%D0%B3%D0%BE%D1%82%D0%BE%D0%B2%D0%BA%D0%B0%20%D0%BA%20%D0%BA%D0%BE%D0%BD%D1%82%D1%80%D0%BE%D0%BB%D1%8C%D0%BD%D0%BE%D0%B9.docx', 'chat-1'),
    ).toBe('Подготовка к контрольной.docx');
    expect(normalizeSandboxPath('sandbox:/workspace/chat-1/sub/file.pdf', 'chat-1')).toBe('sub/file.pdf');
    expect(normalizeSandboxPath('sandbox:/data/output.csv', 'chat-1')).toBe('data/output.csv');
    expect(normalizeSandboxPath('sandbox:///', 'chat-1')).toBe('');
  });

  it('encodes path segments without escaping slashes', () => {
    expect(encodeSandboxPath('sub dir/Мой файл.docx')).toBe('sub%20dir/%D0%9C%D0%BE%D0%B9%20%D1%84%D0%B0%D0%B9%D0%BB.docx');
    expect(getFileUrl('chat-1', 'sandbox:/mnt/data/sub/Мой файл.docx')).toBe(
      '/api/sandbox/chat-1/file/sub/%D0%9C%D0%BE%D0%B9%20%D1%84%D0%B0%D0%B9%D0%BB.docx',
    );
  });
});

describe('downloadSandboxFile', () => {
  const originalFetch = globalThis.fetch;
  const originalCreateObjectURL = URL.createObjectURL;
  const originalRevokeObjectURL = URL.revokeObjectURL;

  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    globalThis.fetch = originalFetch;
    URL.createObjectURL = originalCreateObjectURL;
    URL.revokeObjectURL = originalRevokeObjectURL;
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it('refreshes auth on 401 and downloads using RFC 5987 filename', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response(null, { status: 401 }))
      .mockResolvedValueOnce(new Response('{}', { status: 200 }))
      .mockResolvedValueOnce(
        new Response(new Blob(['hello']), {
          status: 200,
          headers: {
            'Content-Disposition':
              "attachment; filename=\"download.docx\"; filename*=UTF-8''%D0%A4%D0%B0%D0%B9%D0%BB.docx",
          },
        }),
      );
    globalThis.fetch = fetchMock as unknown as typeof fetch;
    URL.createObjectURL = vi.fn(() => 'blob:mock-url');
    URL.revokeObjectURL = vi.fn();

    const anchorClick = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
    const appendSpy = vi.spyOn(document.body, 'appendChild');

    const ok = await downloadSandboxFile('chat-1', 'sandbox:/mnt/data/Файл.docx');

    expect(ok).toBe(true);
    expect(fetchMock).toHaveBeenCalledTimes(3);
    expect(fetchMock.mock.calls[1][0]).toBe('/api/auth/refresh');
    expect(anchorClick).toHaveBeenCalledTimes(1);
    const createdAnchor = appendSpy.mock.calls[0][0] as HTMLAnchorElement;
    expect(createdAnchor.download).toBe('Файл.docx');

    vi.advanceTimersByTime(1000);
    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:mock-url');
  });

  it('returns false cleanly on 404', async () => {
    globalThis.fetch = vi.fn().mockResolvedValueOnce(new Response('Not found', { status: 404 })) as unknown as typeof fetch;

    const ok = await downloadSandboxFile('chat-1', 'missing.docx');

    expect(ok).toBe(false);
  });
});
