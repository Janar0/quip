import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import ChatInput from './ChatInput.svelte';
import { activeChat, chatList, isStreaming, messages, researchEnabled, searchEnabled, selectedModel, setActiveChatId, voiceEnabled } from '$lib/stores/chat';
import { fetchFeatures, streamChat } from '$lib/api/chats';
import type { UploadedFile } from '$lib/api/files';

describe('ChatInput unified composer', () => {
  beforeEach(() => {
    searchEnabled.set(false);
    researchEnabled.set(false);
    selectedModel.set('test/model');
    messages.set([]);
    activeChat.set(null);
    setActiveChatId(null);
    chatList.set([]);
  });

  afterEach(() => {
    cleanup();
    isStreaming.set(false);
    searchEnabled.set(false);
    researchEnabled.set(false);
    messages.set([]);
    activeChat.set(null);
    setActiveChatId(null);
    chatList.set([]);
    vi.unstubAllGlobals();
  });

  it('omits mode toggle buttons and opens the file picker directly when research is disabled', async () => {
    searchEnabled.set(true);
    researchEnabled.set(false);
    const stream = 'event: chat\ndata: {"chat_id":"chat-ordinary","user_message_id":"user-ordinary","message_id":"assistant-ordinary"}\n\nevent: content\ndata: {"text":"Ordinary answer"}\n\n';
    const fetchMock = vi.fn(async (input: RequestInfo | URL, _init?: RequestInit) => {
      const path = String(input);
      if (path === '/api/models/features') return new Response(JSON.stringify({ search_enabled: true, research_enabled: false }));
      if (path === '/api/chat/completions') return new Response(stream);
      if (path.startsWith('/api/chats?')) return new Response('[]');
      throw new Error(`Unexpected request: ${path}`);
    });
    vi.stubGlobal('fetch', fetchMock);
    await fetchFeatures();
    let request: Promise<string | undefined> = Promise.resolve(undefined);
    const onSend = (text: string, fileIds: string[], uploaded: UploadedFile[], modeHint?: 'search' | 'research') => {
      request = streamChat(text, undefined, fileIds, uploaded, undefined, undefined, modeHint);
    };
    const { container } = render(ChatInput, { props: { onSend } });

    expect(screen.queryByRole('button', { name: 'chat.mode_search' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'chat.mode_auto' })).toBeNull();

    const fileInput = container.querySelector('input[type="file"]') as HTMLInputElement;
    const clickSpy = vi.spyOn(fileInput, 'click');
    await fireEvent.click(screen.getByRole('button', { name: 'chat.attach' }));
    expect(clickSpy).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole('menu')).toBeNull();

    await fireEvent.input(screen.getByRole('textbox'), { target: { value: 'Hello' } });
    await fireEvent.click(screen.getByRole('button', { name: 'chat.sendMessage' }));
    await request;

    const completionCall = fetchMock.mock.calls.find(([url]) => String(url) === '/api/chat/completions');
    expect(JSON.parse(String((completionCall?.[1] as RequestInit).body))).not.toHaveProperty('mode_hint');
  });

  it('opens the + popover with attach and deep research when research is enabled and dismisses without submitting', async () => {
    researchEnabled.set(true);
    const onSend = vi.fn();
    render(ChatInput, { props: { onSend } });

    const plusBtn = screen.getByRole('button', { name: 'chat.addMenu' });
    await fireEvent.click(plusBtn);

    const menu = screen.getByRole('menu');
    expect(menu).toBeTruthy();
    expect(screen.getByRole('menuitem', { name: 'chat.attach' })).toBeTruthy();
    expect(screen.getByRole('menuitem', { name: 'research.mode' })).toBeTruthy();

    await fireEvent.keyDown(document, { key: 'Escape' });
    expect(screen.queryByRole('menu')).toBeNull();
    expect(onSend).not.toHaveBeenCalled();

    await fireEvent.click(plusBtn);
    expect(screen.getByRole('menu')).toBeTruthy();
    await fireEvent.mouseDown(document.body);
    expect(screen.queryByRole('menu')).toBeNull();
    expect(onSend).not.toHaveBeenCalled();
  });

  it('toggles deep research from the + popover via a dismissible chip and resets after send', async () => {
    researchEnabled.set(true);
    const onSend = vi.fn();
    render(ChatInput, { props: { onSend } });

    const plusBtn = screen.getByRole('button', { name: 'chat.addMenu' });
    await fireEvent.click(plusBtn);
    await fireEvent.click(screen.getByRole('menuitem', { name: 'research.mode' }));

    expect(screen.queryByRole('menu')).toBeNull();
    const chipLabel = screen.getByText('research.mode');
    const chip = chipLabel.parentElement;
    const dismissBtn = screen.getByRole('button', { name: 'common.close' });
    const rightGroup = screen.getByRole('button', { name: 'chat.sendMessage' }).parentElement;
    expect(chip?.classList.contains('min-w-0')).toBe(true);
    expect(chip?.classList.contains('shrink-0')).toBe(false);
    expect(chipLabel.classList.contains('truncate')).toBe(true);
    expect(chipLabel.classList.contains('whitespace-nowrap')).toBe(false);
    expect(dismissBtn.classList.contains('shrink-0')).toBe(true);
    expect(rightGroup?.classList.contains('min-w-0')).toBe(true);
    expect(rightGroup?.classList.contains('shrink-0')).toBe(false);

    await fireEvent.input(screen.getByRole('textbox'), { target: { value: 'Investigate this' } });
    await fireEvent.click(screen.getByRole('button', { name: 'chat.sendMessage' }));
    expect(onSend).toHaveBeenCalledWith('Investigate this', [], [], 'research');
    expect(screen.queryByText('research.mode')).toBeNull();

    await fireEvent.click(plusBtn);
    await fireEvent.click(screen.getByRole('menuitem', { name: 'research.mode' }));
    expect(screen.getByText('research.mode')).toBeTruthy();

    await fireEvent.click(screen.getByRole('button', { name: 'common.close' }));
    expect(screen.queryByText('research.mode')).toBeNull();

    await fireEvent.input(screen.getByRole('textbox'), { target: { value: 'Follow up' } });
    await fireEvent.click(screen.getByRole('button', { name: 'chat.sendMessage' }));
    expect(onSend).toHaveBeenLastCalledWith('Follow up', [], [], undefined);
  });

  it('renders a monochrome SVG icon instead of emoji for attached non-image files', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      if (String(input).startsWith('/api/files')) {
        return new Response(JSON.stringify([{ id: 'file-1', filename: 'report.pdf', content_type: 'application/pdf', size: 1024 }]));
      }
      throw new Error(`Unexpected request: ${String(input)}`);
    });
    vi.stubGlobal('fetch', fetchMock);
    const onSend = vi.fn();
    const { container } = render(ChatInput, { props: { onSend } });

    const fileInput = container.querySelector('input[type="file"]') as HTMLInputElement;
    const pdfFile = new File(['%PDF-1.4'], 'report.pdf', { type: 'application/pdf' });
    await fireEvent.change(fileInput, { target: { files: [pdfFile] } });

    const fileName = await screen.findByText('report.pdf');
    const attachmentCard = fileName.parentElement?.parentElement;
    expect(attachmentCard?.querySelector('svg')).toBeTruthy();
    expect(container.textContent).not.toMatch(/[📄🖼🎬📝📊📎]/u);
  });

  it('keeps textarea editable during streaming without allowing premature submit', async () => {
    isStreaming.set(true);
    const onSend = vi.fn();
    render(ChatInput, { props: { onSend } });

    const textbox = screen.getByRole('textbox') as HTMLTextAreaElement;
    expect(textbox.disabled).toBe(false);
    await fireEvent.input(textbox, { target: { value: 'Next prompt' } });
    await fireEvent.keyDown(textbox, { key: 'Enter' });

    expect(textbox.value).toBe('Next prompt');
    expect(onSend).not.toHaveBeenCalled();
  });

  it('uses a single-row auto-focused textarea and omits the voice call button', async () => {
    voiceEnabled.set(true);
    const onSend = vi.fn();
    render(ChatInput, { props: { chatId: 'chat-1', onSend, variant: 'chat' } });

    const textbox = screen.getByRole('textbox') as HTMLTextAreaElement;
    expect(textbox.getAttribute('rows')).toBe('1');
    expect(screen.queryByRole('button', { name: 'voice.open' })).toBeNull();

    // Auto-focuses on mount
    await waitFor(() => expect(document.activeElement).toBe(textbox));

    // Clicking away and pressing a letter re-focuses the composer automatically
    textbox.blur();
    expect(document.activeElement).not.toBe(textbox);
    await fireEvent.keyDown(window, { key: 'h' });
    expect(document.activeElement).toBe(textbox);

    voiceEnabled.set(false);
  });
});
