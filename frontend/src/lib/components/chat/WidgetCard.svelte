<script lang="ts">
  import Mustache from 'mustache';
  import { theme, type ThemeName } from '$lib/stores/theme';
  import {
    loadWidgetTemplates,
    widgetTemplates,
    widgetTemplatesLoaded,
  } from '$lib/stores/widgets';
  import { NATIVE_WIDGETS, type NativeWidgetComponent } from './widgets';

  let { templateName, data }: { templateName: string; data: Record<string, unknown> } = $props();

  const CSP =
    "default-src 'none'; img-src * data: blob:; media-src * data: blob:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'";
  const SANDBOX = 'allow-scripts allow-popups allow-popups-to-escape-sandbox';
  const MIN_HEIGHT = 80;
  const MAX_HEIGHT = 900;

  const THEME_FALLBACKS: Record<ThemeName, Array<[string, string]>> = {
    dark: [
      ['--quip-bg', '#0a0a0a'],
      ['--quip-bg-raised', 'rgba(30, 30, 34, 0.55)'],
      ['--quip-text', '#f5f5f5'],
      ['--quip-text-dim', '#a3a3a3'],
      ['--quip-text-muted', '#a1a1aa'],
      ['--quip-border', 'rgba(255, 255, 255, 0.08)'],
      ['--quip-hover', 'rgba(255, 255, 255, 0.05)'],
      ['--quip-link', '#c4c8d2'],
      ['--quip-success', '#4ade80'],
      ['--quip-warning', '#fbbf24'],
      ['--quip-error', '#f87171'],
      ['--quip-radius', '0.75rem'],
      ['--quip-glass-bg', 'rgba(22, 22, 26, 0.42)'],
      ['--quip-glass-border', 'rgba(255, 255, 255, 0.07)'],
    ],
    light: [
      ['--quip-bg', '#f7f7f8'],
      ['--quip-bg-raised', 'rgba(255, 255, 255, 0.7)'],
      ['--quip-text', '#0f0f12'],
      ['--quip-text-dim', '#5a5d66'],
      ['--quip-text-muted', '#626672'],
      ['--quip-border', 'rgba(10, 10, 14, 0.08)'],
      ['--quip-hover', 'rgba(10, 10, 14, 0.04)'],
      ['--quip-link', '#4b4f5a'],
      ['--quip-success', '#166534'],
      ['--quip-warning', '#a16207'],
      ['--quip-error', '#b91c1c'],
      ['--quip-radius', '0.75rem'],
      ['--quip-glass-bg', 'rgba(255, 255, 255, 0.55)'],
      ['--quip-glass-border', 'rgba(10, 10, 14, 0.08)'],
    ],
  };

  const widgetId =
    typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
      ? crypto.randomUUID()
      : `quip-w-${Math.random().toString(36).slice(2)}-${Date.now()}`;

  let iframeEl = $state<HTMLIFrameElement | null>(null);
  let iframeHeight = $state(180);
  let requestedTemplates = false;

  const NativeWidget = $derived<NativeWidgetComponent | null>(
    Object.hasOwn(NATIVE_WIDGETS, templateName) ? NATIVE_WIDGETS[templateName] : null,
  );
  const isCustom = $derived(templateName === 'custom');
  const customTitle = $derived(
    isCustom && typeof data?.title === 'string' ? data.title.trim() : '',
  );
  const adminTemplate = $derived(
    !NativeWidget && !isCustom && Object.hasOwn($widgetTemplates, templateName)
      ? $widgetTemplates[templateName]
      : undefined,
  );

  $effect(() => {
    if (!NativeWidget && !isCustom && !$widgetTemplatesLoaded && !requestedTemplates) {
      requestedTemplates = true;
      void loadWidgetTemplates();
    }
  });

  function escapeStyleClose(css: string): string {
    return css.replace(/<\/(style)/gi, '<\\/$1');
  }

  function escapeScriptClose(js: string): string {
    return js.replace(/<\/(script)/gi, '<\\/$1');
  }

  function buildThemeCss(activeTheme: ThemeName): string {
    const computed =
      typeof window !== 'undefined' ? getComputedStyle(document.documentElement) : null;
    const decls = THEME_FALLBACKS[activeTheme].map(([name, fallback]) => {
      const value = computed?.getPropertyValue(name).trim() || fallback;
      return `${name}: ${value};`;
    });
    return `:root { color-scheme: ${activeTheme}; ${decls.join(' ')} }`;
  }

  function buildResizeScript(id: string): string {
    return `(function(){
  var id = ${JSON.stringify(id)};
  var target = document.querySelector('.widget-card') || document.body;
  var last = 0;
  function report(){
    var h = Math.ceil(Math.max(
      target ? target.getBoundingClientRect().height : 0,
      target ? target.scrollHeight : 0,
      target ? 0 : (document.body ? document.body.scrollHeight : 0)
    ));
    if (!h || h === last) return;
    last = h;
    window.parent.postMessage({ type: 'quip-widget-resize', id: id, height: h }, '*');
  }
  if (typeof ResizeObserver !== 'undefined') {
    var ro = new ResizeObserver(report);
    if (target) ro.observe(target);
    if (document.body && document.body !== target) ro.observe(document.body);
  }
  window.addEventListener('load', report);
  setTimeout(report, 0);
  setTimeout(report, 100);
  report();
})();`;
  }

  function buildSrcdoc(
    bodyHtml: string,
    rawCss: string,
    rawJs: string,
    activeTheme: ThemeName,
    customPadding: boolean,
  ): string {
    const themeCss = escapeStyleClose(buildThemeCss(activeTheme));
    const safeCss = escapeStyleClose(rawCss);
    const basePadding = customPadding ? 'padding:0.875rem 1rem;' : '';
    const customScript = rawJs.trim() ? `<script>${escapeScriptClose(rawJs)}<\/script>` : '';
    const resizeScript = `<script>${escapeScriptClose(buildResizeScript(widgetId))}<\/script>`;

    return `<!doctype html><html><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="${CSP}"><style>${themeCss}*{box-sizing:border-box}html,body{margin:0;padding:0;background:transparent;color:var(--quip-text);font-family:'Inter',system-ui,-apple-system,sans-serif;font-size:14px;line-height:1.5}a{color:var(--quip-link)}button,input,select,textarea{font:inherit;color:var(--quip-text);background:var(--quip-bg-raised);border:1px solid var(--quip-border);border-radius:calc(var(--quip-radius) * 0.65);padding:0.4rem 0.65rem}button{cursor:pointer}button:hover{background:var(--quip-hover)}.widget-card{overflow:hidden;${basePadding}}${safeCss}</style></head><body><div class="widget-card"><script>const root=document.querySelector('.widget-card');<\/script>${bodyHtml}</div>${customScript}${resizeScript}</body></html>`;
  }

  let renderResult = $derived.by((): { srcdoc: string | null; status: string | null } => {
    if (NativeWidget) return { srcdoc: null, status: null };
    const activeTheme = $theme;

    if (isCustom) {
      const html = typeof data?.html === 'string' ? data.html : '';
      const css = typeof data?.css === 'string' ? data.css : '';
      const js = typeof data?.js === 'string' ? data.js : '';
      return {
        srcdoc: buildSrcdoc(html, css, js, activeTheme, true),
        status: null,
      };
    }

    if (!adminTemplate) {
      if (!$widgetTemplatesLoaded) {
        return { srcdoc: null, status: 'Loading widget…' };
      }
      return { srcdoc: null, status: `Widget "${templateName}" not found` };
    }

    try {
      const body = Mustache.render(adminTemplate.template_html, data ?? {});
      const css = adminTemplate.template_css ?? '';
      return {
        srcdoc: buildSrcdoc(body, css, '', activeTheme, false),
        status: null,
      };
    } catch {
      return { srcdoc: null, status: 'Template render error' };
    }
  });

  function handleMessage(event: MessageEvent) {
    if (!iframeEl || event.source !== iframeEl.contentWindow) return;
    const payload = event.data;
    if (!payload || typeof payload !== 'object') return;
    if (payload.type !== 'quip-widget-resize') return;
    if (payload.id !== widgetId) return;
    if (typeof payload.height !== 'number' || !Number.isFinite(payload.height)) return;
    iframeHeight = Math.max(MIN_HEIGHT, Math.min(MAX_HEIGHT, Math.ceil(payload.height)));
  }
</script>

<svelte:window onmessage={handleMessage} />

{#if NativeWidget}
  <NativeWidget {data} />
{:else if renderResult.srcdoc}
  {#if isCustom}
    <div
      class="widget-custom-shell my-1 overflow-hidden rounded-xl border"
      style="background: var(--quip-bg-raised); border-color: var(--quip-border);"
    >
      {#if customTitle}
        <div
          class="widget-custom-header px-4 py-2.5 text-[13px] font-semibold border-b"
          style="color: var(--quip-text); border-color: var(--quip-border);"
        >
          {customTitle}
        </div>
      {/if}
      <iframe
        bind:this={iframeEl}
        srcdoc={renderResult.srcdoc}
        sandbox={SANDBOX}
        title={customTitle || 'Custom widget'}
        class="widget-frame block w-full overflow-hidden border-0"
        style="height: {iframeHeight}px"
      ></iframe>
    </div>
  {:else}
    <iframe
      bind:this={iframeEl}
      srcdoc={renderResult.srcdoc}
      sandbox={SANDBOX}
      title={templateName}
      class="widget-card block w-full overflow-hidden border-0 my-1"
      style="height: {iframeHeight}px"
    ></iframe>
  {/if}
{:else if renderResult.status}
  <div
    class="my-1 rounded-xl border px-3 py-2.5 text-xs"
    style="background: var(--quip-bg-raised); border-color: var(--quip-border); color: var(--quip-text-muted);"
  >
    {renderResult.status}
  </div>
{/if}
