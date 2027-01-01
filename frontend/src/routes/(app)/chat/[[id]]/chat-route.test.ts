import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { get } from 'svelte/store';
import { currentUser } from '$lib/stores/auth';
import { activeChat, chatList, isLoading, isStreaming, messages, searchEnabled, selectedModel } from '$lib/stores/chat';
import { modelList, modelsLoaded } from '$lib/stores/models';

const mockState = vi.hoisted(() => ({
  page: { params: { id: 'chat-42' } as { id?: string }, url: new URL('http://localhost/chat/chat-42') },
  replaceState: vi.fn(),
  goto: vi.fn(),
}));

vi.mock('$app/state', () => ({
  get page() {
    return mockState.page;
  },
}));

vi.mock('$app/navigation', () => ({
  replaceState: (...args: unknown[]) => mockState.replaceState(...args),
  goto: (...args: unknown[]) => mockState.goto(...args),
}));

import ChatRoute from './+page.svelte';
import { enterNewChatView, loadChat } from '$lib/api/chats';

describe('unified /chat/[[id]] route', () => {
  beforeEach(() => {
    mockState.replaceState.mockReset();
    mockState.goto.mockReset();
    if (!Element.prototype.animate) {
      Object.defineProperty(Element.prototype, 'animate', {
        configurable: true,
        value: () => ({ cancel() {}, finish() {}, pause() {}, play() {}, reverse() {}, finished: Promise.resolve() }),
      });
    }
    currentUser.set({
      id: 'user-1',
      email: 'janaro@quip.dev',
      username: 'janaro',
      name: 'Janaro Smith',
      role: 'admin',
      profile_image_url: null,
    });
    messages.set([]);
    chatList.set([]);
    searchEnabled.set(true);
    selectedModel.set('test/model');
    modelList.set([{
      id: 'test/model',
      name: 'Test Model',
      provider: 'test',
      context_length: 128000,
      pricing: { prompt: '0', completion: '0' },
    }]);
    modelsLoaded.set(true);
    isLoading.set(false);
    isStreaming.set(false);
  });

  afterEach(() => {
    cleanup();
    currentUser.set(null);
    activeChat.set(null);
    messages.set([]);
    chatList.set([]);
    searchEnabled.set(false);
    modelList.set([]);
    modelsLoaded.set(false);
    isLoading.set(false);
    isStreaming.set(false);
    vi.unstubAllGlobals();
  });

  it('sends in auto mode without mode_hint on an existing chat and restores persisted search results', async () => {
    mockState.page = { params: { id: 'chat-42' }, url: new URL('http://localhost/chat/chat-42') };
    activeChat.set({
      id: 'chat-42', workspace_id: 'workspace-42', title: 'Existing chat', model: 'test/model',
      pinned: false, created_at: '', updated_at: '',
    });

    const searchResult = {
      status: 'partial',
      results: [{ title: 'Mock source', url: 'https://example.test/source', snippet: 'Mock evidence' }],
      errors: [{ query: 'current source', error: 'one source timed out' }],
    };
    const savedChat = {
      id: 'chat-42',
      workspace_id: 'workspace-42',
      title: 'Existing chat',
      model: 'test/model',
      pinned: false,
      created_at: '2026-09-30T00:00:00Z',
      updated_at: '2026-09-30T00:00:00Z',
      messages: [
        {
          id: 'user-42', chat_id: 'chat-42', role: 'user', content: 'Find current sources',
          created_at: '2026-09-30T00:00:00Z',
        },
        {
          id: 'assistant-42', chat_id: 'chat-42', role: 'assistant',
          content: 'A source-grounded answer with a partial retrieval note.',
          tool_calls: [{
            id: 'search-42', name: 'fast_search', arguments: JSON.stringify({ query: 'current source' }),
            status: 'completed', result: searchResult,
          }],
          created_at: '2026-09-30T00:00:01Z',
        },
      ],
      runs: [{ status: 'completed', assistant_message_id: 'assistant-42', error: null }],
    };
    const event = (name: string, data: unknown) => `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`;
    const stream = [
      event('chat', { chat_id: 'chat-42', user_message_id: 'user-42', message_id: 'assistant-42' }),
      event('tool_executing', {
        id: 'search-42', name: 'fast_search', arguments: JSON.stringify({ query: 'current source' }),
      }),
      event('tool_result', { id: 'search-42', status: 'completed', result: searchResult }),
      event('content', { text: 'A source-grounded answer with a partial retrieval note.' }),
    ].join('');
    let chatReads = 0;
    const fetchMock = vi.fn(async (input: RequestInfo | URL, _init?: RequestInit) => {
      const path = String(input);
      if (path === '/api/chat/completions') return new Response(stream);
      if (path.startsWith('/api/chats?')) return new Response('[]');
      if (path === '/api/chats/chat-42') {
        chatReads += 1;
        const initialChat = { ...savedChat, messages: [] };
        return new Response(JSON.stringify(chatReads === 1 ? initialChat : savedChat));
      }
      throw new Error(`Unexpected request: ${path}`);
    });
    vi.stubGlobal('fetch', fetchMock);

    const { container } = render(ChatRoute);
    expect(screen.queryByRole('button', { name: 'chat.mode_search' })).toBeNull();
    expect(container.querySelector('.quip-header-scrim')).toBeNull();
    const header = container.querySelector('header');
    expect(header).not.toBeNull();
    expect(header?.querySelector('.quip-model-trigger, .quip-model-pill, .quip-model-picker')).toBeNull();
    const triggers = container.querySelectorAll('.quip-model-trigger');
    expect(triggers).toHaveLength(1);
    expect(container.querySelector('.quip-composer-shell')?.contains(triggers[0])).toBe(true);
    await fireEvent.input(screen.getByRole('textbox'), { target: { value: 'Find current sources' } });
    await fireEvent.click(screen.getByRole('button', { name: 'chat.sendMessage' }));

    await waitFor(() => {
      const completionCall = fetchMock.mock.calls.find(([url]) => String(url) === '/api/chat/completions');
      expect(completionCall).toBeDefined();
      const body = JSON.parse(String((completionCall?.[1] as RequestInit).body));
      expect(body).toMatchObject({
        chat_id: 'chat-42',
        workspace_id: 'workspace-42',
        message: 'Find current sources',
      });
      expect(body).not.toHaveProperty('mode_hint');
      expect(get(messages).find((message) => message.id === 'assistant-42')?.toolExecutions?.[0]).toMatchObject({
        status: 'completed',
        result: { status: 'partial' },
      });
    });

    await loadChat('chat-42');
    expect(fetchMock.mock.calls.some(([url]) => String(url) === '/api/chats/chat-42')).toBe(true);
    expect(get(messages).find((message) => message.id === 'assistant-42')).toMatchObject({
      content: 'A source-grounded answer with a partial retrieval note.',
      toolExecutions: [{ status: 'completed', result: { status: 'partial' } }],
    });
  });

  it('keeps the same composer mounted and updates the URL via replaceState without mid-stream loadChat on first send', async () => {
    mockState.page = { params: {}, url: new URL('http://localhost/chat') };
    activeChat.set(null);

    const event = (name: string, data: unknown) => `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`;
    const stream = [
      event('chat', { chat_id: 'new-chat-99', user_message_id: 'u-99', message_id: 'a-99' }),
      event('content', { text: 'Seamless reply!' }),
      event('title', { title: 'Seamless Title', emoji: '✨' }),
    ].join('');

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const path = String(input);
      if (path === '/api/chat/completions') return new Response(stream);
      if (path.startsWith('/api/chats?')) return new Response('[]');
      if (path === '/api/chats/new-chat-99') {
        throw new Error('loadChat must not fire mid-stream when adopting a newly created chat');
      }
      throw new Error(`Unexpected request: ${path}`);
    });
    vi.stubGlobal('fetch', fetchMock);

    const { container } = render(ChatRoute);

    // Start screen renders active halo and personal greeting.
    const halo = container.querySelector('.quip-start-halo');
    expect(halo?.classList.contains('is-active')).toBe(true);
    expect(container.querySelector('header')).toBeNull();

    const composerBefore = screen.getByRole('textbox');
    await fireEvent.input(composerBefore, { target: { value: 'Hello seamless chat' } });
    await fireEvent.click(screen.getByRole('button', { name: 'chat.sendMessage' }));

    await waitFor(() => {
      expect(mockState.replaceState).toHaveBeenCalledWith('/chat/new-chat-99', {});
      expect(get(messages).find((m) => m.id === 'a-99')?.content).toBe('Seamless reply!');
    });

    // Exact same <textarea> node stayed mounted through start -> streaming -> URL sync!
    expect(screen.getByRole('textbox')).toBe(composerBefore);
    expect(halo?.classList.contains('is-active')).toBe(false);
    expect(mockState.goto).not.toHaveBeenCalled();
    expect(fetchMock.mock.calls.some(([url]) => String(url) === '/api/chats/new-chat-99')).toBe(false);

    // Clicking "New Chat" (enterNewChatView) after shallow replaceState must return to startMode!
    enterNewChatView();
    await waitFor(() => {
      expect(halo?.classList.contains('is-active')).toBe(true);
      expect(container.querySelector('header')).toBeNull();
    });
    expect(container.querySelector('a[href^="/workspace/"]')).toBeNull();
    expect(document.activeElement).toBe(screen.getByRole('textbox'));
  });
});
