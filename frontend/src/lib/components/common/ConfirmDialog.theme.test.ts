import { cleanup, fireEvent, render, screen } from '@testing-library/svelte';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { cwd } from 'node:process';
import { afterEach, describe, expect, it, vi } from 'vitest';
import ConfirmDialog from './ConfirmDialog.svelte';

const componentsCss = readFileSync(resolve(cwd(), 'src/lib/styles/components.css'), 'utf8');

describe('ConfirmDialog native dialog & theme colors', () => {
  afterEach(cleanup);

  it('uses a native top-layer dialog with semantic surface, closedby="any", and theme-aware backdrop', async () => {
    const onConfirm = vi.fn();
    const onCancel = vi.fn();
    const { container } = render(ConfirmDialog, {
      open: true,
      title: 'Delete item',
      confirmLabel: 'Delete',
      onConfirm,
      onCancel,
    });

    const dialog = container.querySelector('dialog.quip-dialog.bg-panel') as HTMLDialogElement | null;
    expect(dialog).toBeTruthy();
    expect(dialog?.getAttribute('closedby')).toBe('any');
    expect(dialog?.hasAttribute('open')).toBe(true);
    const labelledBy = dialog?.getAttribute('aria-labelledby');
    expect(labelledBy).toBeTruthy();
    expect(container.querySelector(`#${labelledBy}`)?.textContent).toBe('Delete item');
    expect(componentsCss).toMatch(/\.quip-dialog\[open\]::backdrop[\s\S]*?var\(--quip-modal-scrim\)/);

    await fireEvent.click(screen.getByRole('button', { name: 'common.cancel' }));
    expect(onCancel).toHaveBeenCalledTimes(1);

    await fireEvent.click(screen.getByRole('button', { name: 'Delete' }));
    expect(onConfirm).toHaveBeenCalledTimes(1);
  });
});
