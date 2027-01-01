import { afterEach, expect, it, vi } from 'vitest';
import { selectableHtml } from './selectable-html';

afterEach(() => {
  document.getSelection()?.removeAllRanges();
  document.body.innerHTML = '';
  vi.useRealTimers();
  vi.restoreAllMocks();
});

it('preserves selected text while streaming and catches up after deselection', () => {
  const node = document.createElement('div');
  document.body.append(node);
  const action = selectableHtml(node, '<p>Original answer</p>');
  const original = node.firstChild;
  const range = document.createRange();
  range.selectNodeContents(node);
  document.getSelection()?.addRange(range);
  action.update('<p>Original answer with new tokens</p>');
  expect(node.firstChild).toBe(original);
  expect(document.getSelection()?.toString()).toBe('Original answer');
  document.getSelection()?.removeAllRanges();
  document.dispatchEvent(new Event('selectionchange'));
  expect(node.textContent).toBe('Original answer with new tokens');
  action.destroy();
});

it('resets code copy button after 2s, extends timer on rapid re-click, and cleans up on destroy', async () => {
  vi.useFakeTimers();
  const writeText = vi.fn().mockResolvedValue(undefined);
  Object.defineProperty(navigator, 'clipboard', {
    value: { writeText },
    configurable: true,
  });

  const node = document.createElement('div');
  document.body.append(node);
  const action = selectableHtml(
    node,
    '<div class="code-block"><button type="button" data-copy-code>Copy</button><pre><code>const x = 1;</code></pre></div>',
  );
  const button = node.querySelector<HTMLButtonElement>('[data-copy-code]')!;
  expect(button.textContent).toBe('code.copy');

  button.click();
  await vi.advanceTimersByTimeAsync(0);
  expect(writeText).toHaveBeenCalledWith('const x = 1;');
  expect(button.textContent).toBe('code.copied');

  await vi.advanceTimersByTimeAsync(1000);
  button.click();
  await vi.advanceTimersByTimeAsync(0);
  expect(button.textContent).toBe('code.copied');

  await vi.advanceTimersByTimeAsync(1500);
  expect(button.textContent).toBe('code.copied');

  await vi.advanceTimersByTimeAsync(500);
  expect(button.textContent).toBe('code.copy');

  // Calling destroy before 2000ms clears the pending timer without throwing
  button.click();
  await vi.advanceTimersByTimeAsync(0);
  expect(button.textContent).toBe('code.copied');
  action.destroy();
  expect(vi.getTimerCount()).toBe(0);
  await vi.advanceTimersByTimeAsync(3000);
  expect(button.textContent).toBe('code.copied');
});
