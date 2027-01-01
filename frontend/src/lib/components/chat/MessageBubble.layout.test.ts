import { cleanup, render, screen } from '@testing-library/svelte';
import { afterEach, describe, expect, it } from 'vitest';
import MessageBubble from './MessageBubble.svelte';
import { isStreaming, messages, type MessageInfo } from '$lib/stores/chat';

afterEach(() => {
  cleanup();
  isStreaming.set(false);
  messages.set([]);
});

function makeAssistantMessage(overrides: Partial<MessageInfo> = {}): MessageInfo {
  return {
    id: 'assistant-layout-1',
    chat_id: 'chat-1',
    role: 'assistant',
    content: 'Hello **world**',
    model: 'anthropic/claude-sonnet-4',
    cost: 0.0042,
    created_at: '2027-01-01T00:00:00.000Z',
    ...overrides,
  };
}

describe('MessageBubble layout', () => {
  it('omits prose-invert, QUIP star badge header, and hides cost until hover', () => {
    const { container } = render(MessageBubble, {
      props: {
        message: makeAssistantMessage(),
      },
    });

    expect(container.querySelector('.prose')).not.toBeNull();
    expect(container.querySelector('.prose-invert')).toBeNull();
    expect(container.textContent).not.toContain('QUIP');
    expect(container.querySelector('svg path[d^="M12 2L15.09"]')).toBeNull();

    const costEl = screen.getByText('$0.0042');
    const hoverWrapper = costEl.closest('.opacity-0');
    expect(hoverWrapper).not.toBeNull();
    expect(hoverWrapper?.className).toContain('group-hover:opacity-100');
  });

  it('omits prose-invert on contentBlocks markdown containers', () => {
    const { container } = render(MessageBubble, {
      props: {
        message: makeAssistantMessage({
          contentBlocks: [{ type: 'text', content: 'Block text' }],
        }),
      },
    });

    expect(container.querySelector('.prose')).not.toBeNull();
    expect(container.querySelector('.prose-invert')).toBeNull();
  });

  it('renders the animated thinking indicator while waiting for the first streamed token', () => {
    const pending = makeAssistantMessage({ id: 'streaming', content: '' });
    messages.set([pending]);
    isStreaming.set(true);

    const { container } = render(MessageBubble, {
      props: { message: pending },
    });

    const indicator = container.querySelector('.quip-thinking-indicator');
    expect(indicator).not.toBeNull();
    expect(indicator?.querySelector('.quip-thinking-orb')).not.toBeNull();
    expect(indicator?.textContent).toContain('chat.thinking');
  });

  it('does not render duplicate thinking indicator once reasoning tokens are streaming', () => {
    const thinking = makeAssistantMessage({
      id: 'streaming',
      content: '',
      reasoning: 'Analyzing the request step by step...',
    });
    messages.set([thinking]);
    isStreaming.set(true);

    const { container } = render(MessageBubble, {
      props: { message: thinking },
    });

    expect(container.querySelector('.quip-thinking-indicator')).toBeNull();
    const matches = container.textContent?.match(/chat\.thinking/g) ?? [];
    expect(matches).toHaveLength(1);
  });
});
