export interface UntilFoundParams {
  open: boolean;
  onReveal: () => void;
}

/**
 * Progressive enhancement for hidden="until-found": lets browser Find-in-Page
 * reveal collapsed disclosure content while staying a no-op when unsupported.
 */
export function untilFound(node: HTMLElement, params: UntilFoundParams) {
  const supported = typeof HTMLElement !== 'undefined' && 'onbeforematch' in HTMLElement.prototype;
  let currentOnReveal = params.onReveal;

  function sync(open: boolean) {
    if (!supported) return;
    if (open) {
      node.removeAttribute('hidden');
    } else {
      node.setAttribute('hidden', 'until-found');
    }
  }

  function handleBeforeMatch() {
    currentOnReveal();
  }

  if (supported) {
    node.addEventListener('beforematch', handleBeforeMatch);
  }
  sync(params.open);

  return {
    update(next: UntilFoundParams) {
      currentOnReveal = next.onReveal;
      sync(next.open);
    },
    destroy() {
      if (supported) {
        node.removeEventListener('beforematch', handleBeforeMatch);
        node.removeAttribute('hidden');
      }
    },
  };
}
