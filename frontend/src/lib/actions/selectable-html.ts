import { get } from 'svelte/store';
import { t } from 'svelte-i18n';
import { toast } from 'svelte-sonner';
import { downloadSandboxFile } from '$lib/api/sandbox';

/** Keep the selected DOM nodes alive while a streamed Markdown block changes. */
export function hasSelectionWithin(node: Node): boolean {
  const selection = node.ownerDocument?.getSelection();
  if (!selection || selection.isCollapsed || !selection.rangeCount) return false;
  return selection.getRangeAt(0).intersectsNode(node);
}

/** Accept only HTML produced by the application's Markdown renderer. */
export function selectableHtml(node: HTMLElement, initialHtml: string) {
  let pending = initialHtml;
  let rendered: string | undefined;
  function flush() {
    if (pending === rendered || hasSelectionWithin(node)) return;
    node.innerHTML = pending;
    rendered = pending;
  }
  async function handleClick(event: MouseEvent) {
    const target = event.target as Element | null;
    const button = target?.closest<HTMLButtonElement>('[data-copy-code]');
    if (button && node.contains(button)) {
      const code = button.closest('.code-block')?.querySelector('code');
      if (!code) return;
      try {
        await navigator.clipboard.writeText(code.textContent ?? '');
        button.textContent = 'Copied';
      } catch {
        button.textContent = 'Copy failed';
      }
      return;
    }

    const sandboxLink = target?.closest<HTMLAnchorElement>('a[data-sandbox-path][data-sandbox-chat]');
    if (
      sandboxLink &&
      node.contains(sandboxLink) &&
      event.button === 0 &&
      !event.metaKey &&
      !event.ctrlKey &&
      !event.shiftKey &&
      !event.altKey
    ) {
      const chatId = sandboxLink.dataset.sandboxChat ?? '';
      const path = sandboxLink.dataset.sandboxPath ?? '';
      if (!chatId || !path) return;
      event.preventDefault();
      const ok = await downloadSandboxFile(chatId, path);
      if (!ok) {
        toast.error(get(t)('common.error'));
      }
    }
  }
  function handleError(event: Event) {
    const target = event.target;
    if (!(target instanceof HTMLImageElement)) return;
    if (!target.matches('img[data-search-image][data-proxy-src]')) return;
    const proxySrc = target.dataset.proxySrc;
    if (!target.dataset.retried && proxySrc) {
      target.dataset.retried = '1';
      target.src = proxySrc;
      return;
    }
    const figure = target.closest('figure');
    if (figure && node.contains(figure)) {
      figure.hidden = true;
      figure.style.display = 'none';
    } else {
      target.hidden = true;
      target.style.display = 'none';
    }
  }
  node.addEventListener('click', handleClick);
  node.addEventListener('error', handleError, true);
  flush();
  node.ownerDocument.addEventListener('selectionchange', flush);
  return {
    update(html: string) { pending = html; flush(); },
    destroy() {
      node.ownerDocument.removeEventListener('selectionchange', flush);
      node.removeEventListener('click', handleClick);
      node.removeEventListener('error', handleError, true);
    },
  };
}
