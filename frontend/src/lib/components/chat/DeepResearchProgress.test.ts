import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/svelte';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import DeepResearchProgress from './DeepResearchProgress.svelte';

const { mockSteerChatRun, mockToastSuccess, mockToastError } = vi.hoisted(() => ({
  mockSteerChatRun: vi.fn(),
  mockToastSuccess: vi.fn(),
  mockToastError: vi.fn(),
}));

vi.mock('$lib/api/chat-runs', () => ({
  steerChatRun: mockSteerChatRun,
}));

vi.mock('svelte-sonner', () => ({
  toast: {
    success: mockToastSuccess,
    error: mockToastError,
  },
}));

beforeEach(() => {
  mockSteerChatRun.mockReset();
  mockToastSuccess.mockReset();
  mockToastError.mockReset();
});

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

it('renders live sub-agent cards with expandable progress and output', async () => {
  const longDetail = 'Searching primary benchmark papers and extracting table rows for 2026.';
  const longResult = 'Completed statistical analysis across 12 datasets with p < 0.01.';
  render(DeepResearchProgress, {
    props: {
      history: [{ phase: 'searching' }],
      current: { phase: 'searching' },
      status: 'running',
      subagents: {
        'agent-1': {
          task_id: 'agent-1',
          kind: 'search',
          status: 'running',
          goal: 'Gather benchmark papers',
          detail: longDetail,
        },
        'agent-2': {
          task_id: 'agent-2',
          kind: 'sandbox',
          status: 'done',
          goal: 'Analyze CSV results',
          result: longResult,
        },
      },
    },
  });

  expect(screen.getByText('Gather benchmark papers')).toBeTruthy();
  expect(screen.getByText('Analyze CSV results')).toBeTruthy();
  expect(screen.getByText('research.subAgentRunning')).toBeTruthy();
  expect(screen.getByText('research.subAgentDone')).toBeTruthy();

  const searchCard = screen.getByRole('button', { name: /Gather benchmark papers/ });
  await fireEvent.click(searchCard);
  expect(screen.getByText(longDetail)).toBeTruthy();

  const sandboxCard = screen.getByRole('button', { name: /Analyze CSV results/ });
  await fireEvent.click(sandboxCard);
  expect(screen.getByText(longResult)).toBeTruthy();
});

it('renders steering steps in the timeline', () => {
  render(DeepResearchProgress, {
    props: {
      history: [{ phase: 'steering', detail: 'Focus on 2026 benchmarks' }],
      current: { phase: 'steering', detail: 'Focus on 2026 benchmarks' },
      status: 'running',
    },
  });

  expect(screen.getByText(/research\.steeringApplied.*Focus on 2026 benchmarks/)).toBeTruthy();
});

it('submits inline steering instruction via steerChatRun while running and hides steering when completed', async () => {
  mockSteerChatRun.mockResolvedValueOnce(true);
  const { rerender } = render(DeepResearchProgress, {
    props: {
      history: [{ phase: 'searching' }],
      current: { phase: 'searching' },
      status: 'running',
      chatId: 'chat-1',
      runId: 'run-1',
    },
  });

  const input = screen.getByPlaceholderText('research.steerPlaceholder') as HTMLInputElement;
  await fireEvent.input(input, { target: { value: '  Focus on Europe  ' } });
  const sendBtn = screen.getByRole('button', { name: 'research.steerSend' });
  await fireEvent.click(sendBtn);

  await waitFor(() => {
    expect(mockSteerChatRun).toHaveBeenCalledWith('chat-1', 'run-1', 'Focus on Europe');
    expect(input.value).toBe('');
    expect(mockToastSuccess).toHaveBeenCalledWith('research.steerSent');
  });

  mockSteerChatRun.mockResolvedValueOnce(false);
  await fireEvent.input(input, { target: { value: 'Retry direction' } });
  await fireEvent.click(sendBtn);
  await waitFor(() => {
    expect(mockToastError).toHaveBeenCalledWith('research.steerFailed');
    expect(input.value).toBe('Retry direction');
  });

  await rerender({ status: 'completed' });
  expect(screen.queryByPlaceholderText('research.steerPlaceholder')).toBeNull();
});
