import { describe, expect, it } from 'vitest';
import { existsSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { cwd } from 'node:process';

const read = (rel: string) => readFileSync(resolve(cwd(), rel), 'utf8');

function token(css: string, theme: 'quip-dark' | 'quip-light', name: string): string {
  const blocks = [...css.matchAll(new RegExp(`\\[data-theme=['"]${theme}['"]\\]\\s*\\{([^}]+)\\}`, 'g'))];
  const value = blocks.reverse().map((m) => m[1].match(new RegExp(`${name}:\\s*([^;]+);`))?.[1]?.trim()).find(Boolean);
  if (!value) throw new Error(`Missing ${name} in ${theme}`);
  return value;
}

function contrast(hexA: string, hexB: string): number {
  const lum = (hex: string) => {
    const [r, g, b] = hex.slice(1).match(/.{2}/g)!.map((c) => {
      const v = parseInt(c, 16) / 255;
      return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
    });
    return r * 0.2126 + g * 0.7152 + b * 0.0722;
  };
  const [hi, lo] = [lum(hexA), lum(hexB)].sort((a, b) => b - a);
  return (hi + 0.05) / (lo + 0.05);
}

describe('Variant C tonal design system', () => {
  it('enables Tailwind dark variant on .dark / quip-dark and removes theme-polish.css', () => {
    const appCss = read('src/app.css');
    expect(appCss).toContain('@custom-variant dark');
    expect(appCss).not.toContain('theme-polish.css');
    expect(existsSync(resolve(cwd(), 'src/lib/styles/theme-polish.css'))).toBe(false);
  });

  it('defines opaque Variant C surfaces, halo tokens, --text-scaling: 1, and >= 4.5:1 contrast in both themes', () => {
    const themeCss = read('src/lib/styles/theme.css');
    expect(themeCss).toContain('--text-scaling: 1;');

    for (const [theme, bg, raised] of [
      ['quip-dark', '#0f1012', '#1b1c21'],
      ['quip-light', '#f8f8fa', '#ffffff'],
    ] as const) {
      expect(token(themeCss, theme, '--quip-bg')).toBe(bg);
      expect(token(themeCss, theme, '--quip-bg-raised')).toBe(raised);
      expect(token(themeCss, theme, '--quip-bg-elevated')).toMatch(/^#[0-9a-f]{6}$/i);
      expect(token(themeCss, theme, '--quip-sidebar-bg')).toMatch(/^#[0-9a-f]{6}$/i);
      expect(token(themeCss, theme, '--quip-halo-1')).toBeTruthy();
      expect(token(themeCss, theme, '--quip-halo-2')).toBeTruthy();
      expect(token(themeCss, theme, '--quip-stream-accent')).toBeTruthy();

      expect(contrast(token(themeCss, theme, '--quip-text'), bg)).toBeGreaterThanOrEqual(4.5);
      expect(contrast(token(themeCss, theme, '--quip-text-dim'), raised)).toBeGreaterThanOrEqual(4.5);
      expect(contrast(token(themeCss, theme, '--quip-text-muted'), bg)).toBeGreaterThanOrEqual(4.5);
      expect(contrast(token(themeCss, theme, '--quip-error'), bg)).toBeGreaterThanOrEqual(4.5);
      expect(contrast(token(themeCss, theme, '--quip-success'), bg)).toBeGreaterThanOrEqual(4.5);
      expect(
        contrast(
          token(themeCss, theme, '--quip-btn-primary-text'),
          token(themeCss, theme, '--quip-btn-primary-bg'),
        ),
      ).toBeGreaterThanOrEqual(4.5);
      expect(token(themeCss, theme, '--color-primary-500')).toBeTruthy();
      expect(token(themeCss, theme, '--color-primary-contrast-500')).toBeTruthy();
    }
  });

  it('removes aurora, beta, blur scrims, backdrop-filter chrome, and adds container-query split-pane + opaque .card', () => {
    const componentsCss = read('src/lib/styles/components.css');
    const baseCss = read('src/lib/styles/base.css');
    expect(componentsCss).not.toMatch(/\.quip-aurora|\.quip-grain|\.quip-beta|\.quip-composer-scrim|\.quip-header-scrim/);
    expect(componentsCss).not.toContain('backdrop-filter:');
    expect(baseCss).not.toContain('.ambient-glow');
    expect(baseCss).not.toMatch(/html,\s*body\s*\{[^}]*color-scheme:\s*dark/);
    expect(componentsCss).toContain('.card');
    expect(componentsCss).toContain('.quip-chat-pane');
    expect(componentsCss).toContain('@container chat-pane (min-width: 900px)');
    expect(componentsCss).toContain('.quip-activity-quiet');
    expect(componentsCss).toContain('.quip-start-halo');
    expect(componentsCss).toContain('.quip-composer-shell.is-streaming');
    expect(baseCss).toContain('.quip-thinking-indicator');
    expect(baseCss).toContain('.quip-msg-enter');
  });

  it('removes legacy model pill/picker, anchor clipping, and matches sidebar row action fade', () => {
    const componentsCss = read('src/lib/styles/components.css');
    expect(componentsCss).not.toMatch(/\.quip-model-pill|\.quip-model-picker|position-area:/);
    expect(componentsCss).toContain('.quip-chat-row');
    expect(componentsCss).toContain('.quip-chat-row-actions');
    expect(componentsCss).toContain('var(--quip-row-bg)');
  });

  it('keeps app.html splash and theme.ts theme-color synchronized with Variant C backgrounds and >= 4.5:1 contrast', () => {
    const appHtml = read('src/app.html');
    const themeTs = read('src/lib/stores/theme.ts');
    expect(appHtml).toContain('#0f1012');
    expect(appHtml).toContain('#f8f8fa');
    expect(themeTs).toContain('#0f1012');
    expect(themeTs).toContain('#f8f8fa');

    const lightSpinner = appHtml.match(/\[data-theme='quip-light'\]\s+\.quip-splash-spinner\s*\{([^}]+)\}/)?.[1] ?? '';
    const lightLabel = appHtml.match(/\[data-theme='quip-light'\]\s+\.quip-splash-label\s*\{([^}]+)\}/)?.[1] ?? '';
    const lightArc = lightSpinner.match(/border-top-color:\s*(#[0-9a-f]{6})/i)?.[1];
    const lightText = lightLabel.match(/color:\s*(#[0-9a-f]{6})/i)?.[1];
    expect(lightArc).toBeTruthy();
    expect(lightText).toBeTruthy();
    expect(contrast(lightArc!, '#f8f8fa')).toBeGreaterThanOrEqual(4.5);
    expect(contrast(lightText!, '#f8f8fa')).toBeGreaterThanOrEqual(4.5);

    const darkSpinner = appHtml.match(/(?<!\]\s)\.quip-splash-spinner\s*\{([^}]+)\}/)?.[1] ?? '';
    const darkLabel = appHtml.match(/(?<!\]\s)\.quip-splash-label\s*\{([^}]+)\}/)?.[1] ?? '';
    const darkArc = darkSpinner.match(/border-top-color:\s*(#[0-9a-f]{6})/i)?.[1];
    const darkText = darkLabel.match(/color:\s*(#[0-9a-f]{6})/i)?.[1];
    expect(darkArc).toBeTruthy();
    expect(darkText).toBeTruthy();
    expect(contrast(darkArc!, '#0f1012')).toBeGreaterThanOrEqual(4.5);
    expect(contrast(darkText!, '#0f1012')).toBeGreaterThanOrEqual(4.5);
  });
});
