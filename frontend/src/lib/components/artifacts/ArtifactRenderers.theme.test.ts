import { cleanup, render, waitFor } from '@testing-library/svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { setTheme } from '$lib/stores/theme';

const chartMocks = vi.hoisted(() => {
  const destroy = vi.fn();
  const instances: Array<{ config: Record<string, any>; destroy: ReturnType<typeof vi.fn> }> = [];
  class MockChart {
    static register = vi.fn();
    config: Record<string, any>;
    destroy = vi.fn(() => destroy());
    constructor(_canvas: HTMLCanvasElement, config: Record<string, any>) {
      this.config = config;
      instances.push(this);
    }
  }
  return { Chart: MockChart, registerables: [], instances, destroy };
});

vi.mock('chart.js', () => ({
  Chart: chartMocks.Chart,
  registerables: chartMocks.registerables,
}));

const mermaidMocks = vi.hoisted(() => {
  const initialize = vi.fn();
  const render = vi.fn();
  return { initialize, render };
});

vi.mock('mermaid', () => ({
  default: {
    initialize: mermaidMocks.initialize,
    render: mermaidMocks.render,
  },
}));

import HtmlRenderer from './HtmlRenderer.svelte';
import ChartRenderer from './ChartRenderer.svelte';
import MermaidRenderer from './MermaidRenderer.svelte';

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((res) => {
    resolve = res;
  });
  return { promise, resolve };
}

describe('Artifact renderers live theme reactivity', () => {
  beforeEach(() => {
    setTheme('dark');
    chartMocks.instances.length = 0;
    chartMocks.destroy.mockClear();
    chartMocks.Chart.register.mockClear();
    mermaidMocks.initialize.mockClear();
    mermaidMocks.render.mockReset();
  });

  afterEach(() => {
    cleanup();
    setTheme('dark');
  });

  it('updates HtmlRenderer srcdoc and iframe background when switching dark to light', async () => {
    const { container } = render(HtmlRenderer, {
      props: { content: '<p>Hello</p>', title: 'Demo HTML' },
    });

    const iframe = container.querySelector('iframe');
    expect(iframe).not.toBeNull();
    expect(iframe?.getAttribute('srcdoc')).toContain('#0f1012');
    expect(iframe?.getAttribute('srcdoc')).toContain('color-scheme: dark');

    setTheme('light');
    await waitFor(() => {
      const updated = iframe?.getAttribute('srcdoc') ?? '';
      expect(updated).toContain('#ffffff');
      expect(updated).toContain('color-scheme: light');
    });
  });

  it('destroys and rebuilds ChartRenderer with Light colors on theme switch and destroys on unmount', async () => {
    const { unmount } = render(ChartRenderer, {
      props: {
        data: {
          chartType: 'bar',
          labels: ['Q1', 'Q2'],
          datasets: [{ label: 'Revenue', data: [10, 20] }],
        },
      },
    });

    await waitFor(() => {
      expect(chartMocks.instances).toHaveLength(1);
    });
    const darkChart = chartMocks.instances[0];
    const darkTickColor = darkChart.config.options.scales.x.ticks.color;
    const darkGridColor = darkChart.config.options.scales.x.grid.color;

    setTheme('light');
    await waitFor(() => {
      expect(darkChart.destroy).toHaveBeenCalledTimes(1);
      expect(chartMocks.instances).toHaveLength(2);
    });
    const lightChart = chartMocks.instances[1];
    expect(lightChart.config.options.scales.x.ticks.color).not.toBe(darkTickColor);
    expect(lightChart.config.options.scales.x.grid.color).not.toBe(darkGridColor);
    expect(lightChart.config.options.scales.x.ticks.color).toBe('#606472');
    expect(lightChart.config.options.scales.x.grid.color).toBe('rgba(15, 17, 22, 0.09)');

    unmount();
    expect(lightChart.destroy).toHaveBeenCalledTimes(1);
  });

  it('discards stale MermaidRenderer dark output when light render finishes first', async () => {
    const darkDeferred = deferred<{ svg: string }>();
    const lightDeferred = deferred<{ svg: string }>();

    mermaidMocks.render
      .mockReturnValueOnce(darkDeferred.promise)
      .mockReturnValueOnce(lightDeferred.promise);

    const { container } = render(MermaidRenderer, {
      props: { content: 'flowchart LR; A --> B' },
    });

    await waitFor(() => {
      expect(mermaidMocks.render).toHaveBeenCalledTimes(1);
    });

    setTheme('light');
    await waitFor(() => {
      expect(mermaidMocks.render).toHaveBeenCalledTimes(2);
    });

    lightDeferred.resolve({ svg: '<svg data-theme="light"><text>Light</text></svg>' });
    await waitFor(() => {
      expect(container.querySelector('svg[data-theme="light"]')).not.toBeNull();
    });

    darkDeferred.resolve({ svg: '<svg data-theme="dark"><text>Dark</text></svg>' });
    await Promise.resolve();
    await new Promise((resolve) => setTimeout(resolve, 20));

    expect(container.querySelector('svg[data-theme="light"]')).not.toBeNull();
    expect(container.querySelector('svg[data-theme="dark"]')).toBeNull();
    expect(mermaidMocks.initialize).toHaveBeenNthCalledWith(
      1,
      expect.objectContaining({ theme: 'dark' }),
    );
    expect(mermaidMocks.initialize).toHaveBeenNthCalledWith(
      2,
      expect.objectContaining({ theme: 'default' }),
    );
  });

  it('recovers from a failed MermaidRenderer render when content updates to valid Mermaid', async () => {
    mermaidMocks.render
      .mockRejectedValueOnce(new Error('Syntax error in v1'))
      .mockResolvedValueOnce({ svg: '<svg data-version="v2"><text>Valid v2</text></svg>' });

    const { container, rerender } = render(MermaidRenderer, {
      props: { content: 'invalid mermaid %%%' },
    });

    await waitFor(() => {
      expect(container.textContent).toContain('Mermaid render error');
    });

    await rerender({ content: 'flowchart LR; A --> B' });

    await waitFor(() => {
      expect(container.querySelector('svg[data-version="v2"]')).not.toBeNull();
    });
    expect(container.textContent).not.toContain('Mermaid render error');
    expect(mermaidMocks.render).toHaveBeenCalledTimes(2);
  });
});
