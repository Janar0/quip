import { cleanup, render, waitFor } from '@testing-library/svelte';
import { mount, unmount } from 'svelte';
import { afterEach, describe, expect, it, vi } from 'vitest';
import * as widgetsStore from '$lib/stores/widgets';
import { setTheme } from '$lib/stores/theme';
import WidgetCard from './WidgetCard.svelte';
import { NATIVE_WIDGETS } from './widgets';
import { safeWidgetUrl } from './widgets/url';

afterEach(() => {
  cleanup();
  widgetsStore.widgetTemplates.set({});
  widgetsStore.widgetTemplatesLoaded.set(false);
  delete NATIVE_WIDGETS.mock_native;
  setTheme('dark');
  vi.restoreAllMocks();
});

function extractWidgetId(srcdoc: string): string {
  const match = srcdoc.match(/var id = "([^"]+)"/);
  expect(match?.[1]).toBeTruthy();
  return match![1];
}

describe('safeWidgetUrl', () => {
  it('allows http/https and optionally same-origin generated images only', () => {
    expect(safeWidgetUrl('https://example.com/page')).toBe('https://example.com/page');
    expect(safeWidgetUrl('http://example.com/a?b=1')).toBe('http://example.com/a?b=1');
    expect(safeWidgetUrl('javascript:alert(1)')).toBeNull();
    expect(safeWidgetUrl('data:text/html,<script>alert(1)</script>')).toBeNull();
    expect(safeWidgetUrl('//evil.example/x')).toBeNull();
    expect(safeWidgetUrl('/api/images/abc-123.png')).toBeNull();
    expect(safeWidgetUrl('/api/images/abc-123.png', true)).toBe('/api/images/abc-123.png');
    expect(safeWidgetUrl('/api/images/../secret', true)).toBeNull();
    expect(safeWidgetUrl('/api/images/foo/bar.png', true)).toBeNull();
    expect(safeWidgetUrl(null)).toBeNull();
  });
});

describe('WidgetCard', () => {
  it('renders custom widget in hardened sandboxed iframe with title header, CSP, theme vars, and tag escaping', async () => {
    const { container } = render(WidgetCard, {
      props: {
        templateName: 'custom',
        data: {
          title: '<b>BMI Calc</b>',
          html: '<div id="out">Ready</div>',
          css: '.x{color:var(--quip-text)}</style><script>alert(1)</script>',
          js: 'const s = "</script><b>bad</b>";',
        },
      },
    });

    expect(container.textContent).toContain('<b>BMI Calc</b>');
    expect(container.querySelector('.widget-custom-header b')).toBeNull();

    const iframe = container.querySelector('iframe');
    expect(iframe).not.toBeNull();
    expect(iframe?.getAttribute('sandbox')).toBe(
      'allow-scripts allow-popups allow-popups-to-escape-sandbox',
    );
    expect(iframe?.getAttribute('sandbox')).not.toContain('allow-same-origin');
    expect(iframe?.getAttribute('sandbox')).not.toContain('allow-downloads');

    const srcdoc = iframe?.getAttribute('srcdoc') ?? '';
    expect(srcdoc).toContain(
      "default-src 'none'; img-src * data: blob:; media-src * data: blob:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'",
    );
    expect(srcdoc).toContain('color-scheme: dark;');
    expect(srcdoc).toContain('--quip-bg:');
    expect(srcdoc).toContain('--quip-bg-raised:');
    expect(srcdoc).toContain('--quip-text:');
    expect(srcdoc).toContain('--quip-radius:');
    expect(srcdoc).toContain('<\\/style>');
    expect(srcdoc).toContain('<\\/script>');
    expect(srcdoc).not.toContain('</style><script>alert(1)');

    setTheme('light');
    await waitFor(() => {
      const updatedDoc = iframe?.getAttribute('srcdoc') ?? '';
      expect(updatedDoc).toContain('color-scheme: light;');
    });
  });

  it('validates postMessage source and nonce and clamps height to [80, 900]', async () => {
    const { container } = render(WidgetCard, {
      props: {
        templateName: 'custom',
        data: { html: '<div style="height:300px">Box</div>' },
      },
    });

    const iframe = container.querySelector('iframe')!;
    const widgetId = extractWidgetId(iframe.getAttribute('srcdoc') ?? '');

    window.dispatchEvent(
      new MessageEvent('message', {
        source: window,
        data: { type: 'quip-widget-resize', id: widgetId, height: 420 },
      }),
    );
    await waitFor(() => {
      expect(iframe.style.height).not.toBe('420px');
    });

    window.dispatchEvent(
      new MessageEvent('message', {
        source: iframe.contentWindow,
        data: { type: 'quip-widget-resize', id: 'wrong-nonce', height: 420 },
      }),
    );
    await waitFor(() => {
      expect(iframe.style.height).not.toBe('420px');
    });

    window.dispatchEvent(
      new MessageEvent('message', {
        source: iframe.contentWindow,
        data: { type: 'quip-widget-resize', id: widgetId, height: 420 },
      }),
    );
    await waitFor(() => {
      expect(iframe.style.height).toBe('420px');
    });

    window.dispatchEvent(
      new MessageEvent('message', {
        source: iframe.contentWindow,
        data: { type: 'quip-widget-resize', id: widgetId, height: 20 },
      }),
    );
    await waitFor(() => {
      expect(iframe.style.height).toBe('80px');
    });

    window.dispatchEvent(
      new MessageEvent('message', {
        source: iframe.contentWindow,
        data: { type: 'quip-widget-resize', id: widgetId, height: 5000 },
      }),
    );
    await waitFor(() => {
      expect(iframe.style.height).toBe('900px');
    });
  });

  it('calls loadWidgetTemplates lazily once when rendering an admin template before templates are loaded', async () => {
    const loadSpy = vi.spyOn(widgetsStore, 'loadWidgetTemplates').mockResolvedValue(undefined);
    const { container } = render(WidgetCard, {
      props: {
        templateName: 'admin_card',
        data: { label: 'Hello' },
      },
    });

    await waitFor(() => {
      expect(loadSpy).toHaveBeenCalledTimes(1);
    });
    expect(container.querySelector('iframe')).toBeNull();
  });

  it('renders native widget directly without an iframe when registered in NATIVE_WIDGETS', () => {
    const FakeNative = (anchor: HTMLElement | Text, props: { data: Record<string, unknown> }) => {
      const node = document.createElement('div');
      node.className = 'native-stub';
      node.textContent = String(props.data.label ?? '');
      anchor.parentNode?.insertBefore(node, anchor);
      return {
        destroy() {
          node.remove();
        },
      };
    };
    NATIVE_WIDGETS.mock_native = FakeNative as unknown as (typeof NATIVE_WIDGETS)[string];

    const host = document.createElement('div');
    document.body.appendChild(host);
    const instance = mount(WidgetCard, {
      target: host,
      props: {
        templateName: 'mock_native',
        data: { label: 'Native OK' },
      },
    });

    expect(host.querySelector('iframe')).toBeNull();
    expect(host.querySelector('.native-stub')?.textContent).toBe('Native OK');

    unmount(instance);
    host.remove();
  });

  it('ignores inherited prototype keys when looking up NATIVE_WIDGETS and renders admin template', () => {
    widgetsStore.widgetTemplatesLoaded.set(true);
    widgetsStore.widgetTemplates.set({
      admin_demo: {
        id: 'admin_demo',
        name: 'Admin Demo',
        template_html: '<div class="adm">{{label}}</div>',
        template_css: '.adm{color:green}</style><script>bad()</script>',
      },
    });

    const protoResult = render(WidgetCard, {
      props: { templateName: 'constructor', data: { label: 'Nope' } },
    });
    expect(protoResult.container.textContent).toContain('not found');
    cleanup();

    const adminResult = render(WidgetCard, {
      props: { templateName: 'admin_demo', data: { label: 'Rendered' } },
    });
    const iframe = adminResult.container.querySelector('iframe');
    expect(iframe).not.toBeNull();
    const srcdoc = iframe?.getAttribute('srcdoc') ?? '';
    expect(srcdoc).toContain('Rendered');
    expect(srcdoc).toContain('<\\/style>');
    expect(srcdoc).not.toContain('</style><script>bad()');
  });
});
