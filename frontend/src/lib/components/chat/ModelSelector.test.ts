import { cleanup, fireEvent, render, screen } from '@testing-library/svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import ModelSelector from './ModelSelector.svelte';
import { get } from 'svelte/store';
import { defaultModel, messages, selectedModel } from '$lib/stores/chat';
import { adminDefaultModel, modelList, modelsLoaded, type ModelItem } from '$lib/stores/models';
import { streamChat } from '$lib/api/chats';

const models: ModelItem[] = [
  {
    id: 'openai/gpt-4o',
    name: 'GPT-4o',
    display_name: 'OpenAI: GPT-4o',
    provider: 'OpenAI',
    context_length: 128_000,
    pricing: { prompt: '0', completion: '0' },
  },
  {
    id: 'anthropic/claude-3-7-sonnet',
    name: 'Claude 3.7 Sonnet',
    display_name: 'Anthropic: Claude 3.7 Sonnet',
    provider: 'Anthropic',
    context_length: 200_000,
    pricing: { prompt: '0', completion: '0' },
  },
];

describe('ModelSelector', () => {
  beforeEach(() => {
    if (!Element.prototype.animate) {
      Object.defineProperty(Element.prototype, 'animate', {
        configurable: true,
        value: () => ({
          cancel() {},
          finish() {},
          pause() {},
          play() {},
          reverse() {},
          finished: Promise.resolve(),
        }),
      });
    }
    modelList.set(models);
    modelsLoaded.set(true);
    adminDefaultModel.set(null);
    defaultModel.set('');
    localStorage.removeItem('default_model');
    selectedModel.set('openai/gpt-4o');
  });

  afterEach(() => {
    cleanup();
    messages.set([]);
    localStorage.removeItem('default_model');
    vi.unstubAllGlobals();
  });

  it('filters available models and states the selected model applies to the next response', async () => {
    render(ModelSelector);

    await fireEvent.click(screen.getByRole('button', { name: /GPT-4o/i }));
    const search = screen.getByRole('searchbox', { name: 'models.search' });
    await fireEvent.input(search, { target: { value: 'claude' } });

    expect(screen.getByRole('option', { name: /Claude 3.7 Sonnet/i })).toBeTruthy();
    expect(screen.queryByRole('option', { name: /GPT-4o/i })).toBeNull();
    expect(screen.getByText('models.nextResponse')).toBeTruthy();
    expect(screen.getByRole('option', { name: /Claude 3.7 Sonnet/i }).getAttribute('aria-selected')).toBe('false');
  });

  it('shows a localized empty state when no model matches the search', async () => {
    render(ModelSelector);

    await fireEvent.click(screen.getByRole('button', { name: /GPT-4o/i }));
    await fireEvent.input(screen.getByRole('searchbox', { name: 'models.search' }), { target: { value: 'missing-model' } });

    expect(screen.getByText('models.noSearchResults')).toBeTruthy();
  });

  it('fits the menu within a narrow viewport and opens toward the available space', async () => {
    Object.defineProperty(window, 'innerWidth', { configurable: true, value: 320 });
    Object.defineProperty(window, 'innerHeight', { configurable: true, value: 320 });
    render(ModelSelector);
    const trigger = screen.getByRole('button', { name: /GPT-4o/i });
    vi.spyOn(trigger, 'getBoundingClientRect').mockReturnValue({
      x: 260, y: 270, width: 50, height: 30, top: 270, right: 310, bottom: 300, left: 260,
      toJSON: () => ({}),
    } as DOMRect);
    await fireEvent.click(trigger);

    const menu = screen.getByRole('dialog', { name: 'models.search' });
    expect(menu.getAttribute('style')).toContain('top: 8px');
    expect(menu.getAttribute('style')).toContain('left: 8px');
    expect(menu.getAttribute('style')).toContain('width: 304px');
    expect(menu.getAttribute('style')).toContain('max-height: 254px');
  });

  it('clamps the menu inside a 375px mobile viewport when trigger sits near the right edge', async () => {
    Object.defineProperty(window, 'innerWidth', { configurable: true, value: 375 });
    Object.defineProperty(window, 'innerHeight', { configurable: true, value: 812 });
    render(ModelSelector);
    const trigger = screen.getByRole('button', { name: /GPT-4o/i });
    vi.spyOn(trigger, 'getBoundingClientRect').mockReturnValue({
      x: 240, y: 740, width: 71, height: 30, top: 740, right: 311, bottom: 770, left: 240,
      toJSON: () => ({}),
    } as DOMRect);
    await fireEvent.click(trigger);

    const menu = screen.getByRole('dialog', { name: 'models.search' });
    expect(trigger.getAttribute('style') ?? '').not.toContain('anchor-name');
    expect(menu.getAttribute('style') ?? '').not.toContain('position-anchor');
    expect(menu.getAttribute('style')).toContain('top: 312px');
    expect(menu.getAttribute('style')).toContain('left: 47px');
    expect(menu.getAttribute('style')).toContain('width: 320px');
    expect(menu.getAttribute('style')).toContain('max-height: 420px');
  });

  it('updates the default-model indicator reactively inside the menu without switching models', async () => {
    render(ModelSelector);

    expect(screen.queryByRole('button', { name: 'models.saveDefault' })).toBeNull();
    await fireEvent.click(screen.getByRole('button', { name: /GPT-4o/i }));

    const setDefaultBtn = screen.getByRole('button', { name: 'models.setDefault' });
    expect(screen.queryByText('models.default')).toBeNull();

    await fireEvent.click(setDefaultBtn);

    expect(get(defaultModel)).toBe('openai/gpt-4o');
    expect(get(selectedModel)).toBe('openai/gpt-4o');
    expect(localStorage.getItem('default_model')).toBe('openai/gpt-4o');
    expect(screen.getByRole('dialog', { name: 'models.search' })).toBeTruthy();
    expect(screen.getByText('models.default')).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'models.setDefault' })).toBeNull();
  });

  it('allows the trigger wrappers and label to shrink and truncate inside narrow flex rows', () => {
    render(ModelSelector);
    const trigger = screen.getByRole('button', { name: /GPT-4o/i });
    const innerWrapper = trigger.parentElement;
    const rootWrapper = innerWrapper?.parentElement;
    const label = screen.getByText('GPT-4o');

    expect(rootWrapper?.classList.contains('min-w-0')).toBe(true);
    expect(rootWrapper?.classList.contains('max-w-full')).toBe(true);
    expect(rootWrapper?.classList.contains('shrink-0')).toBe(false);
    expect(innerWrapper?.classList.contains('min-w-0')).toBe(true);
    expect(innerWrapper?.classList.contains('max-w-full')).toBe(true);
    expect(label.classList.contains('truncate')).toBe(true);
    expect(label.classList.contains('min-w-0')).toBe(true);
  });

  it('sends the model selected in the UI and stores the streamed response', async () => {
    render(ModelSelector);
    await fireEvent.click(screen.getByRole('button', { name: /GPT-4o/i }));
    await fireEvent.click(screen.getByRole('option', { name: /Claude 3.7 Sonnet/i }));

    const stream = [
      'event: chat\ndata: {"chat_id":"chat-1","user_message_id":"user-1","message_id":"assistant-1"}\n\n',
      'event: content\ndata: {"text":"Mock answer"}\n\n',
    ].join('');
    const fetchMock = vi.fn(async (input: RequestInfo | URL, _init?: RequestInit) => {
      if (String(input) === '/api/chat/completions') return new Response(stream);
      if (String(input).startsWith('/api/chats?')) return new Response('[]');
      throw new Error(`Unexpected request: ${String(input)}`);
    });
    vi.stubGlobal('fetch', fetchMock);

    await streamChat('Explain the result');

    const completionCall = fetchMock.mock.calls.find(([url]) => String(url) === '/api/chat/completions');
    expect(completionCall).toBeDefined();
    expect(JSON.parse(String((completionCall?.[1] as RequestInit).body))).toMatchObject({
      model: 'anthropic/claude-3-7-sonnet',
      message: 'Explain the result',
    });
    expect(get(messages).find((message) => message.id === 'assistant-1')).toMatchObject({
      model: 'anthropic/claude-3-7-sonnet',
      content: 'Mock answer',
    });
  });
});
