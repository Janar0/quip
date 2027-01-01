import { Marked, type Tokens } from 'marked';
import { writable } from 'svelte/store';
import { getFileUrl, normalizeSandboxPath } from '$lib/api/sandbox';

const marked = new Marked({
  breaks: true,
  gfm: true,
});

const renderer = new marked.Renderer();

// Per-parse render context; set before marked.parse and cleared in finally
let _chatId = '';
let _searchImages: SearchImageLike[] | undefined;

// Lazy-loaded heavy libs — start fetching immediately but don't block initial render
let _hljs: any = null;
let _katex: any = null;

export const hljsLoaded = writable(false);
export const katexLoaded = writable(false);

if (typeof window !== 'undefined') {
  // Defer past first render so these chunks are off the initial critical path
  setTimeout(() => {
    import('highlight.js').then(m => { _hljs = m.default; hljsLoaded.set(true); });
    import('katex').then(m => { _katex = m.default; katexLoaded.set(true); });
    // KaTeX requires its stylesheet for correct glyph metrics/layout
    import('katex/dist/katex.min.css');
  }, 0);
}

export function getHljs() { return _hljs; }

function escapeHtml(value: string): string {
  return value
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function safeUrl(value: string, allowMailto = true): string | null {
  const trimmed = value.trim();
  if (!trimmed || /[\u0000-\u001f\u007f]/.test(trimmed)) return null;
  try {
    const url = new URL(trimmed, 'https://quip.invalid');
    if (url.protocol === 'http:' || url.protocol === 'https:' || (allowMailto && url.protocol === 'mailto:')) {
      return trimmed;
    }
  } catch {
    return null;
  }
  return null;
}

// Escape raw HTML tokens — prevents <style>/<script> injection from model output
// (html:false is broken in marked v17, so we override the renderer directly)
renderer.html = function ({ text }: { text: string }) {
  return escapeHtml(text);
};

// Intercept sandbox: links and turn them into real API download URLs
renderer.link = function ({ href, tokens }: Tokens.Link) {
  const text = this.parser.parseInline(tokens);
  if (href && /^sandbox:/i.test(href.trim())) {
    const normalized = normalizeSandboxPath(href, _chatId);
    if (!_chatId || !normalized) return text;
    const url = getFileUrl(_chatId, normalized);
    return `<a href="${escapeHtml(url)}" target="_blank" rel="noopener" class="prose-link" data-sandbox-chat="${escapeHtml(_chatId)}" data-sandbox-path="${escapeHtml(normalized)}">${text}</a>`;
  }
  const safe = href ? safeUrl(href) : null;
  if (!safe) return text;
  return `<a href="${escapeHtml(safe)}" target="_blank" rel="noopener noreferrer">${text}</a>`;
};

renderer.image = function ({ href, title, text }: { href: string; title?: string | null; text: string }) {
  const trimmedHref = (href ?? '').trim();
  if (trimmedHref.startsWith('search-image:')) {
    const token = trimmedHref.slice('search-image:'.length);
    if (token === 'all') return '';
    const match = /^(\d+)$/.exec(token);
    if (!match) return '';
    const img = _searchImages?.[parseInt(match[1], 10) - 1];
    if (!img || !isSafeUrl(img.img_src)) return '';
    const safeSrc = escapeHtml(img.img_src);
    const safeSource = isSafeUrl(img.source_url) ? escapeHtml(img.source_url) : safeSrc;
    const safeAlt = escapeHtml(text || img.title || '');
    const safeProxy = escapeHtml(buildProxyImageUrl(img.img_src, img.thumbnail_src));
    const caption = (title || text || '').trim();
    const captionHtml = caption ? `<figcaption>${escapeHtml(caption)}</figcaption>` : '';
    return `<figure class="search-float-right"><a href="${safeSource}" target="_blank" rel="noopener noreferrer"><img src="${safeSrc}" alt="${safeAlt}" loading="lazy" referrerpolicy="no-referrer" data-search-image="1" data-proxy-src="${safeProxy}" /></a>${captionHtml}</figure>`;
  }
  const safe = safeUrl(href, false);
  if (!safe) return escapeHtml(text);
  const safeTitle = title ? ` title="${escapeHtml(title)}"` : '';
  return `<img src="${escapeHtml(safe)}" alt="${escapeHtml(text)}"${safeTitle} loading="lazy" />`;
};

// Code blocks with syntax highlighting + copy button
renderer.code = function ({ text, lang }: { text: string; lang?: string }) {
  const escaped = escapeHtml(lang ?? '');
  const copyBtn = `<button class="copy-btn" type="button" data-copy-code aria-label="Copy code">Copy</button>`;
  if (_hljs) {
    const language = lang && _hljs.getLanguage(lang) ? lang : 'plaintext';
    const highlighted = _hljs.highlight(text, { language }).value;
    return `<div class="code-block group relative">
    <div class="code-header flex items-center justify-between px-3 py-1 text-xs">
      <span>${escaped}</span>
      ${copyBtn}
    </div>
    <pre><code class="hljs language-${language}">${highlighted}</code></pre>
  </div>`;
  }
  // hljs not loaded yet — plain text fallback (re-render triggered once loaded)
  const safe = text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  return `<div class="code-block group relative">
    <div class="code-header flex items-center justify-between px-3 py-1 text-xs">
      <span>${escaped}</span>
      ${copyBtn}
    </div>
    <pre><code>${safe}</code></pre>
  </div>`;
};

// Inline code
renderer.codespan = function ({ text }: { text: string }) {
  return `<code class="inline-code">${escapeHtml(text)}</code>`;
};

marked.setOptions({ renderer });

// Placeholder sentinel for KaTeX output: survives marked's HTML-escape pass, gets swapped
// back in renderMarkdown after marked.parse. Format: \u0000KATEX<index>\u0000
const KATEX_PLACEHOLDER_RE = /\u0000KATEX(\d+)\u0000/g;

/** Render KaTeX math expressions. Returns text with placeholders + ordered HTML list.
 *  Placeholders are restored after marked.parse so the KaTeX HTML isn't escaped by the
 *  anti-XSS renderer.html override. */
function renderMath(text: string): { text: string; placeholders: string[] } {
  const placeholders: string[] = [];
  if (!_katex) return { text, placeholders }; // katex not loaded — re-render on load

  const stash = (html: string): string => {
    const i = placeholders.length;
    placeholders.push(html);
    return `\u0000KATEX${i}\u0000`;
  };

  // Block math: $$...$$ or \[...\]
  text = text.replace(/\$\$([\s\S]*?)\$\$/g, (_, math) => {
    try {
      return stash(_katex.renderToString(math.trim(), { displayMode: true, throwOnError: false }));
    } catch {
      return `$$${math}$$`;
    }
  });
  text = text.replace(/\\\[([\s\S]*?)\\\]/g, (_, math) => {
    try {
      return stash(_katex.renderToString(math.trim(), { displayMode: true, throwOnError: false }));
    } catch {
      return `\\[${math}\\]`;
    }
  });

  // Inline math: $...$ (not $$) or \(...\)
  text = text.replace(/\\\(([\s\S]*?)\\\)/g, (_, math) => {
    try {
      return stash(_katex.renderToString(math.trim(), { displayMode: false, throwOnError: false }));
    } catch {
      return `\\(${math}\\)`;
    }
  });
  // $...$ — careful not to match $$ or currency like $100
  text = text.replace(/(?<!\$)\$(?!\$)(.+?)(?<!\$)\$(?!\$)/g, (_, math) => {
    // Skip if it looks like currency ($100, $5.00)
    if (/^\d/.test(math.trim())) return `$${math}$`;
    try {
      return stash(_katex.renderToString(math.trim(), { displayMode: false, throwOnError: false }));
    } catch {
      return `$${math}$`;
    }
  });

  return { text, placeholders };
}

/** Transform text outside tags, links, code and already-rendered math. */
function transformHtmlText(html: string, transform: (text: string) => string): string {
  const protectedTags: string[] = [];
  return html.split(/(<[^>]*>)/g).map((part) => {
    if (part.startsWith('<')) {
      const closing = /^<\/([a-z0-9]+)/i.exec(part);
      if (closing && protectedTags.at(-1) === closing[1].toLowerCase()) protectedTags.pop();
      const opening = /^<([a-z0-9]+)/i.exec(part);
      if (opening) {
        const tag = opening[1].toLowerCase();
        if (['pre', 'code', 'a', 'script', 'style', 'math', 'annotation'].includes(tag) ||
            (tag === 'span' && (protectedTags.includes('span') || /class="katex/.test(part)))) {
          protectedTags.push(tag);
        }
      }
      return part;
    }
    return protectedTags.length ? part : transform(part);
  }).join('');
}

function renderBareLaTeX(html: string): string {
  return _katex ? transformHtmlText(html, processBareLaTeX) : html;
}

function processBareLaTeX(text: string): string {
  // Match LaTeX expressions like \frac{a}{b}, \times, \sqrt{x}, etc.
  return text.replace(
    /(?:\\(?:d?frac|sqrt|sum|prod|int|lim|log|ln|sin|cos|tan)\{[^}]*\}(?:\{[^}]*\})?|\\(?:times|div|pm|mp|cdot|ldots|cdots|leq|geq|neq|approx|equiv|alpha|beta|gamma|delta|epsilon|theta|lambda|mu|pi|sigma|phi|omega|infty|partial|nabla))/g,
    (match) => {
      try {
        return _katex.renderToString(match, { displayMode: false, throwOnError: false });
      } catch {
        return match;
      }
    },
  );
}

function isSafeUrl(url: string): boolean {
  try {
    const u = new URL(url);
    return u.protocol === 'http:' || u.protocol === 'https:';
  } catch {
    return false;
  }
}

/** Primary source info — one authoritative link pinned at the top of a search answer. */
export interface PrimarySourceInfo {
  title: string;
  url: string;
  summary: string;
}

/** Where the model placed search-result images in its answer. */
export type ImageMode = 'top' | 'inline' | 'none';

/** Extracts a leading `> **Primary source:** [Title](URL) — summary` blockquote
 *  from a search answer. Returns the parsed info + the content with the line stripped.
 *  Matches both English and Russian labels. Streaming-safe: only matches complete lines. */
const PRIMARY_SOURCE_RE = /^(?:>\s*)?(?:\*\*)?(?:Primary source|Основной источник|Official link|Официальный сайт)(?:\*\*)?\s*:?\s*\[([^\]]+)\]\(([^)]+)\)(?:\s*[—–:-]\s*(.+))?$/m;

export function extractPrimarySource(text: string): { primarySource: PrimarySourceInfo | null; stripped: string } {
  if (!text) return { primarySource: null, stripped: text };
  const match = text.match(PRIMARY_SOURCE_RE);
  if (!match || match.index === undefined) return { primarySource: null, stripped: text };
  // Skip if the match is inside a fenced code block — avoid XSS via code-fenced markup.
  const fenceStart = text.indexOf('```');
  if (fenceStart >= 0 && match.index > fenceStart) return { primarySource: null, stripped: text };
  const [fullLine, title, url, summary = ''] = match;
  if (!isSafeUrl(url)) return { primarySource: null, stripped: text };
  const stripped = text.replace(fullLine, '').replace(/^\n+/, '');
  return {
    primarySource: { title: title.trim(), url, summary: summary.trim() },
    stripped,
  };
}

export interface SearchImageLike {
  img_src: string;
  thumbnail_src?: string;
  source_url: string;
  title: string;
}

/** Build the authenticated same-origin image proxy URL with optional thumbnail fallback. */
export function buildProxyImageUrl(imgSrc: string, thumbnailSrc?: string): string {
  const params = new URLSearchParams();
  params.set('url', imgSrc);
  if (thumbnailSrc && isSafeUrl(thumbnailSrc) && thumbnailSrc !== imgSrc) {
    params.set('fallback', thumbnailSrc);
  }
  return `/api/proxy/image?${params.toString()}`;
}

const SEARCH_IMAGE_ALL_RE = /!\[[^\]]*\]\(search-image:all\)\n?/g;
const SEARCH_IMAGE_ANY_RE = /!\[[^\]]*\]\(search-image:(?:all|\d+)\)\n?/g;
const SEARCH_IMAGE_INDEX_RE = /!\[[^\]]*\]\(search-image:(\d+)\)/g;

/** Detect whether the model requested a top gallery (`search-image:all`),
 *  inline floating images (`search-image:K`), or neither (auto top gallery).
 *  Leaves valid inline `search-image:K` markers intact so marked's `renderer.image`
 *  renders them safely (never escaping `<figure>` and never triggering in code fences). */
export function detectSearchImageMode(
  text: string,
  searchImages?: SearchImageLike[],
): { text: string; imageMode: ImageMode } {
  if (!text) return { text, imageMode: 'none' };
  const masked = maskCodeBlocksForSourceParsing(text);
  if (!SEARCH_IMAGE_ANY_RE.test(masked.text)) {
    return { text, imageMode: 'none' };
  }
  SEARCH_IMAGE_ANY_RE.lastIndex = 0;

  if (!searchImages?.length) {
    return {
      text: masked.restore(masked.text.replace(SEARCH_IMAGE_ANY_RE, '')),
      imageMode: 'none',
    };
  }

  // Top grid wins over mixed inline markers to prevent duplicate photos.
  if (SEARCH_IMAGE_ALL_RE.test(masked.text)) {
    SEARCH_IMAGE_ALL_RE.lastIndex = 0;
    return {
      text: masked.restore(masked.text.replace(SEARCH_IMAGE_ANY_RE, '')),
      imageMode: 'top',
    };
  }

  let hasValidInline = false;
  for (const match of masked.text.matchAll(SEARCH_IMAGE_INDEX_RE)) {
    const idx = parseInt(match[1], 10) - 1;
    const img = searchImages[idx];
    if (img && isSafeUrl(img.img_src)) {
      hasValidInline = true;
      break;
    }
  }
  if (hasValidInline) {
    return { text, imageMode: 'inline' };
  }

  return {
    text: masked.restore(masked.text.replace(SEARCH_IMAGE_ANY_RE, '')),
    imageMode: 'none',
  };
}

/** Backward-compatible alias for `detectSearchImageMode`. */
export function resolveSearchImagePlaceholders(
  text: string,
  searchImages: SearchImageLike[] | undefined,
): { text: string; imageMode: ImageMode } {
  return detectSearchImageMode(text, searchImages);
}

/** Source info extracted from the Sources section */
export interface SourceInfo {
  num: number;
  title: string;
  url: string;
  domain: string;
}

function safeSourceUrl(value: string): string | null {
  const trimmed = value.trim();
  if (!/^https?:\/\//i.test(trimmed) || /[\\\s\u0000-\u001f\u007f]/.test(trimmed)) return null;
  try {
    const url = new URL(trimmed);
    if (!['http:', 'https:'].includes(url.protocol) || !url.hostname || url.username || url.password) return null;
    return trimmed;
  } catch {
    return null;
  }
}

function decodeStructuredSourceTitle(token: string): string {
  const base64 = token.replace(/-/g, '+').replace(/_/g, '/');
  const padded = base64 + '='.repeat((4 - (base64.length % 4)) % 4);
  const bytes = Uint8Array.from(atob(padded), (character) => character.charCodeAt(0));
  return new TextDecoder('utf-8', { fatal: true }).decode(bytes);
}

function maskCodeBlocksForSourceParsing(content: string): {
  text: string;
  restore: (value: string) => string;
} {
  const codeBlocks: string[] = [];
  const text = content.replace(
    /(^ {0,3}(`{3,}|~{3,})[^\n]*\n[\s\S]*?^ {0,3}\2[^\n]*(?:\n|$)|(`+)[^`]*?\3)/gm,
    (code) => {
      const token = `\u0000SOURCECODE${codeBlocks.length}\u0000`;
      codeBlocks.push(code);
      return token;
    },
  );
  return {
    text,
    restore: (value) => value.replace(/\u0000SOURCECODE(\d+)\u0000/g, (_match, index: string) => codeBlocks[Number(index)] ?? ''),
  };
}

/** Parse a block of `[N] Title - URL` lines into SourceInfo[]. Unparseable
 *  lines are skipped silently — keeps streaming robust when the URL is still
 *  coming in. Lines without [N] prefix are auto-numbered. */
function parseSourcesBlock(block: string): SourceInfo[] {
  const sources: SourceInfo[] = [];
  const seenUrls = new Set<string>();
  for (const line of block.split('\n')) {
    const trimmed = line.trim();
    if (!trimmed) continue;

    let num: number | undefined;
    let title = '';
    let url = '';

    // Search-mode footer metadata uses a URL-safe encoded title so Markdown
    // inside an untrusted search result can never contribute another URL.
    const structured = trimmed.match(/^\[(\d{1,2})\]\s+quip-source-v1:([A-Za-z0-9_-]+)\s+-\s+(https?:\/\/\S+)$/i);
    if (structured) {
      try {
        num = parseInt(structured[1], 10);
        title = decodeStructuredSourceTitle(structured[2]);
        url = structured[3];
      } catch {
        continue;
      }
    }

    // Legacy generated footers put the retrieved URL after the title. Anchor
    // this parse at the end so a URL embedded in Markdown title text cannot
    // override the authoritative trailing result URL.
    const trailingDashUrl = !num && trimmed.match(/^(?:\[(\d{1,2})\]\s*)?(.+?)\s*[-–—]\s*(https?:\/\/\S+)\s*$/);
    if (trailingDashUrl) {
      num = trailingDashUrl[1] ? parseInt(trailingDashUrl[1], 10) : undefined;
      title = trailingDashUrl[2];
      url = trailingDashUrl[3];
    }

    // Format: [N] [Title](URL)
    const mdLink = !num && trimmed.match(/^\[(\d{1,2})\]\s*\[([^\]]+)\]\(([^)]+)\)/);
    if (mdLink) {
      num = parseInt(mdLink[1]);
      title = mdLink[2];
      url = mdLink[3];
    }

    // Format: [N] Title - URL
    if (!num) {
      const dashUrl = trimmed.match(/^\[(\d{1,2})\]\s*(.+?)\s*[-–—]\s*(https?:\/\/\S+)/);
      if (dashUrl) {
        num = parseInt(dashUrl[1]);
        title = dashUrl[2];
        url = dashUrl[3];
      }
    }

    // Format: [N] Title URL (URL at end)
    if (!num) {
      const spaceUrl = trimmed.match(/^\[(\d{1,2})\]\s*(.+?)\s+(https?:\/\/\S+)/);
      if (spaceUrl) {
        num = parseInt(spaceUrl[1]);
        title = spaceUrl[2];
        url = spaceUrl[3];
      }
    }

    // Format: Title - URL  (no [N] prefix, auto-number)
    if (!num) {
      const noNumDash = trimmed.match(/^(.+?)\s*[-–—]\s*(https?:\/\/\S+)/);
      if (noNumDash) {
        title = noNumDash[1];
        url = noNumDash[2];
      }
    }

    // Format: Title URL  (no [N] prefix, space separated, auto-number)
    if (!num) {
      const noNumSpace = trimmed.match(/^(.+?)\s+(https?:\/\/\S+)/);
      if (noNumSpace) {
        title = noNumSpace[1];
        url = noNumSpace[2];
      }
    }

    const safeUrlValue = url ? safeSourceUrl(url) : null;
    if (safeUrlValue) {
      if (!num) num = sources.length + 1;
      let domain = '';
      try {
        domain = new URL(safeUrlValue).hostname.replace(/^www\./, '');
        const parts = domain.split('.');
        if (parts.length > 2) domain = parts.slice(-2).join('.');
      } catch { /* keep empty */ }
      const dedupeKey = new URL(safeUrlValue).href;
      if (seenUrls.has(dedupeKey)) continue;
      seenUrls.add(dedupeKey);
      sources.push({ num, title: title.trim(), url: safeUrlValue, domain });
    }
  }
  return sources;
}

/** Extract sources from markdown content and return cleaned content + source list.
 *
 *  Supports two placements so users get clickable links as early as possible
 *  during streaming:
 *    1. TOP placement (new Perplexity-style prompt): `**Sources:**` block at the
 *       very start of the message, optionally followed by a `---` separator and
 *       then the prose. Extracted as soon as any `[N] Title - URL` line parses.
 *    2. BOTTOM placement (legacy fallback): `\n---\n**Sources:**` footer at end.
 *    3. LOOSE placement (robustness): any `**Sources:**` / `**Источники:**` near
 *       the end of the message, with source lines containing URLs. Handles models
 *       that omit [N] prefixes or the --- separator. */
export function extractSources(content: string): { cleanContent: string; sources: SourceInfo[] } {
  if (!content) return { cleanContent: content, sources: [] };
  const protectedContent = maskCodeBlocksForSourceParsing(content);
  const sourceText = protectedContent.text;

  // TOP placement. Match header + consecutive `[N] ...` lines (no terminator
  // required — works mid-stream before the `---` separator arrives).
  const topPattern = /^\s*\*{0,2}(?:Sources|Источники):?\*{0,2}\s*\n((?:\s*\[\d{1,2}\][^\n]*\n?)+)/i;
  const topMatch = sourceText.match(topPattern);
  if (topMatch && (topMatch.index ?? -1) === 0) {
    const sources = parseSourcesBlock(topMatch[1]);
    if (sources.length > 0) {
      let rest = sourceText.slice(topMatch[0].length);
      // Strip the optional `---` separator + any surrounding blank lines.
      rest = rest.replace(/^\s*---\s*\n?/, '').replace(/^\n+/, '');
      return { cleanContent: protectedContent.restore(rest), sources };
    }
  }

  // BOTTOM placement (legacy). Kept so old messages still render correctly.
  const bottomPattern = /\n---\n\s*\*{0,2}(?:Sources|Источники):?\*{0,2}\s*\n([\s\S]*?)$/i;
  const bottomMatch = sourceText.match(bottomPattern);
  if (bottomMatch) {
    const cleanContent = sourceText.slice(0, bottomMatch.index!).trimEnd();
    const sources = parseSourcesBlock(bottomMatch[1]);
    if (sources.length > 0) return { cleanContent: protectedContent.restore(cleanContent), sources };
  }

  // LOOSE placement: **Sources:** / **Источники:** near the end, lines with URLs.
  // Handles models that omit [N] prefixes or the --- separator.
  const loosePattern = /\n\s*\*{0,2}(?:Sources|Источники):?\*{0,2}\s*\n((?:.*https?:\/\/\S+.*(?:\n|$))+)/gi;
  let looseMatch: RegExpExecArray | null;
  let bestMatch: { index: number; full: string; block: string } | null = null;
  while ((looseMatch = loosePattern.exec(sourceText)) !== null) {
    const idx = looseMatch.index;
    // Prefer match closest to the end of content (likely the real Sources block)
    if (!bestMatch || idx > bestMatch.index) {
      bestMatch = { index: idx, full: looseMatch[0], block: looseMatch[1] };
    }
  }
  if (bestMatch) {
    const sources = parseSourcesBlock(bestMatch.block);
    if (sources.length > 0) {
      const cleanContent = (sourceText.slice(0, bestMatch.index) + sourceText.slice(bestMatch.index + bestMatch.full.length)).trim();
      return { cleanContent: protectedContent.restore(cleanContent), sources };
    }
  }

  return { cleanContent: content, sources: [] };
}

/** Convert [N] or [N, M, K] citation markers to inline source badges.
 *  Handles both single-source (`[1]`) and multi-source (`[1, 2, 3]`)
 *  citations — a single grouped marker expands into N sequential badges. */
function renderCitations(html: string, sources: SourceInfo[]): string {
  const sourceMap = new Map(sources.map((s) => [s.num, s]));

  const renderOne = (n: number): string => {
    const src = sourceMap.get(n);
    if (!src) return `<sup class="citation">[${n}]</sup>`;
    const url = safeUrl(src.url);
    if (!url) return `<sup class="citation">[${n}]</sup>`;
    const escaped = escapeHtml(src.title);
    const domain = encodeURIComponent(src.domain);
    return `<a href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer" class="source-badge" title="${escaped}"><img src="https://www.google.com/s2/favicons?domain=${domain}&amp;sz=32" alt="" /></a>`;
  };

  return transformHtmlText(html, (text) => text.replace(/\[(\d{1,2}(?:\s*,\s*\d{1,2})*)\](?!\()/g, (_full, numsStr: string) => {
    const nums = numsStr
      .split(',')
      .map((s) => parseInt(s.trim(), 10))
      .filter((n) => !Number.isNaN(n));
    return nums.map(renderOne).join('');
  }));
}

export function renderMarkdown(
  text: string,
  sources?: SourceInfo[],
  chatId?: string,
  searchImages?: SearchImageLike[],
): string {
  if (!text) return '';
  _chatId = chatId ?? '';
  _searchImages = searchImages;
  try {
    // Render math before markdown to protect LaTeX from markdown parsing.
    // KaTeX output is stashed behind sentinel placeholders so marked's renderer.html
    // (which escapes raw HTML to block XSS) doesn't escape the trusted KaTeX spans.
    const code: string[] = [];
    const protectedText = text.replace(/(^ {0,3}(`{3,}|~{3,})[^\n]*\n[\s\S]*?^ {0,3}\2[^\n]*(?:\n|$)|(`+)[^`]*?\3)/gm, (value) => {
      code.push(value);
      return `\u0000CODE${code.length - 1}\u0000`;
    });
    const math = renderMath(protectedText);
    const mathText = math.text.replace(/\u0000CODE(\d+)\u0000/g, (_, index) => code[Number(index)] ?? '');
    const placeholders = math.placeholders;
    let html = marked.parse(mathText) as string;
    // Restore KaTeX HTML now that marked is done escaping raw HTML tokens.
    if (placeholders.length) {
      html = html.replace(KATEX_PLACEHOLDER_RE, (_, i) => placeholders[Number(i)] ?? '');
    }
    // Catch any bare LaTeX that survived markdown parsing
    html = renderBareLaTeX(html);
    // Style citation markers (with source badges if available)
    html = renderCitations(html, sources ?? []);
    return html;
  } finally {
    _chatId = '';
    _searchImages = undefined;
  }
}
