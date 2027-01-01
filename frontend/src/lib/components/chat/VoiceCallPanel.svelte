<script lang="ts">
  import { onMount } from 'svelte';
  import { t } from 'svelte-i18n';
  import { get } from 'svelte/store';
  import { voiceApi } from '$lib/api/voice';
  import { RakazoBridge, rakazoUrl } from '$lib/api/rakazo';
  import { VoiceSession, type VoiceSessionState, type VoiceTranscriptEntry } from '$lib/services/voice/session';

  type Props = { chatId: string; onClose: () => void };
  let { chatId, onClose }: Props = $props();
  let callState: VoiceSessionState = $state({
    status: 'idle', muted: false, cameraSelected: false, cameraEnabled: false,
    cameraError: null, error: null, usage: null, task: null,
  });
  let taskInstruction = $state('');
  let taskActionError = $state(false);
  let transcript: VoiceTranscriptEntry[] = $state([]);
  let videoStream: MediaStream | null = $state(null);
  let localPreview: HTMLVideoElement | undefined = $state();
  let remoteAudio: HTMLAudioElement | undefined = $state();
  let cameraSupported = $state(false);
  let elapsedSeconds = $state(0);
  let session: VoiceSession | null = null;

  onMount(() => {
    void voiceApi.config().then((configuration) => {
      cameraSupported = configuration.camera_supported;
      session?.setCameraSupported(cameraSupported);
    }).catch(() => {
      cameraSupported = false;
      session?.setCameraSupported(false);
    });
    const rakazoAddress = get(rakazoUrl);
    const rakazo = rakazoAddress ? new RakazoBridge(rakazoAddress) : undefined;
    session = new VoiceSession(chatId, {
      rakazo,
      onState: (next) => { callState = next; },
      onTranscript: (entry) => { transcript = [...transcript, entry].slice(-8); },
      onLocalVideoStream: (stream) => { videoStream = stream; },
    });
    session.attachRemoteAudio(remoteAudio ?? null);
    const handlePageHide = () => {
      const activeCallId = session?.activeCallId;
      if (!activeCallId) return;
      void fetch(`/api/voice/calls/${encodeURIComponent(activeCallId)}/end`, {
        method: 'POST',
        credentials: 'include',
        keepalive: true,
      }).catch(() => {});
    };
    window.addEventListener('pagehide', handlePageHide);
    return () => {
      window.removeEventListener('pagehide', handlePageHide);
      void session?.end();
      rakazo?.dispose();
    };
  });

  $effect(() => {
    if (callState.status !== 'active') {
      elapsedSeconds = 0;
      return;
    }
    const startedAt = Date.now();
    elapsedSeconds = 0;
    const timer = setInterval(() => {
      elapsedSeconds = Math.floor((Date.now() - startedAt) / 1000);
    }, 1000);
    return () => clearInterval(timer);
  });

  $effect(() => {
    if (localPreview && videoStream) {
      localPreview.srcObject = videoStream;
      void localPreview.play().catch(() => {});
    } else if (localPreview && !videoStream) {
      localPreview.srcObject = null;
    }
  });

  function formatDuration(totalSeconds: number): string {
    const mins = Math.floor(totalSeconds / 60);
    const secs = totalSeconds % 60;
    return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
  }

  async function startCall() {
    await session?.start();
  }

  async function endCall() {
    await session?.end({ keepTaskVisible: true });
  }

  async function submitTaskSteering(event: SubmitEvent) {
    event.preventDefault();
    const instruction = taskInstruction.trim();
    if (!instruction || !session) return;
    taskActionError = false;
    try {
      await session.steerTask(instruction);
      taskInstruction = '';
    } catch {
      taskActionError = true;
    }
  }

  async function cancelDelegatedTask() {
    if (!session) return;
    taskActionError = false;
    try { await session.cancelTask(); }
    catch { taskActionError = true; }
  }

  function toggleCameraSelection() {
    if (!session) return;
    try { session.chooseCamera(!callState.cameraSelected); }
    catch { /* the active call explains when video can be enabled */ }
  }

  function toggleMute() {
    session?.mute(!callState.muted);
  }

  function interruptSpeech() {
    session?.interruptSpeech();
  }

  function turnCameraOff() {
    void session?.setCamera(false);
  }

  function statusLabel() {
    if (callState.status === 'connecting') return $t('voice.statusConnecting');
    if (callState.status === 'active') return $t('voice.statusActive');
    if (callState.status === 'ending') return $t('voice.statusEnding');
    if (callState.status === 'ended') return $t('voice.statusEnded');
    if (callState.status === 'error') return $t('voice.statusError');
    return $t('voice.statusReady');
  }
</script>

<section
  class="mb-3 quip-voice-card {callState.status === 'active' ? 'is-active' : callState.status === 'error' ? 'is-error' : ''}"
  aria-label={$t('voice.panelTitle')}
>
  <div class="flex flex-wrap items-center justify-between gap-3">
    <div class="flex items-center gap-3 min-w-0">
      <div
        class="w-9 h-9 rounded-full flex items-center justify-center shrink-0 border"
        style="background: var(--quip-hover); border-color: var(--quip-glass-border-strong)"
        aria-hidden="true"
      >
        {#if callState.status === 'connecting' || callState.status === 'ending'}
          <span class="spinner-ring" style="width: 14px; height: 14px; border-width: 1.75px"></span>
        {:else if callState.status === 'active'}
          <span class="w-2.5 h-2.5 rounded-full quip-voice-orb-active"></span>
        {:else if callState.status === 'error'}
          <span class="w-2.5 h-2.5 rounded-full" style="background: var(--quip-error)"></span>
        {:else}
          <svg class="w-4 h-4 text-muted" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
            <path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6A19.79 19.79 0 0 1 2.12 4.18 2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72c.12.9.33 1.78.62 2.63a2 2 0 0 1-.45 2.11L8 9.37a16 16 0 0 0 6 6l.91-.91a2 2 0 0 1 2.11-.45c.85.29 1.73.5 2.63.62a2 2 0 0 1 1.72 2.29z"/>
          </svg>
        {/if}
      </div>
      <div class="min-w-0">
        <div class="flex items-center gap-2">
          <h2 class="text-sm font-semibold text-foreground truncate">{$t('voice.panelTitle')}</h2>
          {#if callState.status === 'active'}
            <span class="quip-activity-badge quip-mono">{formatDuration(elapsedSeconds)}</span>
          {/if}
        </div>
        <p class="text-xs text-subtle truncate" aria-live="polite">{statusLabel()}</p>
      </div>
    </div>

    <div class="flex flex-wrap items-center gap-1.5">
      {#if callState.status === 'idle' || callState.status === 'ended' || callState.status === 'error'}
        {#if cameraSupported}
          <button
            type="button"
            class="quip-voice-btn {callState.cameraSelected ? 'quip-voice-btn-active' : ''}"
            onclick={toggleCameraSelection}
            aria-pressed={callState.cameraSelected}
            aria-label={$t(callState.cameraSelected ? 'voice.cameraSelected' : 'voice.chooseCamera')}
            title={$t(callState.cameraSelected ? 'voice.cameraSelected' : 'voice.chooseCamera')}
          >
            <svg class="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
              <path d="M23 7l-7 5 7 5V7z"/>
              <rect x="1" y="5" width="15" height="14" rx="2" ry="2"/>
            </svg>
            <span class="hidden sm:inline">{$t(callState.cameraSelected ? 'voice.cameraSelected' : 'voice.chooseCamera')}</span>
          </button>
        {/if}
        <button
          type="button"
          class="quip-voice-btn quip-voice-btn-primary"
          onclick={startCall}
          aria-label={$t('voice.start')}
        >
          <svg class="w-3.5 h-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">
            <path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6A19.79 19.79 0 0 1 2.12 4.18 2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72c.12.9.33 1.78.62 2.63a2 2 0 0 1-.45 2.11L8 9.37a16 16 0 0 0 6 6l.91-.91a2 2 0 0 1 2.11-.45c.85.29 1.73.5 2.63.62a2 2 0 0 1 1.72 2.29z"/>
          </svg>
          <span>{$t('voice.start')}</span>
        </button>
      {:else if callState.status === 'connecting'}
        <button type="button" class="quip-voice-btn" onclick={endCall} aria-label={$t('voice.cancel')}>
          {$t('voice.cancel')}
        </button>
      {:else if callState.status === 'active'}
        <button
          type="button"
          class="quip-voice-btn {callState.muted ? 'quip-voice-btn-muted' : ''}"
          onclick={toggleMute}
          aria-pressed={callState.muted}
          aria-label={$t(callState.muted ? 'voice.unmute' : 'voice.mute')}
          title={$t(callState.muted ? 'voice.unmute' : 'voice.mute')}
        >
          {#if callState.muted}
            <svg class="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <line x1="1" y1="1" x2="23" y2="23"/>
              <path d="M9 9v3a3 3 0 0 0 5.12 2.12M15 9.34V4a3 3 0 0 0-5.94-.6"/>
              <path d="M17 16.95A7 7 0 0 1 5 12v-2m14 0v2a7 7 0 0 1-.11 1.23"/>
              <line x1="12" y1="19" x2="12" y2="23"/>
              <line x1="8" y1="23" x2="16" y2="23"/>
            </svg>
          {:else}
            <svg class="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z"/>
              <path d="M19 10v2a7 7 0 0 1-14 0v-2"/>
              <line x1="12" y1="19" x2="12" y2="23"/>
              <line x1="8" y1="23" x2="16" y2="23"/>
            </svg>
          {/if}
          <span class="hidden sm:inline">{$t(callState.muted ? 'voice.unmute' : 'voice.mute')}</span>
        </button>
        <button
          type="button"
          class="quip-voice-btn"
          onclick={interruptSpeech}
          aria-label={$t('voice.interrupt')}
          title={$t('voice.interrupt')}
        >
          <svg class="w-3.5 h-3.5" viewBox="0 0 24 24" fill="currentColor">
            <rect x="6" y="6" width="12" height="12" rx="2.5"/>
          </svg>
          <span class="hidden md:inline">{$t('voice.interrupt')}</span>
        </button>
        {#if callState.cameraEnabled}
          <button
            type="button"
            class="quip-voice-btn"
            onclick={turnCameraOff}
            aria-label={$t('voice.turnCameraOff')}
            title={$t('voice.turnCameraOff')}
          >
            <svg class="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M16 16v1a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2h2m5.66 0H14a2 2 0 0 1 2 2v3.34l1 1L23 7v10"/>
              <line x1="1" y1="1" x2="23" y2="23"/>
            </svg>
          </button>
        {/if}
        <button
          type="button"
          class="quip-voice-btn quip-voice-btn-danger"
          onclick={endCall}
          aria-label={$t('voice.end')}
          title={$t('voice.end')}
        >
          <svg class="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M10.68 13.31a16 16 0 0 0 3.41 2.6l1.27-1.27a2 2 0 0 1 2.11-.45c.9.34 1.85.57 2.81.7A2 2 0 0 1 22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72c.13.96.36 1.91.7 2.81a2 2 0 0 1-.45 2.11L8.09 9.91"/>
            <line x1="23" y1="1" x2="1" y2="23"/>
          </svg>
          <span class="hidden sm:inline">{$t('voice.end')}</span>
        </button>
      {/if}
      <button
        type="button"
        class="p-2 rounded-lg text-subtle hover:text-foreground hover:bg-elevated/60 transition-colors cursor-pointer"
        onclick={onClose}
        aria-label={$t('voice.close')}
        title={$t('voice.close')}
      >
        <svg class="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <line x1="18" y1="6" x2="6" y2="18"/>
          <line x1="6" y1="6" x2="18" y2="18"/>
        </svg>
      </button>
    </div>
  </div>

  {#if callState.cameraError}
    <p
      class="mt-2.5 rounded-xl px-3 py-2 text-xs border"
      style="color: var(--quip-warning); background: var(--quip-hover); border-color: var(--quip-border)"
      role="status"
    >{$t(`voice.${callState.cameraError}`)}</p>
  {/if}
  {#if callState.error}
    <p
      class="mt-2.5 rounded-xl px-3 py-2 text-xs border"
      style="color: var(--quip-error); background: var(--quip-error-bg); border-color: color-mix(in srgb, var(--quip-error) 35%, transparent)"
      role="alert"
    >{$t(`voice.error.${callState.error}`)}</p>
  {/if}

  {#if callState.task}
    <div
      class="mt-3 space-y-2.5 rounded-xl border p-3"
      style="background: var(--quip-hover); border-color: var(--quip-border-strong)"
      aria-live="polite"
    >
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div class="min-w-0">
          <div class="flex items-center gap-2">
            <p class="text-xs font-semibold text-foreground">{$t('voice.task.title')}</p>
            <span class="quip-activity-badge">{$t(`voice.task.status.${callState.task.status}`)}</span>
          </div>
          {#if callState.task.progress}
            <p class="text-xs text-subtle mt-0.5">{callState.task.progress}</p>
          {/if}
        </div>
        {#if ['queued', 'running'].includes(callState.task.status)}
          <button
            type="button"
            class="quip-voice-btn text-xs"
            style="border-color: color-mix(in srgb, var(--quip-error) 40%, transparent); color: var(--quip-error)"
            onclick={cancelDelegatedTask}
          >
            {$t('voice.task.cancel')}
          </button>
        {/if}
      </div>
      {#if callState.task.content}
        <div class="rounded-lg p-2.5 border" style="background: var(--quip-glass-bg); border-color: var(--quip-border)">
          <p class="text-[11px] font-semibold text-subtle mb-1">{$t('voice.task.result')}</p>
          <p class="whitespace-pre-wrap text-xs text-foreground leading-relaxed">{callState.task.content}</p>
        </div>
      {/if}
      {#if callState.task.error}
        <p class="text-xs" style="color: var(--quip-error)">{$t('voice.task.failed')}</p>
      {/if}
      {#if ['queued', 'running'].includes(callState.task.status)}
        <form class="flex flex-wrap gap-2" onsubmit={submitTaskSteering}>
          <input
            bind:value={taskInstruction}
            maxlength="2000"
            class="min-w-0 flex-1 rounded-xl border border-outline bg-panel px-3 py-2 text-xs text-foreground focus:outline-none"
            aria-label={$t('voice.task.clarification')}
            placeholder={$t('voice.task.clarification')}
          />
          <button
            type="submit"
            disabled={!taskInstruction.trim()}
            class="quip-voice-btn quip-voice-btn-primary text-xs"
          >
            {$t('voice.task.sendSteering')}
          </button>
        </form>
      {/if}
      {#if taskActionError}
        <p class="text-xs" style="color: var(--quip-error)" role="alert">{$t('voice.task.actionFailed')}</p>
      {/if}
    </div>
  {/if}

  {#if videoStream}
    <div class="mt-3 w-full max-w-xs overflow-hidden rounded-xl border border-outline bg-black shadow-md">
      <video bind:this={localPreview} autoplay muted playsinline class="aspect-video w-full object-cover" aria-label={$t('voice.localPreview')}></video>
    </div>
  {/if}

  {#if transcript.length}
    <div
      class="mt-3 max-h-36 space-y-1.5 overflow-y-auto rounded-xl border p-2.5"
      style="background: var(--quip-hover); border-color: var(--quip-border)"
      aria-live="polite"
      aria-label={$t('voice.transcript')}
    >
      {#each transcript as entry, index (`${index}-${entry.role}-${entry.text.slice(0, 16)}`)}
        <div class="flex gap-2 text-xs leading-relaxed">
          <span class="font-semibold shrink-0 {entry.role === 'user' ? 'text-muted' : 'text-foreground'}">
            {$t(entry.role === 'user' ? 'voice.you' : 'voice.assistant')}:
          </span>
          <span class="text-foreground/90 break-words">{entry.text}</span>
        </div>
      {/each}
    </div>
  {/if}

  {#if callState.usage}
    <p class="mt-2 text-[11px] text-subtle">{$t('voice.preliminaryUsage', { values: { total: callState.usage.total_tokens } })}</p>
  {/if}
  <audio bind:this={remoteAudio} autoplay playsinline class="hidden"></audio>
</section>
