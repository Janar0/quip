import { cleanup, fireEvent, render, screen } from '@testing-library/svelte';
import { afterEach, expect, it, vi } from 'vitest';
import DeepResearchProgress from './DeepResearchProgress.svelte';

afterEach(cleanup);

it('keeps Stop retryable while a research cancellation is pending', async () => {
  const onStop = vi.fn();
  render(DeepResearchProgress, {
    props: {
      history: [],
      current: { phase: 'searching' },
      status: 'cancelling',
      onStop,
    },
  });

  const stopButton = screen.getByRole('button', { name: 'research.stopRequested' });
  expect((stopButton as HTMLButtonElement).disabled).toBe(false);
  await fireEvent.click(stopButton);
  expect(onStop).toHaveBeenCalledOnce();
});

it('collapses the running timeline on the first header click', async () => {
  render(DeepResearchProgress, {
    props: {
      history: [{ phase: 'decomposing' }],
      current: { phase: 'decomposing' },
      status: 'running',
    },
  });

  const toggle = screen.getByRole('button', { name: /research\.status\.running/ });
  expect(toggle.getAttribute('aria-expanded')).toBe('true');
  expect(screen.getByText('research.decomposing')).toBeTruthy();

  await fireEvent.click(toggle);
  expect(toggle.getAttribute('aria-expanded')).toBe('false');
  expect(screen.queryByText('research.decomposing')).toBeNull();
});
