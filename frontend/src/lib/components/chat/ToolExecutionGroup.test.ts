import { cleanup, fireEvent, render, screen } from '@testing-library/svelte';
import { afterEach, describe, expect, it } from 'vitest';
import ToolExecutionGroup from './ToolExecutionGroup.svelte';
import type { ToolExecution } from '$lib/stores/sandbox';

afterEach(cleanup);

describe('ToolExecutionGroup', () => {
  it('renders a single completed execution as a quiet disclosure without green check or card wrapper', () => {
    const executions: ToolExecution[] = [
      {
        id: 'exec-1',
        name: 'sandbox_write_file',
        arguments: JSON.stringify({ path: 'report.docx', content: 'hi' }),
        status: 'completed',
        result: { status: 'ok', files_created: ['report.docx'] },
      },
    ];

    const { container } = render(ToolExecutionGroup, { props: { executions, chatId: 'chat-1' } });
    expect(screen.getByText('tools.writeFile')).toBeTruthy();
    expect(screen.queryByText('tools.steps')).toBeNull();
    expect(container.querySelector('.quip-activity-quiet')).not.toBeNull();
    expect(container.querySelector('.quip-activity-card')).toBeNull();
    expect(container.querySelector('svg[stroke="var(--quip-success)"]')).toBeNull();
  });

  it('batches consecutive tools into one quiet collapsible summary preferring non-skill labels', async () => {
    const executions: ToolExecution[] = [
      {
        id: 'exec-skill',
        name: 'load_skill',
        arguments: JSON.stringify({ name: 'sandbox' }),
        status: 'completed',
        result: { skill: 'sandbox' },
      },
      {
        id: 'exec-run',
        name: 'sandbox_execute',
        arguments: JSON.stringify({ language: 'python', code: 'print("ok")' }),
        status: 'completed',
        result: { stdout: 'ok', stderr: '', exit_code: 0, files_created: [] },
      },
    ];

    const { container } = render(ToolExecutionGroup, { props: { executions, chatId: 'chat-1' } });
    expect(container.querySelector('.quip-activity-quiet')).not.toBeNull();
    expect(container.querySelector('.quip-activity-card')).toBeNull();
    expect(container.querySelector('svg[stroke="var(--quip-success)"]')).toBeNull();

    const groupBtn = screen.getByRole('button', { name: /tools\.steps/ });
    expect(groupBtn.getAttribute('aria-expanded')).toBe('false');
    expect(screen.getByText('tools.steps')).toBeTruthy();

    await fireEvent.click(groupBtn);
    expect(groupBtn.getAttribute('aria-expanded')).toBe('true');
    expect(screen.getByText('tools.loadSkill')).toBeTruthy();
  });

  it('auto-expands the group when any step fails', () => {
    const executions: ToolExecution[] = [
      {
        id: 'exec-skill',
        name: 'load_skill',
        arguments: JSON.stringify({ name: 'sandbox' }),
        status: 'completed',
        result: { skill: 'sandbox' },
      },
      {
        id: 'exec-err',
        name: 'sandbox_execute',
        arguments: JSON.stringify({ language: 'python', code: '1/0' }),
        status: 'error',
        result: { stdout: '', stderr: 'ZeroDivisionError', exit_code: 1 },
      },
    ];

    const { container } = render(ToolExecutionGroup, { props: { executions, chatId: 'chat-1' } });
    const groupBtn = screen.getByRole('button', { name: /tools\.steps/ });
    expect(groupBtn.getAttribute('aria-expanded')).toBe('true');
    expect(container.querySelector('svg[stroke="var(--quip-error)"]')).toBeTruthy();
  });
});
