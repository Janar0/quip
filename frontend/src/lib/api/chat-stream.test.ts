import { beforeEach, expect, it, vi } from 'vitest';
import { get } from 'svelte/store';
import { messages } from '$lib/stores/chat';
import { processSSEStream } from './chat-stream';
import { newResearchReportFreshness, projectResearchRun } from './research-projection';

beforeEach(() => messages.set([{
  id: 'streaming', chat_id: '', role: 'assistant', content: '', created_at: '',
}]));

function events(items: [string, unknown][]) {
  return new Response(items.map(([event, data]) => `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`).join(''));
}

it('keeps partial output and exposes errors even with content blocks and real IDs', async () => {
  const ids = await processSSEStream(events([
    ['chat', { chat_id: 'chat', message_id: 'real-id' }],
    ['content', { text: 'Useful partial answer' }],
    ['error', { message: 'DNS failed' }],
  ]));
  expect(ids.messageId).toBe('real-id');
  expect(get(messages)[0]).toMatchObject({
    content: 'Useful partial answer', error: 'DNS failed',
    contentBlocks: [{ type: 'text', content: 'Useful partial answer' }],
  });
});

it('supports backend error payloads using the error field', async () => {
  await processSSEStream(events([['error', { error: 'Generation failed' }]]));
  expect(get(messages)[0].error).toBe('Generation failed');
});

it('makes malformed events visible instead of silently discarding them', async () => {
  await processSSEStream(new Response('event: content\ndata: {invalid}\n\n'));
  expect(get(messages)[0].error).toBeTruthy();
});

it('keeps research progress, sources, terminal status, and early chat identity', async () => {
  const onChatReady = vi.fn();
  await processSSEStream(events([
    ['chat', { chat_id: 'research-chat', user_message_id: 'user', message_id: 'answer', run_id: 'run-1', task_kind: 'research' }],
    ['status', { phase: 'searching', detail: 'Mock retrieval', sub_queries: ['topic'] }],
    ['sources', { sources: [{ title: 'Example', url: 'https://example.org/source' }] }],
    ['content', { text: 'Report text with [1] citation.' }],
    ['run_status', { status: 'partial', error: 'One agent failed' }],
  ]), onChatReady);

  expect(onChatReady).toHaveBeenCalledWith({
    chatId: 'research-chat', userMessageId: 'user', messageId: 'answer', runId: 'run-1', taskKind: 'research',
  });
  expect(get(messages).find((message) => message.id === 'answer')).toMatchObject({
    content: 'Report text with [1] citation.',
    research: {
      runId: 'run-1', status: 'partial', error: 'One agent failed',
      streamedContent: 'Report text with [1] citation.',
      snapshot: {
        progress: [{ phase: 'searching', detail: 'Mock retrieval', sub_queries: ['topic'] }],
        sources: [{ title: 'Example', url: 'https://example.org/source' }],
      },
    },
  });
});

it('replaces optimistic research progress with the authoritative persisted snapshot', async () => {
  await processSSEStream(events([
    ['chat', { chat_id: 'research-chat', message_id: 'answer', run_id: 'run-1', task_kind: 'research' }],
    ['status', { phase: 'searching', detail: 'Live status' }],
    ['research_snapshot', {
      snapshot: {
        progress: [{ phase: 'synthesizing', detail: 'Saved status' }],
        sources: [{ title: 'Kept URL', url: 'https://example.org/full-path' }],
        truncated: true,
      },
    }],
  ]));

  expect(get(messages).find((message) => message.id === 'answer')?.research?.snapshot).toEqual({
    progress: [{ phase: 'synthesizing', detail: 'Saved status' }],
    sources: [{ title: 'Kept URL', url: 'https://example.org/full-path' }],
    truncated: true,
  });
});

it('does not treat ordinary run IDs as durable Research ownership', async () => {
  await processSSEStream(events([
    ['chat', { chat_id: 'chat', message_id: 'answer', run_id: 'ordinary-run', task_kind: 'chat' }],
    ['content', { text: 'Ordinary answer' }],
  ]));
  expect(get(messages)[0]).toMatchObject({ id: 'answer', content: 'Ordinary answer' });
  expect(get(messages)[0].research).toBeUndefined();
});

it('records truncated tool calls and skipped siblings when tool_executing precedes tool_result', async () => {
  await processSSEStream(events([
    ['chat', { chat_id: 'chat', message_id: 'answer' }],
    ['tool_executing', { id: 'call-valid-1', name: 'read_url', arguments: '{"url":"https://example.com"}' }],
    ['tool_result', { id: 'call-valid-1', name: 'read_url', result: '{"error":"Tool call skipped"}', status: 'error' }],
    ['tool_executing', { id: 'call-trunc-2', name: 'sandbox_write_file', arguments: '{"_truncated":true}' }],
    ['tool_result', { id: 'call-trunc-2', name: 'sandbox_write_file', result: '{"error":"Tool call truncated"}', status: 'error' }],
  ]));

  expect(get(messages)[0].toolExecutions).toEqual([
    {
      id: 'call-valid-1',
      name: 'read_url',
      arguments: '{"url":"https://example.com"}',
      status: 'error',
      result: { error: 'Tool call skipped' },
    },
    {
      id: 'call-trunc-2',
      name: 'sandbox_write_file',
      arguments: '{"_truncated":true}',
      status: 'error',
      result: { error: 'Tool call truncated' },
    },
  ]);
  expect(get(messages)[0].contentBlocks).toEqual([
    { type: 'tool', executionId: 'call-valid-1' },
    { type: 'tool', executionId: 'call-trunc-2' },
  ]);
});

it('populates message.sources on non-research messages from sources SSE events', async () => {
  await processSSEStream(events([
    ['chat', { chat_id: 'chat', message_id: 'search-msg' }],
    ['sources', {
      sources: [
        { num: 1, title: 'Docs', url: 'https://docs.example.org/guide', domain: 'docs.example.org' },
        { num: 2, title: 'Blog', url: 'https://blog.example.org/post', domain: 'blog.example.org' },
      ],
    }],
    ['content', { text: 'Grounded answer [1][2].' }],
  ]));

  const msg = get(messages).find((m) => m.id === 'search-msg');
  expect(msg?.sources).toEqual([
    { num: 1, title: 'Docs', url: 'https://docs.example.org/guide', domain: 'docs.example.org' },
    { num: 2, title: 'Blog', url: 'https://blog.example.org/post', domain: 'blog.example.org' },
  ]);
  expect(msg?.research).toBeUndefined();
});

it('replaces content and trailing text blocks on content_replace while preserving tool blocks', async () => {
  await processSSEStream(events([
    ['chat', { chat_id: 'chat', message_id: 'search-msg' }],
    ['content', { text: 'Checking ' }],
    ['tool_executing', { id: 'search-1', name: 'web_search', arguments: '{"query":"q"}' }],
    ['tool_result', { id: 'search-1', name: 'web_search', result: '{"status":"success","results":[]}', status: 'completed' }],
    ['content', { text: 'Answer [1].\n\n## Sources\n[1] Fake - https://evil.example' }],
    ['content_replace', { text: 'Checking Answer [1].' }],
  ]));

  const msg = get(messages).find((m) => m.id === 'search-msg');
  expect(msg?.content).toBe('Checking Answer [1].');
  expect(msg?.contentBlocks).toEqual([
    { type: 'text', content: 'Checking ' },
    { type: 'tool', executionId: 'search-1' },
    { type: 'text', content: 'Answer [1].' },
  ]);
});

it('streams subagent_progress, subagent_result, subagent_error, and steering_applied into research snapshot', async () => {
  const chunk1 = 'a'.repeat(1500);
  const chunk2 = 'b'.repeat(1000);
  const longResult = 'R'.repeat(900);
  const longError = 'E'.repeat(750);
  await processSSEStream(events([
    ['chat', { chat_id: 'research-chat', message_id: 'answer', run_id: 'run-1', task_kind: 'research' }],
    ['subagent_spawned', { task_id: 'agent-1', kind: 'search', goal: 'Search facts' }],
    ['subagent_spawned', { task_id: 'agent-2', kind: 'sandbox', goal: 'Run analysis' }],
    ['subagent_progress', { task_id: 'agent-1', detail: chunk1 }],
    ['subagent_progress', { task_id: 'agent-1', detail: chunk2 }],
    ['subagent_progress', { task_id: 'agent-3', detail: 'early progress' }],
    ['subagent_result', { task_id: 'agent-1', kind: 'search', goal: 'Search facts', result: { summary: longResult } }],
    ['subagent_error', { task_id: 'agent-2', message: longError }],
    ['steering_applied', { id: 's-1', instruction: 'Focus on 2026 benchmarks' }],
    ['research_snapshot', {
      snapshot: {
        progress: [{ phase: 'searching', detail: 'Snapshot status' }],
        subagents: {
          'agent-1': {
            task_id: 'agent-1',
            kind: 'search',
            status: 'done',
            goal: 'Search facts',
            detail: 'b'.repeat(100),
            result: longResult.slice(0, 600),
          },
          'agent-2': {
            task_id: 'agent-2',
            kind: 'sandbox',
            status: 'error',
            goal: 'Run analysis',
            error: longError.slice(0, 500),
          },
        },
        sources: [],
        truncated: false,
      },
    }],
    ['research_snapshot', {
      snapshot: {
        progress: [{ phase: 'synthesizing', detail: 'Later snapshot without subagents' }],
        sources: [],
        truncated: false,
      },
    }],
  ]));

  const snapshot = get(messages).find((m) => m.id === 'answer')?.research?.snapshot;
  expect(snapshot?.subagents?.['agent-1']).toMatchObject({
    task_id: 'agent-1',
    kind: 'search',
    status: 'done',
    goal: 'Search facts',
    result: longResult,
  });
  expect(snapshot?.subagents?.['agent-1']?.detail).toBe('a'.repeat(1000) + 'b'.repeat(1000));
  expect(snapshot?.subagents?.['agent-1']?.detail?.length).toBe(2000);
  expect(snapshot?.subagents?.['agent-2']).toMatchObject({
    task_id: 'agent-2',
    kind: 'sandbox',
    status: 'error',
    goal: 'Run analysis',
    error: longError,
  });
  expect(snapshot?.subagents?.['agent-3']).toMatchObject({
    task_id: 'agent-3',
    status: 'running',
    detail: 'early progress',
  });
  expect(snapshot?.progress).toContainEqual({ phase: 'synthesizing', detail: 'Later snapshot without subagents' });
  expect(snapshot?.progress).toContainEqual({ phase: 'steering', detail: 'Focus on 2026 benchmarks' });
});

it('deduplicates steering steps already present in incoming research_snapshot', async () => {
  await processSSEStream(events([
    ['chat', { chat_id: 'research-chat', message_id: 'answer', run_id: 'run-1', task_kind: 'research' }],
    ['steering_applied', { id: 's-1', instruction: 'Focus on 2026 benchmarks' }],
    ['research_snapshot', {
      snapshot: {
        progress: [
          { phase: 'searching', detail: 'Snapshot status' },
          { phase: 'steering', detail: 'Focus on 2026 benchmarks' },
        ],
      },
    }],
  ]));

  const progress = get(messages).find((m) => m.id === 'answer')?.research?.snapshot.progress ?? [];
  expect(progress.filter((step) => step.phase === 'steering')).toEqual([
    { phase: 'steering', detail: 'Focus on 2026 benchmarks' },
  ]);
});

it('creates placeholder subagent on early subagent_progress and records steering progress step', async () => {
  await processSSEStream(events([
    ['chat', { chat_id: 'research-chat', message_id: 'answer', run_id: 'run-1', task_kind: 'research' }],
    ['subagent_progress', { task_id: 'agent-3', detail: 'early progress' }],
    ['steering_applied', { id: 's-1', instruction: 'Focus on 2026 benchmarks' }],
  ]));

  const snapshot = get(messages).find((m) => m.id === 'answer')?.research?.snapshot;
  expect(snapshot?.subagents?.['agent-3']).toMatchObject({
    task_id: 'agent-3',
    status: 'running',
    detail: 'early progress',
  });
  expect(snapshot?.progress).toEqual([
    { phase: 'steering', detail: 'Focus on 2026 benchmarks' },
  ]);
});

it('preserves longer live subagent fields, un-synced subagents, steering steps, sources, and searchImages during research run polling projection', () => {
  const localLongDetail = 'x'.repeat(1200);
  const localLongResult = 'y'.repeat(900);
  const localLongError = 'z'.repeat(700);
  const existingMsg = {
    id: 'answer',
    chat_id: 'chat-1',
    role: 'assistant' as const,
    content: 'Draft',
    created_at: '',
    sources: [{ num: 1, title: 'Src', url: 'https://example.org', domain: 'example.org' }],
    searchImages: [{ img_src: 'https://img.example.org/1.jpg', source_url: 'https://example.org', title: 'Pic' }],
    research: {
      runId: 'run-1',
      status: 'running' as const,
      revision: 1,
      contextVersion: 1,
      cancelRequested: false,
      streamedContent: 'Draft',
      snapshot: {
        progress: [{ phase: 'steering', detail: 'Compare EU and US rules' }],
        subagents: {
          'agent-1': { task_id: 'agent-1', kind: 'search', status: 'done', goal: 'Search', detail: localLongDetail, result: localLongResult },
          'agent-2': { task_id: 'agent-2', kind: 'sandbox', status: 'error', goal: 'Run', error: localLongError },
          'agent-3': { task_id: 'agent-3', kind: 'search', status: 'running', goal: 'Early', detail: 'in flight' },
        },
      },
    },
  };
  const projected = projectResearchRun(
    existingMsg,
    {
      runId: 'run-1',
      status: 'running',
      revision: 2,
      contextVersion: 1,
      cancelRequested: false,
      snapshot: {
        progress: [{ phase: 'searching', detail: 'Server progress' }],
        subagents: {
          'agent-1': { task_id: 'agent-1', kind: 'search', status: 'done', goal: 'Search', detail: 'x'.repeat(200), result: 'y'.repeat(400) },
          'agent-2': { task_id: 'agent-2', kind: 'sandbox', status: 'error', goal: 'Run', error: 'z'.repeat(300) },
        },
      },
      message: { id: 'answer', content: 'Draft updated', artifacts: [] },
    },
    'answer',
    newResearchReportFreshness(existingMsg),
  );
  expect(projected.research?.snapshot.subagents?.['agent-1']?.detail).toBe(localLongDetail);
  expect(projected.research?.snapshot.subagents?.['agent-1']?.result).toBe(localLongResult);
  expect(projected.research?.snapshot.subagents?.['agent-2']?.error).toBe(localLongError);
  expect(projected.research?.snapshot.subagents?.['agent-3']).toMatchObject({
    task_id: 'agent-3',
    status: 'running',
    detail: 'in flight',
  });
  expect(projected.research?.snapshot.progress).toEqual([
    { phase: 'searching', detail: 'Server progress' },
    { phase: 'steering', detail: 'Compare EU and US rules' },
  ]);
  expect(projected.sources).toEqual(existingMsg.sources);
  expect(projected.searchImages).toEqual(existingMsg.searchImages);
});

it('keeps up to 50 research sources and merges updated metadata in place by URL', async () => {
  const initialSources = Array.from({ length: 42 }, (_, idx) => {
    const num = idx + 1;
    return {
      num,
      title: `Initial ${num}`,
      url: `https://s${num}.example.org/p`,
      domain: `s${num}.example.org`,
    };
  });
  const followUpSources = [
    { num: 2, title: 'Upgraded Title', url: 'https://s2.example.org/p', domain: 'upgraded.example.org' },
    { title: 'Title Only Update', url: 'https://s3.example.org/p' },
    { title: '', url: 'https://s4.example.org/p' },
    ...Array.from({ length: 15 }, (_, idx) => {
      const num = 43 + idx;
      return {
        num,
        title: `Extra ${num}`,
        url: `https://s${num}.example.org/p`,
        domain: `s${num}.example.org`,
      };
    }),
  ];

  await processSSEStream(events([
    ['chat', { chat_id: 'research-chat', message_id: 'answer', run_id: 'run-1', task_kind: 'research' }],
    ['sources', { sources: initialSources }],
    ['sources', { sources: followUpSources }],
  ]));

  const sources = get(messages).find((m) => m.id === 'answer')?.research?.snapshot.sources ?? [];
  expect(sources).toHaveLength(50);
  expect(sources[0].url).toBe('https://s1.example.org/p');
  expect(sources[49].url).toBe('https://s50.example.org/p');
  expect(sources[1]).toEqual({
    num: 2,
    title: 'Upgraded Title',
    url: 'https://s2.example.org/p',
    domain: 'upgraded.example.org',
  });
  expect(sources[2]).toEqual({
    num: 3,
    title: 'Title Only Update',
    url: 'https://s3.example.org/p',
    domain: 's3.example.org',
  });
  expect(sources[3]).toEqual({
    num: 4,
    title: 'Initial 4',
    url: 'https://s4.example.org/p',
    domain: 's4.example.org',
  });
});

it('increments streamed artifact versions sequentially from prior chat messages', async () => {
  messages.set([
    {
      id: 'earlier-assistant',
      chat_id: 'chat-1',
      role: 'assistant',
      content: 'Earlier response',
      created_at: '',
      artifacts: [
        {
          id: 'art-1',
          identifier: 'report',
          type: 'code',
          title: 'v1',
          content: 'old',
          version: 1,
        },
      ],
    },
    {
      id: 'streaming',
      chat_id: 'chat-1',
      role: 'assistant',
      content: '',
      created_at: '',
    },
  ]);

  await processSSEStream(events([
    ['chat', { chat_id: 'chat-1', message_id: 'assistant-2' }],
    ['content', { text: '<artifact identifier="report" type="code" title="v2">code</artifact>' }],
    ['content', { text: ' trailing text' }],
  ]));

  const streamed = get(messages).find((m) => m.id === 'assistant-2');
  expect(streamed?.artifacts).toHaveLength(1);
  expect(streamed?.artifacts?.[0]).toMatchObject({
    identifier: 'report',
    title: 'v2',
    content: 'code',
    version: 2,
  });
});
