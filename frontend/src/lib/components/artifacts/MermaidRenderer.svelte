<script lang="ts">
  import { locale } from 'svelte-i18n';
  import { theme } from '$lib/stores/theme';

  let { content }: { content: string } = $props();
  const isRu = $derived(($locale ?? '').toLowerCase().startsWith('ru'));
  let container = $state<HTMLDivElement | undefined>(undefined);
  let error = $state('');
  let renderSeq = 0;

  $effect(() => {
    const currentContent = content;
    const currentTheme = $theme;
    const targetContainer = container;
    error = '';
    if (!targetContainer) return;

    const seq = ++renderSeq;
    let cancelled = false;

    (async () => {
      try {
        const mermaid = (await import('mermaid')).default;
        if (cancelled || seq !== renderSeq) return;
        const isDark = currentTheme === 'dark';
        mermaid.initialize({
          startOnLoad: false,
          theme: isDark ? 'dark' : 'default',
          themeVariables: isDark
            ? {
                darkMode: true,
                background: 'transparent',
                primaryColor: '#23252c',
                primaryTextColor: '#f3f3f5',
                primaryBorderColor: 'rgba(255, 255, 255, 0.14)',
                lineColor: '#858996',
                secondaryColor: '#1b1c21',
                tertiaryColor: '#141519',
              }
            : {
                darkMode: false,
                background: 'transparent',
                primaryColor: '#e9ebef',
                primaryTextColor: '#121317',
                primaryBorderColor: 'rgba(15, 17, 22, 0.16)',
                lineColor: '#606472',
                secondaryColor: '#f0f1f4',
                tertiaryColor: '#f8f8fa',
              },
        });
        const id = `mermaid-${seq}-${Math.random().toString(36).slice(2, 8)}`;
        const { svg } = await mermaid.render(id, currentContent);
        if (cancelled || seq !== renderSeq || !targetContainer) return;
        targetContainer.innerHTML = svg;
      } catch (e) {
        if (cancelled || seq !== renderSeq) return;
        targetContainer.innerHTML = '';
        error = String(e);
      }
    })();

    return () => {
      cancelled = true;
    };
  });
</script>

{#if error}
  <div class="p-3">
    <p class="text-xs mb-2" style="color: var(--quip-error);">
      {isRu ? 'Ошибка отрисовки диаграммы Mermaid' : 'Mermaid render error'}
    </p>
    <pre class="text-sm text-subtle whitespace-pre-wrap">{content}</pre>
  </div>
{/if}
<div bind:this={container} class="p-3 flex justify-center [&_svg]:max-w-full" class:hidden={Boolean(error)}></div>
