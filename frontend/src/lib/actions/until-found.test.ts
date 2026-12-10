import { afterEach, describe, expect, it, vi } from 'vitest';
import { untilFound } from './until-found';

const originalDescriptor = Object.getOwnPropertyDescriptor(HTMLElement.prototype, 'onbeforematch');

describe('untilFound action', () => {
  afterEach(() => {
    if (originalDescriptor) {
      Object.defineProperty(HTMLElement.prototype, 'onbeforematch', originalDescriptor);
    } else {
      delete (HTMLElement.prototype as { onbeforematch?: unknown }).onbeforematch;
    }
  });

  it('skips hidden="until-found" when beforematch is unsupported', () => {
    delete (HTMLElement.prototype as { onbeforematch?: unknown }).onbeforematch;

    const node = document.createElement('div');
    const onReveal = vi.fn();
    const action = untilFound(node, { open: false, onReveal });

    expect(node.hasAttribute('hidden')).toBe(false);
    action.update({ open: true, onReveal });
    expect(node.hasAttribute('hidden')).toBe(false);
    action.destroy();
  });

  it('syncs hidden="until-found" and invokes onReveal on beforematch when supported', () => {
    Object.defineProperty(HTMLElement.prototype, 'onbeforematch', {
      configurable: true,
      writable: true,
      value: null,
    });

    const node = document.createElement('div');
    const onReveal = vi.fn();
    const action = untilFound(node, { open: false, onReveal });

    expect(node.getAttribute('hidden')).toBe('until-found');

    node.dispatchEvent(new Event('beforematch'));
    expect(onReveal).toHaveBeenCalledTimes(1);

    action.update({ open: true, onReveal });
    expect(node.hasAttribute('hidden')).toBe(false);

    action.update({ open: false, onReveal });
    expect(node.getAttribute('hidden')).toBe('until-found');

    action.destroy();
    expect(node.hasAttribute('hidden')).toBe(false);
  });
});
