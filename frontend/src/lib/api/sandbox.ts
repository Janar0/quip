import { api } from '$lib/api/client';

export interface SandboxFile {
  name: string;
  path: string;
  size: number;
  is_dir: boolean;
}

export async function listFiles(chatId: string, path = '.'): Promise<SandboxFile[]> {
  const res = await api(`/api/sandbox/${chatId}/files?path=${encodeURIComponent(path)}`);
  if (res.ok) {
    const data = await res.json();
    return data.files ?? [];
  }
  return [];
}

export async function uploadFile(chatId: string, file: File): Promise<boolean> {
  const formData = new FormData();
  formData.append('file', file);
  const res = await api(`/api/sandbox/${chatId}/upload`, {
    method: 'POST',
    body: formData,
  });
  return res.ok;
}

export function normalizeSandboxPath(rawPath: string, chatId?: string): string {
  let cleaned = rawPath.trim().replace(/^sandbox:/i, '').replace(/^\/+/, '');
  if (!cleaned) return '';

  cleaned = cleaned
    .split('/')
    .filter(Boolean)
    .map((segment) => {
      try {
        return decodeURIComponent(segment);
      } catch {
        return segment;
      }
    })
    .join('/');

  while (cleaned.startsWith('./')) {
    cleaned = cleaned.slice(2);
  }
  if (cleaned.startsWith('mnt/data/')) {
    cleaned = cleaned.slice('mnt/data/'.length);
  }
  if (chatId && cleaned.startsWith(`workspace/${chatId}/`)) {
    cleaned = cleaned.slice(`workspace/${chatId}/`.length);
  } else if (/^workspace\/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\//i.test(cleaned)) {
    cleaned = cleaned.replace(/^workspace\/[0-9a-f-]+\//i, '');
  } else if (cleaned.startsWith('workspace/')) {
    cleaned = cleaned.slice('workspace/'.length);
  }

  return cleaned.replace(/^\/+/, '');
}

export function encodeSandboxPath(path: string): string {
  return path
    .split('/')
    .filter(Boolean)
    .map((segment) => encodeURIComponent(segment))
    .join('/');
}

export function getFileUrl(chatId: string, path: string): string {
  const normalized = normalizeSandboxPath(path, chatId);
  return `/api/sandbox/${encodeURIComponent(chatId)}/file/${encodeSandboxPath(normalized)}`;
}

function parseContentDispositionFilename(header: string | null): string | null {
  if (!header) return null;
  const utf8Match = header.match(/filename\*\s*=\s*UTF-8''([^;\s]+)/i);
  if (utf8Match?.[1]) {
    try {
      const decoded = decodeURIComponent(utf8Match[1]);
      if (decoded) return decoded.split('/').pop() ?? decoded;
    } catch {
      // fall through to quoted filename
    }
  }
  const plainMatch = header.match(/filename\s*=\s*"([^"]+)"|filename\s*=\s*([^;\s]+)/i);
  const raw = (plainMatch?.[1] ?? plainMatch?.[2] ?? '').trim();
  return raw ? (raw.split('/').pop() ?? raw) : null;
}

export async function downloadSandboxFile(
  chatId: string,
  path: string,
  fallbackFilename?: string,
): Promise<boolean> {
  const normalized = normalizeSandboxPath(path, chatId);
  if (!chatId || !normalized) return false;

  try {
    const res = await api(getFileUrl(chatId, normalized));
    if (!res.ok) return false;

    const blob = await res.blob();
    const headerFilename = parseContentDispositionFilename(res.headers.get('content-disposition'));
    const filename = headerFilename || fallbackFilename || normalized.split('/').pop() || 'download';

    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    return true;
  } catch {
    return false;
  }
}
