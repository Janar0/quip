<script lang="ts">
  import { locale, t } from 'svelte-i18n';
  import { onMount } from 'svelte';
  import { toast } from 'svelte-sonner';
  import { goto } from '$app/navigation';
  import { fly } from 'svelte/transition';
  import { D2 } from '$lib/motion';
  import { getModels, getSettings, updateSettings, type ModelInfo } from '$lib/api/admin';
  import AdminPageHeader from '$lib/components/admin/AdminPageHeader.svelte';

  const isRu = $derived(($locale ?? '').toLowerCase().startsWith('ru'));

  let apiKey = $state('');
  let keyIsSet = $state(false);
  let keyInfo = $state<Record<string, unknown> | null>(null);
  let ollamaUrl = $state('http://localhost:11434');
  let telegramToken = $state('');
  let telegramTokenIsSet = $state(false);
  let telegramAllowedUserIds = $state('');
  let telegramModel = $state('');
  let telegramLoginRedirectUri = $state('');
  let publicAppUrl = $state('');
  let systemPrompt = $state('');
  let searchEnabled = $state(false);
  let researchEnabled = $state(true);
  let toolGatingEnabled = $state(false);
  let ragEnabled = $state(true);
  let embeddingProvider = $state('openrouter');
  let embeddingModel = $state('openai/text-embedding-3-small');
  let ragChunkSize = $state(512);
  let ragChunkOverlap = $state(64);
  let ragTopK = $state(5);
  let mistralApiKey = $state('');
  let mistralKeyIsSet = $state(false);
  let ocrProvider = $state('auto');
  let ocrTesseractLangs = $state('eng+rus');
  let archiveMaxMb = $state(100);
  let qwenVoiceEnabled = $state(false);
  let qwenRealtimeEndpoint = $state('https://maas.qwencloudapi.com/api/v1/webrtc/realtime');
  let qwenRealtimeModel = $state('qwen-audio-3.1-realtime-plus');
  let qwenRealtimeApiKey = $state('');
  let qwenRealtimeApiKeyIsSet = $state(false);
  let qwenRealtimeVideoEnabled = $state(false);
  let voiceDelegationModelId = $state('');
  let voiceModelOptions = $state<ModelInfo[]>([]);
  let saving = $state(false);
  let loading = $state(true);
  let activeTab = $state<'api' | 'system' | 'tools' | 'voice'>('api');

  onMount(async () => {
    const [settings, models] = await Promise.all([getSettings(), getModels().catch(() => [])]);
    keyIsSet = settings.openrouter_api_key_set;
    keyInfo = settings.openrouter_key_info;
    ollamaUrl = settings.ollama_url ?? 'http://localhost:11434';
    telegramTokenIsSet = settings.telegram_bot_token_set ?? false;
    telegramAllowedUserIds = settings.telegram_allowed_user_ids ?? '';
    telegramModel = settings.telegram_model ?? '';
    telegramLoginRedirectUri = settings.telegram_login_redirect_uri ?? '';
    publicAppUrl = settings.public_app_url ?? '';
    systemPrompt = settings.system_prompt ?? '';
    searchEnabled = settings.search_enabled ?? false;
    researchEnabled = settings.research_enabled ?? false;
    toolGatingEnabled = settings.tool_gating_enabled ?? false;
    ragEnabled = settings.rag_enabled ?? true;
    embeddingProvider = settings.embedding_provider ?? 'openrouter';
    embeddingModel = settings.embedding_model ?? 'openai/text-embedding-3-small';
    ragChunkSize = settings.rag_chunk_size ?? 512;
    ragChunkOverlap = settings.rag_chunk_overlap ?? 64;
    ragTopK = settings.rag_top_k ?? 5;
    mistralKeyIsSet = settings.mistral_api_key_set ?? false;
    ocrProvider = settings.ocr_provider ?? 'auto';
    ocrTesseractLangs = settings.ocr_tesseract_langs ?? 'eng+rus';
    archiveMaxMb = settings.archive_max_mb ?? 100;
    qwenVoiceEnabled = settings.qwen_voice_enabled ?? false;
    qwenRealtimeEndpoint = settings.qwen_realtime_endpoint ?? 'https://maas.qwencloudapi.com/api/v1/webrtc/realtime';
    qwenRealtimeModel = settings.qwen_realtime_model ?? 'qwen-audio-3.1-realtime-plus';
    qwenRealtimeApiKeyIsSet = settings.qwen_realtime_api_key_set ?? false;
    qwenRealtimeVideoEnabled = settings.qwen_realtime_video_enabled ?? false;
    voiceDelegationModelId = settings.voice_delegation_model_id ?? '';
    const allowedModels = new Set(settings.model_whitelist ?? []);
    voiceModelOptions = models.filter((model) =>
      model.provider === 'openrouter'
      && model.supports_tools !== false
      && (!allowedModels.size || allowedModels.has(model.id)),
    );
    if (voiceDelegationModelId && !voiceModelOptions.some((model) => model.id === voiceDelegationModelId)) {
      voiceModelOptions = [
        { id: voiceDelegationModelId, name: voiceDelegationModelId, provider: 'openrouter' },
        ...voiceModelOptions,
      ];
    }
    loading = false;
  });

  async function saveMistralKey() {
    saving = true;
    const ok = await updateSettings({ mistral_api_key: mistralApiKey });
    if (ok) {
      toast.success($t('toast.apiKeySaved'));
      mistralKeyIsSet = true;
      mistralApiKey = '';
    } else {
      toast.error($t('toast.apiKeyFailed'));
    }
    saving = false;
  }

  async function saveOcrSettings() {
    const ok = await updateSettings({
      ocr_provider: ocrProvider,
      ocr_tesseract_langs: ocrTesseractLangs,
    });
    toast[ok ? 'success' : 'error'](ok ? $t('toast.settingsSaved') : $t('admin.failedToSave'));
  }

  async function saveArchiveLimit() {
    saving = true;
    const ok = await updateSettings({ archive_max_mb: archiveMaxMb });
    toast[ok ? 'success' : 'error'](ok ? $t('toast.settingsSaved') : $t('admin.failedToSave'));
    saving = false;
  }

  async function saveKey() {
    saving = true;
    const ok = await updateSettings({ openrouter_api_key: apiKey });
    if (ok) {
      toast.success($t('toast.apiKeySaved'));
      keyIsSet = true;
      apiKey = '';
      const settings = await getSettings();
      keyInfo = settings.openrouter_key_info;
    } else {
      toast.error($t('toast.apiKeyFailed'));
    }
    saving = false;
  }

  async function saveOllama() {
    saving = true;
    const ok = await updateSettings({ ollama_url: ollamaUrl });
    toast[ok ? 'success' : 'error'](ok ? $t('toast.ollamaSaved') : $t('admin.failedToSave'));
    saving = false;
  }

  async function saveTelegram() {
    saving = true;
    const payload: Record<string, string> = {
      telegram_allowed_user_ids: telegramAllowedUserIds,
      telegram_model: telegramModel,
      telegram_login_redirect_uri: telegramLoginRedirectUri,
      public_app_url: publicAppUrl,
    };
    if (telegramToken.trim()) payload.telegram_bot_token = telegramToken.trim();
    const ok = await updateSettings(payload);
    if (ok) {
      telegramTokenIsSet = telegramTokenIsSet || Boolean(telegramToken.trim());
      telegramToken = '';
      toast.success($t('toast.settingsSaved'));
    } else {
      toast.error($t('admin.failedToSave'));
    }
    saving = false;
  }

  async function savePrompt() {
    saving = true;
    const ok = await updateSettings({ system_prompt: systemPrompt });
    toast[ok ? 'success' : 'error'](ok ? $t('toast.systemPromptSaved') : $t('admin.failedToSave'));
    saving = false;
  }

  async function toggleSearch() {
    searchEnabled = !searchEnabled;
    const ok = await updateSettings({ search_enabled: searchEnabled });
    if (!ok) {
      searchEnabled = !searchEnabled;
      toast.error($t('admin.failedToSave'));
    }
  }

  async function toggleResearch() {
    researchEnabled = !researchEnabled;
    const ok = await updateSettings({ research_enabled: researchEnabled });
    if (!ok) {
      researchEnabled = !researchEnabled;
      toast.error($t('admin.failedToSave'));
    }
  }

  async function toggleToolGating() {
    toolGatingEnabled = !toolGatingEnabled;
    const ok = await updateSettings({ tool_gating_enabled: toolGatingEnabled });
    if (!ok) {
      toolGatingEnabled = !toolGatingEnabled;
      toast.error($t('admin.failedToSave'));
    }
  }

  async function toggleRag() {
    ragEnabled = !ragEnabled;
    const ok = await updateSettings({ rag_enabled: ragEnabled });
    if (!ok) {
      ragEnabled = !ragEnabled;
      toast.error($t('admin.failedToSave'));
    }
  }

  async function saveRagSettings() {
    saving = true;
    const ok = await updateSettings({
      embedding_provider: embeddingProvider,
      embedding_model: embeddingModel,
      rag_chunk_size: ragChunkSize,
      rag_chunk_overlap: ragChunkOverlap,
      rag_top_k: ragTopK,
    });
    toast[ok ? 'success' : 'error'](ok ? $t('toast.settingsSaved') : $t('admin.failedToSave'));
    saving = false;
  }

  async function saveVoiceSettings() {
    const endpoint = qwenRealtimeEndpoint.trim();
    if (!endpoint.startsWith('https://')) {
      toast.error($t('admin.voice.endpointHttps'));
      return;
    }
    if (!qwenRealtimeModel.trim()) {
      toast.error($t('admin.voice.modelRequired'));
      return;
    }
    saving = true;
    const payload = {
      qwen_voice_enabled: qwenVoiceEnabled,
      qwen_realtime_endpoint: endpoint,
      qwen_realtime_model: qwenRealtimeModel.trim(),
      qwen_realtime_video_enabled: qwenRealtimeVideoEnabled,
      voice_delegation_model_id: voiceDelegationModelId,
      ...(qwenRealtimeApiKey.trim() ? { qwen_realtime_api_key: qwenRealtimeApiKey.trim() } : {}),
    };
    const ok = await updateSettings(payload);
    if (ok) {
      qwenRealtimeApiKeyIsSet = qwenRealtimeApiKeyIsSet || Boolean(qwenRealtimeApiKey.trim());
      qwenRealtimeApiKey = '';
      toast.success($t('toast.settingsSaved'));
    } else {
      toast.error($t('admin.failedToSave'));
    }
    saving = false;
  }
</script>

<div class="admin-page" in:fly={{ y: 8, duration: D2 }}>
 <div class="max-w-2xl mx-auto space-y-5">
  <AdminPageHeader icon="M12 15a3 3 0 100-6 3 3 0 000 6zM19.4 15a1.65 1.65 0 00.33 1.82l.06.06a2 2 0 01-2.83 2.83l-.06-.06a1.65 1.65 0 00-1.82-.33 1.65 1.65 0 00-1 1.51V21a2 2 0 01-4 0v-.09A1.65 1.65 0 009 19.4a1.65 1.65 0 00-1.82.33l-.06.06a2 2 0 01-2.83-2.83l.06-.06A1.65 1.65 0 004.6 15a1.65 1.65 0 00-1.51-1H3a2 2 0 010-4h.09A1.65 1.65 0 004.6 9a1.65 1.65 0 00-.33-1.82l-.06-.06a2 2 0 012.83-2.83l.06.06A1.65 1.65 0 009 4.6a1.65 1.65 0 001-1.51V3a2 2 0 014 0v.09a1.65 1.65 0 001 1.51 1.65 1.65 0 001.82-.33l.06-.06a2 2 0 012.83 2.83l-.06.06A1.65 1.65 0 0019.4 9a1.65 1.65 0 001.51 1H21a2 2 0 010 4h-.09a1.65 1.65 0 00-1.51 1z" title={$t('admin.tabs.settings')} />

  <!-- Tab bar -->
  <div class="flex gap-1 border-b overflow-x-auto admin-tabstrip" style="border-color: var(--quip-border)">
    {#each [
      { id: 'api', label: $t('admin.tabApi') },
      { id: 'voice', label: $t('admin.tabVoice') },
      { id: 'system', label: $t('admin.tabSystem') },
      { id: 'tools', label: $t('admin.tabTools') },
    ] as tab}
      <button
        class="px-4 py-2.5 text-sm font-medium border-b-2 -mb-px transition-colors whitespace-nowrap shrink-0 {activeTab === tab.id
          ? 'border-outline text-foreground'
          : 'border-transparent text-muted hover:text-foreground'}"
        onclick={() => (activeTab = tab.id as typeof activeTab)}
      >{tab.label}</button>
    {/each}
  </div>

  {#if loading}
    <div class="space-y-4">
      {#each [1,2,3] as _}
        <div class="card p-4 sm:p-6 space-y-3 animate-pulse">
          <div class="h-5 w-40 bg-elevated/50 rounded"></div>
          <div class="h-3 w-64 bg-elevated/30 rounded"></div>
          <div class="h-10 bg-elevated/30 rounded"></div>
        </div>
      {/each}
    </div>

  {:else if activeTab === 'api'}
    <!-- ══ TAB: API & Models ══ -->
    <div class="space-y-5">
      <section class="card p-4 sm:p-6 space-y-4">
        <div class="flex items-center gap-2">
          <svg class="w-5 h-5 opacity-50" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 2l-2 2m-7.61 7.61a5.5 5.5 0 11-7.778 7.778 5.5 5.5 0 017.777-7.777zm0 0L15.5 7.5m0 0l3 3L22 7l-3-3m-3.5 3.5L19 4"/></svg>
          <h2 class="text-lg font-semibold">{$t('admin.openrouterKey')}</h2>
        </div>

        {#if keyIsSet}
          <div class="flex items-center gap-3">
            <span class="inline-flex items-center gap-1.5 text-xs font-medium px-2.5 py-1 rounded-full bg-success-500/15 text-success-400">
              <span class="relative flex size-1.5"><span class="absolute inline-flex h-full w-full animate-ping rounded-full bg-success-400 opacity-75"></span><span class="relative inline-flex size-1.5 rounded-full bg-success-500"></span></span>
              {$t('admin.connected')}
            </span>
            {#if keyInfo}
              <span class="text-sm opacity-50">${keyInfo.limit_remaining ?? '?'} remaining</span>
            {/if}
          </div>
        {:else}
          <p class="text-sm opacity-50">{$t('admin.noApiKey')} <a href="https://openrouter.ai/keys" target="_blank" class="text-muted underline">openrouter.ai/keys</a></p>
        {/if}

        <div class="flex gap-2">
          <input type="password" class="input flex-1" placeholder={keyIsSet ? $t('admin.enterNewKey') : 'sk-or-...'} bind:value={apiKey} />
          <button class="btn preset-filled-primary-500" onclick={saveKey} disabled={saving || !apiKey.trim()}>
            {saving ? '...' : $t('common.save')}
          </button>
        </div>
      </section>

      {#if keyInfo}
        <section class="card p-4 sm:p-6 space-y-3">
          <h2 class="text-sm font-semibold opacity-60 uppercase tracking-wide">{$t('admin.keyDetails')}</h2>
          <div class="grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
            <span class="opacity-40">{$t('admin.keyLabel')}</span><span>{keyInfo.label ?? 'N/A'}</span>
            <span class="opacity-40">{$t('admin.keyLimit')}</span><span>${keyInfo.limit ?? 'Unlimited'}</span>
            <span class="opacity-40">{$t('admin.keyUsage')}</span><span>${keyInfo.usage ?? 0}</span>
            <span class="opacity-40">{$t('admin.freeTier')}</span>
            <span class="inline-flex items-center gap-1.5 text-xs font-medium px-2 py-0.5 rounded-full {keyInfo.is_free_tier ? 'bg-warning-500/15 text-warning-400' : 'bg-elevated/40 text-surface-300'}">
              {keyInfo.is_free_tier ? $t('common.yes') : $t('common.no')}
            </span>
          </div>
        </section>
      {/if}

      <section class="card p-4 sm:p-6 space-y-4">
        <div class="flex items-center gap-2">
          <svg class="w-5 h-5 opacity-50" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 7l9 6 9-6"/><rect x="3" y="5" width="18" height="14" rx="2"/></svg>
          <h2 class="text-lg font-semibold">OCR</h2>
        </div>
        <p class="text-sm opacity-40">
          OCR для сканов и изображений в документах. Tesseract — локально (бесплатно, нужен системный пакет). Mistral — облако (формулы, таблицы, нужен API-ключ).
        </p>
        <!-- OCR Provider -->
        <div>
          <span class="text-xs opacity-50">{$t('admin.ocrProvider')}</span>
          <select class="select w-full" bind:value={ocrProvider} onchange={saveOcrSettings}>
            <option value="auto">{$t('admin.ocrProviderAuto')}</option>
            <option value="tess">{$t('admin.ocrProviderTess')}</option>
            <option value="mistral">{$t('admin.ocrProviderMistral')}</option>
            <option value="none">{$t('admin.ocrProviderNone')}</option>
          </select>
        </div>
        <!-- Tesseract langs -->
        {#if ocrProvider === 'tess' || ocrProvider === 'auto'}
          <div>
            <span class="text-xs opacity-50">{$t('admin.ocrTesseractLangs')}</span>
            <input type="text" class="input w-full" bind:value={ocrTesseractLangs} placeholder="eng+rus" onchange={saveOcrSettings} />
            <p class="text-xs opacity-40 mt-1">{$t('admin.ocrTesseractLangsDesc')}</p>
          </div>
        {/if}
        <!-- Mistral key (when mistral or auto is selected) -->
        {#if ocrProvider === 'mistral' || ocrProvider === 'auto'}
          <div class="border-t pt-4" style="border-color: var(--quip-border)">
            <p class="text-sm opacity-40 mb-2">API-ключ Mistral для формул и сложных таблиц.</p>
            {#if mistralKeyIsSet}
              <span class="inline-flex items-center gap-1.5 text-xs font-medium px-2.5 py-1 rounded-full bg-success-500/15 text-success-400">
                <span class="size-1.5 rounded-full bg-success-500"></span>
                {$t('admin.connected')}
              </span>
            {/if}
            <div class="flex gap-2 mt-2">
              <input type="password" class="input flex-1" placeholder={mistralKeyIsSet ? $t('admin.enterNewKey') : 'mistral-...'} bind:value={mistralApiKey} />
              <button class="btn preset-filled-primary-500" onclick={saveMistralKey} disabled={saving || !mistralApiKey.trim()}>
                {saving ? '...' : $t('common.save')}
              </button>
            </div>
          </div>
        {/if}
      </section>

      <section class="card p-4 sm:p-6 space-y-4">
        <div class="flex items-center gap-2">
          <svg class="w-5 h-5 opacity-50" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="2" y="2" width="20" height="8" rx="2"/><rect x="2" y="14" width="20" height="8" rx="2"/><circle cx="6" cy="6" r="1"/><circle cx="6" cy="18" r="1"/></svg>
          <h2 class="text-lg font-semibold">{$t('admin.ollama')}</h2>
        </div>
        <p class="text-sm opacity-40">{$t('admin.ollamaDesc')}</p>
        <div class="flex gap-2">
          <input type="text" class="input flex-1" placeholder="http://localhost:11434" bind:value={ollamaUrl} />
          <button class="btn preset-filled-primary-500" onclick={saveOllama} disabled={saving}>{$t('common.save')}</button>
        </div>
      </section>

      <section class="card p-4 sm:p-6 space-y-4">
        <div class="flex items-center gap-2">
          <svg class="w-5 h-5 opacity-50" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 5L3 12l7 2 2 7 9-16z"/><path d="M10 14l4-4"/></svg>
          <h2 class="text-lg font-semibold">{$t('admin.telegram')}</h2>
        </div>
        <p class="text-sm opacity-40">{$t('admin.telegramDesc')}</p>
        {#if telegramTokenIsSet}
          <span class="inline-flex items-center gap-1.5 text-xs font-medium px-2.5 py-1 rounded-full bg-success-500/15 text-success-400">
            <span class="size-1.5 rounded-full bg-success-500"></span>
            {$t('admin.connected')}
          </span>
        {/if}
        <div class="space-y-1">
          <label for="telegram-token" class="text-xs opacity-50">{$t('admin.telegramToken')}</label>
          <input id="telegram-token" type="password" class="input w-full" placeholder={telegramTokenIsSet ? $t('admin.enterNewKey') : '123456:AA...'} bind:value={telegramToken} />
        </div>
        <div class="space-y-1">
          <label for="telegram-allowed-ids" class="text-xs opacity-50">{$t('admin.telegramAllowedIds')}</label>
          <input id="telegram-allowed-ids" type="text" class="input w-full" placeholder="123456789, 987654321" bind:value={telegramAllowedUserIds} />
          <p class="text-xs opacity-40">{$t('admin.telegramAllowedIdsDesc')}</p>
        </div>
        <div class="space-y-1">
          <label for="telegram-redirect-uri" class="text-xs opacity-50">{$t('admin.telegramRedirectUri')}</label>
          <input id="telegram-redirect-uri" type="url" class="input w-full" placeholder="https://quip.example.com/api/auth/telegram/callback" bind:value={telegramLoginRedirectUri} />
          <p class="text-xs opacity-40">{$t('admin.telegramRedirectUriDesc')}</p>
        </div>
        <div class="space-y-1">
          <label for="public-app-url" class="text-xs opacity-50">{$t('admin.publicAppUrl')}</label>
          <input id="public-app-url" type="url" class="input w-full" placeholder="https://quip.example.com" bind:value={publicAppUrl} />
          <p class="text-xs opacity-40">{$t('admin.publicAppUrlDesc')}</p>
        </div>
        <div class="space-y-1">
          <label for="telegram-model" class="text-xs opacity-50">{$t('admin.telegramModel')}</label>
          <input id="telegram-model" type="text" class="input w-full" placeholder={$t('admin.telegramModelPlaceholder')} bind:value={telegramModel} />
        </div>
        <button class="btn preset-filled-primary-500 self-start" onclick={saveTelegram} disabled={saving || (!telegramToken.trim() && !telegramTokenIsSet)}>
          {saving ? '...' : $t('common.save')}
        </button>
      </section>
    </div>

  {:else if activeTab === 'system'}
    <!-- ══ TAB: System ══ -->
    <div class="space-y-5">
      <section class="card p-4 sm:p-6 space-y-4">
        <div class="flex items-center gap-2">
          <svg class="w-5 h-5 opacity-50" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15a2 2 0 01-2 2H7l-4 4V5a2 2 0 012-2h14a2 2 0 012 2z"/></svg>
          <h2 class="text-lg font-semibold">{$t('admin.systemPrompt')}</h2>
        </div>
        <p class="text-sm opacity-40">{$t('admin.systemPromptDesc')}</p>
        <textarea class="textarea w-full" rows="8" placeholder={$t('admin.systemPromptPlaceholder')} bind:value={systemPrompt}></textarea>
        <button class="btn preset-filled-primary-500" onclick={savePrompt} disabled={saving}>
          {saving ? '...' : $t('common.save')}
        </button>
      </section>
    </div>

  {:else if activeTab === 'voice'}
    <div class="space-y-5">
      <section class="card p-4 sm:p-6 space-y-4">
        <div class="flex items-center gap-2">
          <svg class="w-5 h-5 opacity-50" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6A19.79 19.79 0 0 1 2.12 4.18 2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72c.12.9.33 1.78.62 2.63a2 2 0 0 1-.45 2.11L8 9.37a16 16 0 0 0 6 6l.91-.91a2 2 0 0 1 2.11-.45c.85.29 1.73.5 2.63.62a2 2 0 0 1 1.72 2.29z"/></svg>
          <h2 class="text-lg font-semibold">{$t('admin.voice.title')}</h2>
        </div>
        <label class="flex items-center gap-3 cursor-pointer">
          <input type="checkbox" class="checkbox" bind:checked={qwenVoiceEnabled} />
          <span class="text-sm">{$t('admin.voice.enabled')}</span>
        </label>
        <div class="grid grid-cols-1 gap-4">
          <label class="space-y-1">
            <span class="text-xs opacity-70">{$t('admin.voice.endpoint')}</span>
            <input type="url" class="input w-full" bind:value={qwenRealtimeEndpoint} />
          </label>
          <label class="space-y-1">
            <span class="text-xs opacity-70">{$t('admin.voice.model')}</span>
            <input type="text" class="input w-full" bind:value={qwenRealtimeModel} />
          </label>
          <label class="space-y-1">
            <span class="text-xs opacity-70">{$t('admin.voice.apiKey')}</span>
            <input
              type="password"
              class="input w-full"
              placeholder={qwenRealtimeApiKeyIsSet ? $t('admin.enterNewKey') : 'Qwen API key'}
              autocomplete="new-password"
              bind:value={qwenRealtimeApiKey}
            />
            {#if qwenRealtimeApiKeyIsSet}
              <span class="text-xs text-success-400">{$t('admin.connected')}</span>
            {/if}
          </label>
          <label class="space-y-1">
            <span class="text-xs opacity-70">{$t('admin.voice.delegationModel')}</span>
            <select class="select w-full" bind:value={voiceDelegationModelId}>
              <option value="">{$t('admin.voice.delegationAuto')}</option>
              {#each voiceModelOptions as model (model.id)}
                <option value={model.id}>{model.name} · {model.id}</option>
              {/each}
            </select>
          </label>
        </div>
        <label class="flex items-center gap-3 cursor-pointer">
          <input type="checkbox" class="checkbox" bind:checked={qwenRealtimeVideoEnabled} />
          <span class="text-sm">{$t('admin.voice.videoEnabled')}</span>
        </label>
        <button class="btn preset-filled-primary-500" onclick={saveVoiceSettings} disabled={saving}>
          {saving ? '...' : $t('common.save')}
        </button>
      </section>
    </div>

  {:else}
    <!-- ══ TAB: Tools — only high-level toggles; per-skill config lives in /admin/skills ══ -->
    <div class="space-y-5">
      <section class="card p-4 sm:p-6 space-y-3">
        <h2 class="text-lg font-semibold">{$t('admin.tabs.skills')}</h2>
        <p class="text-sm opacity-60">
          {#if isRu}
            Каждый инструмент, виджет и артефакт настраивается на своей карточке в разделе
            <button class="underline text-foreground" onclick={() => goto('/admin/skills')}>{$t('admin.tabs.skills')}</button>:
            API-ключи, модели, лимиты, шаблоны. Включение и выключение — тумблером на карточке.
          {:else}
            Each tool, widget, and artifact is configured on its card in
            <button class="underline text-foreground" onclick={() => goto('/admin/skills')}>{$t('admin.tabs.skills')}</button>:
            API keys, models, limits, and templates. Toggle them on or off directly on the card.
          {/if}
        </p>
      </section>

      <!-- Web Search master toggle -->
      <section class="card p-4 sm:p-6 space-y-4">
        <div class="flex items-center gap-2">
          <svg class="w-5 h-5 opacity-50" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>
          <h2 class="text-lg font-semibold">{$t('admin.searchEnabled')}</h2>
        </div>
        <p class="text-sm opacity-40">{$t('admin.searchEnabledDesc')}</p>
        <label class="flex items-center gap-3 cursor-pointer">
          <input type="checkbox" class="checkbox" checked={searchEnabled} onchange={toggleSearch} />
          <span class="text-sm">{searchEnabled ? $t('common.enabled') : $t('common.disabled')}</span>
        </label>
      </section>

      <!-- Deep Research -->
      <section class="card p-4 sm:p-6 space-y-4">
        <div class="flex items-center gap-2">
          <svg class="w-5 h-5 opacity-50" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M9 3H5a2 2 0 00-2 2v4m6-6h10a2 2 0 012 2v4M9 3v18m0 0h10a2 2 0 002-2v-4M9 21H5a2 2 0 01-2-2v-4m0 0h18"/></svg>
          <h2 class="text-lg font-semibold">{isRu ? 'Глубокое исследование' : 'Deep Research'}</h2>
        </div>
        <p class="text-sm opacity-40">
          {isRu
            ? 'Многошаговый режим глубокого исследования. Требует включённого веб-поиска.'
            : 'Multi-agent deep research mode. Requires Web Search to be enabled.'}
        </p>
        <label class="flex items-center gap-3 cursor-pointer">
          <input type="checkbox" class="checkbox" checked={researchEnabled} onchange={toggleResearch} />
          <span class="text-sm">{researchEnabled ? $t('common.enabled') : $t('common.disabled')}</span>
        </label>
      </section>

      <!-- Tool Gating -->
      <section class="card p-4 sm:p-6 space-y-4">
        <div class="flex items-center gap-2">
          <svg class="w-5 h-5 opacity-50" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0110 0v4"/></svg>
          <h2 class="text-lg font-semibold">{$t('admin.toolGating')}</h2>
        </div>
        <p class="text-sm opacity-40">{$t('admin.toolGatingDesc')}</p>
        <label class="flex items-center gap-3 cursor-pointer">
          <input type="checkbox" class="checkbox" checked={toolGatingEnabled} onchange={toggleToolGating} />
          <span class="text-sm">{toolGatingEnabled ? $t('common.enabled') : $t('common.disabled')}</span>
        </label>
      </section>

      <!-- RAG & Documents -->
      <section class="card p-4 sm:p-6 space-y-4">
        <div class="flex items-center gap-2">
          <svg class="w-5 h-5 opacity-50" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="16" y1="13" x2="8" y2="13"/><line x1="16" y1="17" x2="8" y2="17"/></svg>
          <h2 class="text-lg font-semibold">{$t('admin.ragEnabled')}</h2>
        </div>
        <p class="text-sm opacity-40">{$t('admin.ragEnabledDesc')}</p>
        <label class="flex items-center gap-3 cursor-pointer">
          <input type="checkbox" class="checkbox" checked={ragEnabled} onchange={toggleRag} />
          <span class="text-sm">{ragEnabled ? $t('common.enabled') : $t('common.disabled')}</span>
        </label>

        {#if ragEnabled}
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-4 pt-2">
            <label class="space-y-1">
              <span class="text-xs opacity-50">{$t('admin.embeddingProvider')}</span>
              <select class="select w-full" bind:value={embeddingProvider}>
                <option value="openrouter">OpenRouter</option>
                <option value="ollama">Ollama</option>
              </select>
            </label>
            <label class="space-y-1">
              <span class="text-xs opacity-50">{$t('admin.embeddingModel')}</span>
              <input type="text" class="input w-full" bind:value={embeddingModel} placeholder="openai/text-embedding-3-small" />
            </label>
            <label class="space-y-1">
              <span class="text-xs opacity-50">{$t('admin.ragChunkSize')}</span>
              <input type="number" class="input w-full" min="64" max="4096" bind:value={ragChunkSize} />
            </label>
            <label class="space-y-1">
              <span class="text-xs opacity-50">{$t('admin.ragChunkOverlap')}</span>
              <input type="number" class="input w-full" min="0" max="512" bind:value={ragChunkOverlap} />
            </label>
            <label class="space-y-1 sm:col-span-2">
              <span class="text-xs opacity-50">{$t('admin.ragTopK')}</span>
              <input type="number" class="input w-full" min="1" max="20" bind:value={ragTopK} />
            </label>
          </div>
          <button class="btn preset-filled-primary-500" onclick={saveRagSettings} disabled={saving}>
            {saving ? '...' : $t('common.save')}
          </button>
        {/if}
      </section>

      <!-- Archive upload limit -->
      <section class="card p-4 sm:p-6 space-y-4">
        <div class="flex items-center gap-2">
          <svg class="w-5 h-5 opacity-50" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 8v13H3V8"/><path d="M1 3h22v5H1z"/><path d="M10 12h4"/></svg>
          <h2 class="text-lg font-semibold">{isRu ? 'Загрузка архивов' : 'Archive uploads'}</h2>
        </div>
        <p class="text-sm opacity-40">
          {isRu
            ? 'Лимит на загрузку архивов (zip / tar / gz / rar / 7z). Содержимое не извлекается на сервере — архив попадает в песочницу, и модель сама решает, что делать.'
            : 'Upload limit for archives (zip / tar / gz / rar / 7z). Contents are not unpacked on the server — the archive is passed to the sandbox.'}
        </p>
        <label class="space-y-1 block">
          <span class="text-xs opacity-50">{isRu ? 'Максимальный размер (МБ)' : 'Max size (MB)'}</span>
          <input type="number" class="input w-full" min="1" max="100" bind:value={archiveMaxMb} />
        </label>
        <button class="btn preset-filled-primary-500" onclick={saveArchiveLimit} disabled={saving}>
          {saving ? '...' : $t('common.save')}
        </button>
      </section>
    </div>
  {/if}
 </div>
</div>
