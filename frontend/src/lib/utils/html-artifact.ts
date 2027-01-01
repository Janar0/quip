import { downloadFile, sanitizeFilename } from '$lib/utils/download';

// Matches QUIP root-relative media paths inside HTML attributes (src/href/poster)
// and CSS url(...) declarations. Single-segment filenames prevent path traversal.
const ATTR_MEDIA_RE = /(\b(?:src|href|poster)\s*=\s*)(["'])(\/api\/(?:images|audio|files)\/[A-Za-z0-9._-]+)(\2)/gi;
const CSS_MEDIA_RE = /(url\(\s*)(["']?)(\/api\/(?:images|audio|files)\/[A-Za-z0-9._-]+)(\2\s*\))/gi;
const PRIVATE_FILE_RE = /\/api\/files\/[A-Za-z0-9._-]+/g;
const ANY_QUIP_MEDIA_RE = /\/api\/(?:images|audio|files)\/[A-Za-z0-9._-]+/g;

const MAX_INLINE_BYTES = 8 * 1024 * 1024;

function normalizeOrigin(origin?: string): string {
  const raw = origin ?? (typeof window !== 'undefined' ? window.location.origin : '');
  if (!raw || raw === 'null') return '';
  return raw.replace(/\/+$/, '');
}

function isSafeQuipMediaPath(path: string): boolean {
  return path.startsWith('/api/') && !path.includes('..');
}

/**
 * Rewrite root-relative QUIP media URLs (`/api/images/...`, `/api/audio/...`,
 * `/api/files/...`) to absolute `${origin}/api/...` URLs so sandboxed `srcdoc`
 * iframes and standalone `blob:` tabs can resolve them instead of failing on `about:srcdoc`.
 */
export function resolveQuipMediaUrls(html: string, origin?: string): string {
  const base = normalizeOrigin(origin);
  if (!base || !html.includes('/api/')) return html;

  let out = html.replace(ATTR_MEDIA_RE, (full, prefix, quote, path, endQuote) => {
    if (!isSafeQuipMediaPath(path)) return full;
    return `${prefix}${quote}${base}${path}${endQuote}`;
  });
  out = out.replace(CSS_MEDIA_RE, (full, prefix, quote, path, suffix) => {
    if (!isSafeQuipMediaPath(path)) return full;
    return `${prefix}${quote}${base}${path}${suffix}`;
  });
  return out;
}

/** Return unique `/api/files/...` paths referenced in an HTML artifact. */
export function findPrivateFileUrls(html: string): string[] {
  if (!html.includes('/api/files/')) return [];
  const found = new Set<string>();
  for (const match of html.matchAll(PRIVATE_FILE_RE)) {
    if (isSafeQuipMediaPath(match[0])) found.add(match[0]);
  }
  return [...found];
}

function arrayBufferToBase64(buffer: ArrayBuffer): string {
  const bytes = new Uint8Array(buffer);
  const chunkSize = 0x8000;
  let binary = '';
  for (let i = 0; i < bytes.length; i += chunkSize) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunkSize));
  }
  return btoa(binary);
}

function replaceExactMediaPaths(html: string, replacements: Map<string, string>): string {
  if (!replacements.size) return html;
  let out = html.replace(ATTR_MEDIA_RE, (full, prefix, quote, path, endQuote) => {
    const next = replacements.get(path);
    return next ? `${prefix}${quote}${next}${endQuote}` : full;
  });
  out = out.replace(CSS_MEDIA_RE, (full, prefix, quote, path, suffix) => {
    const next = replacements.get(path);
    return next ? `${prefix}${quote}${next}${suffix}` : full;
  });
  return out;
}

/**
 * Fetch referenced QUIP media files and inline them as `data:` URIs.
 * - When `includePublic` is false (default): only inlines authenticated `/api/files/...`
 *   so private uploads work inside opaque-origin sandboxed iframes while `/api/images/...`
 *   stay fast absolute URLs.
 * - When `includePublic` is true: also inlines `/api/images/...` and `/api/audio/...`
 *   so downloaded `.html` files work completely standalone/offline.
 */
export async function inlineHtmlArtifactMedia(
  html: string,
  options: { includePublic?: boolean; origin?: string } = {},
): Promise<string> {
  if (!html.includes('/api/')) return html;

  const matches = options.includePublic
    ? html.matchAll(ANY_QUIP_MEDIA_RE)
    : html.matchAll(PRIVATE_FILE_RE);
  const paths = new Set<string>();
  for (const m of matches) {
    if (isSafeQuipMediaPath(m[0])) paths.add(m[0]);
  }

  const replacements = new Map<string, string>();
  await Promise.all(
    [...paths].map(async (path) => {
      try {
        const res = await fetch(path, { credentials: 'include' });
        if (!res.ok) return;
        const buffer = await res.arrayBuffer();
        if (buffer.byteLength <= 0 || buffer.byteLength > MAX_INLINE_BYTES) return;
        const mime = (res.headers.get('content-type') || 'application/octet-stream').split(';')[0].trim();
        replacements.set(path, `data:${mime};base64,${arrayBufferToBase64(buffer)}`);
      } catch {
        // Fall back to absolute URL below.
      }
    }),
  );

  const withInlined = replaceExactMediaPaths(html, replacements);
  return resolveQuipMediaUrls(withInlined, options.origin);
}

/** Open an HTML artifact in a full browser tab with working images/media. */
export async function openHtmlArtifactInNewTab(html: string): Promise<boolean> {
  if (typeof window === 'undefined') return false;
  const resolved = findPrivateFileUrls(html).length
    ? await inlineHtmlArtifactMedia(html, { includePublic: false })
    : resolveQuipMediaUrls(html);
  const blob = new Blob([resolved], { type: 'text/html;charset=utf-8' });
  const blobUrl = URL.createObjectURL(blob);
  const opened = window.open(blobUrl, '_blank', 'noopener,noreferrer');
  setTimeout(() => URL.revokeObjectURL(blobUrl), 60_000);
  return opened !== null;
}

/** Download an HTML artifact as a self-contained `.html` file with embedded QUIP images. */
export async function downloadHtmlArtifact(title: string, html: string): Promise<void> {
  const selfContained = await inlineHtmlArtifactMedia(html, { includePublic: true });
  const filename = `${sanitizeFilename(title, 'page')}.html`;
  downloadFile(filename, selfContained, 'text/html;charset=utf-8');
}
