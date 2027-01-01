import { afterEach, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/svelte';
import VoiceCallPanel from './VoiceCallPanel.svelte';
import { VoiceSession } from '$lib/services/voice/session';
import { voiceApi } from '$lib/api/voice';

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

it('ends the active voice session when VoiceCallPanel unmounts on chat route change', async () => {
  vi.spyOn(voiceApi, 'config').mockResolvedValue({
    enabled: true, model: 'qwen-audio-3.1-realtime-plus', camera_supported: false,
  });
  vi.spyOn(VoiceSession.prototype, 'start').mockImplementation(async function (this: any) {
    this.options.onState({
      status: 'active', muted: false, cameraSelected: false, cameraEnabled: false,
      cameraError: null, error: null, usage: null, task: null,
    });
  });
  const end = vi.spyOn(VoiceSession.prototype, 'end').mockResolvedValue();
  const view = render(VoiceCallPanel, { props: { chatId: 'chat-A', onClose: vi.fn() } });
  await fireEvent.click(screen.getByRole('button', { name: 'voice.start' }));
  view.unmount();
  expect(end).toHaveBeenCalledOnce();
});

it('starting a fresh VoiceCallPanel after a chat route change targets the visible chat', async () => {
  vi.spyOn(voiceApi, 'config').mockResolvedValue({
    enabled: true, model: 'qwen-audio-3.1-realtime-plus', camera_supported: false,
  });
  const startedChats: string[] = [];
  vi.spyOn(VoiceSession.prototype, 'start').mockImplementation(async function (this: any) {
    startedChats.push(this.chatId);
  });
  vi.spyOn(VoiceSession.prototype, 'end').mockResolvedValue();
  const view = render(VoiceCallPanel, { props: { chatId: 'chat-A', onClose: vi.fn() } });
  view.unmount();
  render(VoiceCallPanel, { props: { chatId: 'chat-B', onClose: vi.fn() } });
  await fireEvent.click(screen.getByRole('button', { name: 'voice.start' }));
  expect(startedChats).toEqual(['chat-B']);
});
