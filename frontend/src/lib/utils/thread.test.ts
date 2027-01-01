import { describe, it, expect } from 'vitest';
import { buildThread } from './thread.ts';
import type { MessageInfo } from '../stores/chat.ts';

function msg(id: string, parent_id?: string | null, role: MessageInfo['role'] = 'user'): MessageInfo {
  return {
    id,
    chat_id: 'chat-1',
    parent_id: parent_id ?? null,
    role,
    content: `msg-${id}`,
    created_at: new Date().toISOString(),
  };
}

describe('buildThread', () => {
  it('returns flat list for messages without parent_id', () => {
    const messages = [msg('a'), msg('b'), msg('c')];
    const thread = buildThread(messages, {});
    expect(thread).toHaveLength(3);
    expect(thread[0].branchDepth).toBe(0);
  });

  it('follows parent chain', () => {
    const messages = [
      msg('root', null),
      msg('child', 'root', 'assistant'),
      msg('grandchild', 'child'),
    ];
    const thread = buildThread(messages, {});
    expect(thread).toHaveLength(3);
    expect(thread.map((m) => m.id)).toEqual(['root', 'child', 'grandchild']);
  });

  it('picks selected sibling from branchSelections', () => {
    const messages = [
      msg('root', null),
      msg('branch1', 'root'),
      msg('branch2', 'root'),
    ];
    const thread = buildThread(messages, { root: 'branch1' });
    expect(thread).toHaveLength(2);
    expect(thread[1].id).toBe('branch1');
    expect(thread[1].siblingIndex).toBe(1);
    expect(thread[1].siblingCount).toBe(2);
  });

  it('computes branchDepth correctly', () => {
    const messages = [
      msg('root', null),
      msg('b1', 'root'),
      msg('b2', 'root'),
      msg('child', 'b2'),
    ];
    const thread = buildThread(messages, { root: 'b2' });
    expect(thread[2].branchDepth).toBe(1); // child of a branch
  });

  it('defaults to latest sibling when no selection', () => {
    const messages = [
      msg('root', null),
      msg('older', 'root'),
      msg('newer', 'root'),
    ];
    const thread = buildThread(messages, {});
    expect(thread[1].id).toBe('newer');
  });

  it('handles empty messages', () => {
    expect(buildThread([], {})).toEqual([]);
  });

  it('renders partial >200 window whose oldest message has an unloaded parent_id', () => {
    const base = Date.parse('2027-01-01T00:00:00.000Z');
    const windowMessages: MessageInfo[] = Array.from({ length: 205 }, (_, i) => ({
      id: `m-${i + 50}`,
      chat_id: 'chat-1',
      parent_id: i === 0 ? 'm-49-unloaded' : `m-${i + 49}`,
      role: i % 2 === 0 ? 'user' : 'assistant',
      content: `msg-${i + 50}`,
      created_at: new Date(base + i * 1000).toISOString(),
    }));

    const thread = buildThread(windowMessages, {});
    expect(thread).toHaveLength(205);
    expect(thread[0].id).toBe('m-50');
    expect(thread[204].id).toBe('m-254');
  });

  it('bridges children across hidden role="tool" anchor without losing descendants', () => {
    const base = Date.parse('2027-01-01T00:00:00.000Z');
    const messages: MessageInfo[] = [
      { ...msg('u1', null, 'user'), created_at: new Date(base).toISOString() },
      { ...msg('tool1', 'u1', 'tool'), created_at: new Date(base + 1000).toISOString() },
      { ...msg('a1', 'tool1', 'assistant'), created_at: new Date(base + 2000).toISOString() },
      { ...msg('u2', 'a1', 'user'), created_at: new Date(base + 3000).toISOString() },
    ];

    const thread = buildThread(messages, {});
    expect(thread.map((m) => m.id)).toEqual(['u1', 'tool1', 'a1', 'u2']);
    expect(thread.filter((m) => m.role !== 'tool').map((m) => m.id)).toEqual(['u1', 'a1', 'u2']);
  });

  it('switches mixed-parent partial window roots cleanly via __root__ without locking up', () => {
    const base = Date.parse('2027-01-01T00:00:00.000Z');
    const messages: MessageInfo[] = [
      { ...msg('b21', 'b20-unloaded', 'assistant'), created_at: new Date(base).toISOString() },
      { ...msg('b22', 'b21', 'user'), created_at: new Date(base + 1000).toISOString() },
      { ...msg('a40', 'a39-unloaded', 'assistant'), created_at: new Date(base + 2000).toISOString() },
      { ...msg('a41', 'a40', 'user'), created_at: new Date(base + 3000).toISOString() },
    ];

    const selections: Record<string, string> = {};
    let thread = buildThread(messages, selections);
    expect(thread.map((m) => m.id)).toEqual(['a40', 'a41']);
    expect(thread[0].selectionKey).toBe('__root__');

    // Click Prev on a40 -> selects b21 under '__root__', never under 'a39-unloaded'
    selections[thread[0].selectionKey] = thread[0].siblingIds[thread[0].siblingIndex - 2];
    expect(selections).toEqual({ __root__: 'b21' });

    thread = buildThread(messages, selections);
    expect(thread.map((m) => m.id)).toEqual(['b21', 'b22']);

    // Click Next on b21 -> selects a40 under '__root__', never under 'b20-unloaded'
    selections[thread[0].selectionKey] = thread[0].siblingIds[thread[0].siblingIndex];
    expect(selections).toEqual({ __root__: 'a40' });

    thread = buildThread(messages, selections);
    expect(thread.map((m) => m.id)).toEqual(['a40', 'a41']);

    // Click Prev again to ensure no permanent lock-up even with stale parent keys present
    const polluted = { 'b20-unloaded': 'a40', __root__: 'b21' };
    expect(buildThread(messages, polluted).map((m) => m.id)).toEqual(['b21', 'b22']);

    // Stale __root__ id not in window falls back to latest root instead of locking
    expect(buildThread(messages, { __root__: 'missing-id' }).map((m) => m.id)).toEqual(['a40', 'a41']);
  });
});
