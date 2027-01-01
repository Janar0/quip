<script lang="ts">
  import { theme } from '$lib/stores/theme';

  let { content, title = '', allowScripts = true }: { content: string; title?: string; allowScripts?: boolean } = $props();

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

  // Inject Variant C theme base styles matching the active app theme
  let themedContent = $derived.by(() => {
    const p = palette;
    const themeCSS = `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src * data: blob:; media-src * data: blob:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'"><style>
      :root { color-scheme: ${p.scheme}; }
      body { background: ${p.bg}; color: ${p.text}; font-family: system-ui, sans-serif; margin: 0; padding: 16px; }
      input, select, button, textarea { color-scheme: ${p.scheme}; background: ${p.controlBg}; color: ${p.text}; border: 1px solid ${p.controlBorder}; border-radius: 6px; padding: 4px 8px; }
      button { cursor: pointer; }
      button:hover { background: ${p.controlHover}; }
    </style>`;
    if (content.includes('</head>')) {
      return content.replace('</head>', themeCSS + '</head>');
    }
    return themeCSS + content;
  });
</script>

<iframe
  srcdoc={themedContent}
  sandbox={allowScripts ? 'allow-scripts allow-downloads' : 'allow-downloads'}
  class="w-full border-0"
  style="min-height: 300px; height: 500px; background: {palette.bg};"
  {title}
></iframe>
