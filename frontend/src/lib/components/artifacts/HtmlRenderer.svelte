<script lang="ts">
  import { theme } from '$lib/stores/theme';
  import {
    findPrivateFileUrls,
    inlineHtmlArtifactMedia,
    resolveQuipMediaUrls,
  } from '$lib/utils/html-artifact';

  let {
    content,
    title = '',
    allowScripts = true,
    fillHeight = false,
  }: { content: string; title?: string; allowScripts?: boolean; fillHeight?: boolean } = $props();

  const PALETTE = {
    dark: {
      scheme: 'dark',
      bg: '#0f1012',
      text: '#f3f3f5',
      controlBg: '#1b1c21',
      controlBorder: 'rgba(255,255,255,0.14)',
      controlHover: '#23252c',
    },
    light: {
      scheme: 'light',
      bg: '#ffffff',
      text: '#121317',
      controlBg: '#f0f1f4',
      controlBorder: 'rgba(15,17,22,0.16)',
      controlHover: '#e9ebef',
    },
  } as const;

  let palette = $derived(PALETTE[$theme]);
  let inlinedContent = $state<{ source: string; resolved: string } | null>(null);

  // If the HTML references authenticated `/api/files/...` uploads, inline them as
  // data URLs so they render inside opaque-origin sandboxed srcdoc iframes.
  $effect(() => {
    const raw = content;
    if (!findPrivateFileUrls(raw).length) {
      inlinedContent = null;
      return;
    }
    let cancelled = false;
    inlineHtmlArtifactMedia(raw, { includePublic: false })
      .then((resolved) => {
        if (!cancelled) inlinedContent = { source: raw, resolved };
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  });

  // Inject CSP + Variant C base defaults BEFORE the page's own <style> so full websites
  // keep their intended theme/margins while plain HTML fragments inherit app colors.
  let themedContent = $derived.by(() => {
    const p = palette;
    const resolvedBody =
      inlinedContent && inlinedContent.source === content
        ? inlinedContent.resolved
        : resolveQuipMediaUrls(content);
    const themeCSS = `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src * data: blob:; media-src * data: blob:; font-src https: data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'"><style>
      :root { color-scheme: ${p.scheme}; }
      body { background: ${p.bg}; color: ${p.text}; font-family: system-ui, sans-serif; margin: 0; padding: 16px; }
      input, select, button, textarea { color-scheme: ${p.scheme}; background: ${p.controlBg}; color: ${p.text}; border: 1px solid ${p.controlBorder}; border-radius: 6px; padding: 4px 8px; }
      button { cursor: pointer; }
      button:hover { background: ${p.controlHover}; }
    </style>`;
    const headOpen = /<head(\s[^>]*)?>/i;
    if (headOpen.test(resolvedBody)) {
      return resolvedBody.replace(headOpen, (match) => match + themeCSS);
    }
    if (resolvedBody.includes('</head>')) {
      return resolvedBody.replace('</head>', themeCSS + '</head>');
    }
    return themeCSS + resolvedBody;
  });
</script>

<iframe
  srcdoc={themedContent}
  sandbox={allowScripts ? 'allow-scripts allow-downloads' : 'allow-downloads'}
  class="w-full border-0 block {fillHeight ? 'h-full' : ''}"
  style={fillHeight
    ? `min-height: 100%; height: 100%; background: ${palette.bg};`
    : `min-height: 300px; height: 500px; background: ${palette.bg};`}
  {title}
></iframe>
