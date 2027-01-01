import { cleanup, fireEvent, render, screen } from '@testing-library/svelte';
import { afterEach, describe, expect, it } from 'vitest';
import MessageBubble from './MessageBubble.svelte';
import type { MessageInfo } from '$lib/stores/chat';

afterEach(cleanup);

function makeAssistantMessage(overrides: Partial<MessageInfo>): MessageInfo {
  return {
    id: 'assistant-err-1',
    chat_id: 'chat-1',
    role: 'assistant',
    content: '',
    created_at: '2027-01-01T00:00:00.000Z',
    ...overrides,
  };
}

describe('MessageBubble media errors', () => {
  it('renders visible error output for failed generate_image in legacy and inline modes', async () => {
    const exec = {
      id: 'img-err-1',
      name: 'generate_image',
      arguments: JSON.stringify({ prompt: 'a sunset' }),
      status: 'error' as const,
      result: { error: 'Image model unavailable' },
    };

    const { container } = render(MessageBubble, {
      props: { message: makeAssistantMessage({ toolExecutions: [exec] }) },
    });
    expect(container.querySelector('svg[stroke="var(--quip-error)"]')).toBeTruthy();
    await fireEvent.click(screen.getByRole('button', { name: 'tools.generatingImage' }));
    expect(screen.getByText('Image model unavailable')).toBeTruthy();

    cleanup();

    const inline = render(MessageBubble, {
      props: {
        message: makeAssistantMessage({
          toolExecutions: [{ ...exec, status: 'completed' }],
          contentBlocks: [{ type: 'tool', executionId: exec.id }],
        }),
      },
    });
    expect(inline.container.querySelector('svg[stroke="var(--quip-error)"]')).toBeTruthy();
    await fireEvent.click(screen.getByRole('button', { name: 'tools.generatingImage' }));
    expect(screen.getByText('Image model unavailable')).toBeTruthy();
  });

  it('renders visible error output for failed generate_music in legacy and inline modes', async () => {
    const exec = {
      id: 'music-err-1',
      name: 'generate_music',
      arguments: JSON.stringify({ prompt: 'calm piano' }),
      status: 'error' as const,
      result: { error: 'Audio stream error' },
    };

    const { container } = render(MessageBubble, {
      props: { message: makeAssistantMessage({ toolExecutions: [exec] }) },
    });
    expect(container.querySelector('svg[stroke="var(--quip-error)"]')).toBeTruthy();
    await fireEvent.click(screen.getByRole('button', { name: 'tools.generatingMusic' }));
    expect(screen.getByText('Audio stream error')).toBeTruthy();

    cleanup();

    const inline = render(MessageBubble, {
      props: {
        message: makeAssistantMessage({
          toolExecutions: [{ ...exec, status: 'completed' }],
          contentBlocks: [{ type: 'tool', executionId: exec.id }],
        }),
      },
    });
    expect(inline.container.querySelector('svg[stroke="var(--quip-error)"]')).toBeTruthy();
    await fireEvent.click(screen.getByRole('button', { name: 'tools.generatingMusic' }));
    expect(screen.getByText('Audio stream error')).toBeTruthy();
  });
});
