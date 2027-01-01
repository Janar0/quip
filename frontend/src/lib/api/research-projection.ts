import type { MessageInfo, ResearchRunInfo, ResearchRunStatus, ResearchSnapshotInfo, ResearchStatusInfo } from '$lib/stores/chat';

const MAX_SUBAGENTS = 8;
const MAX_PROGRESS_ENTRIES = 40;

let researchReportRequestSequence = 0;

export function isActiveResearch(status: ResearchRunStatus): boolean {
  return status === 'queued' || status === 'running' || status === 'cancelling';
}

export function mergeResearchSubagents(
  local: ResearchSnapshotInfo['subagents'],
  incoming: ResearchSnapshotInfo['subagents'],
): ResearchSnapshotInfo['subagents'] {
  if (!incoming) return local;
  if (!local) return incoming;
  const merged: NonNullable<ResearchSnapshotInfo['subagents']> = {};
  for (const [taskId, localAgent] of Object.entries(local)) {
    if (!(taskId in incoming) && localAgent.status !== 'running') {
      merged[taskId] = localAgent;
    }
  }
  for (const [taskId, serverAgent] of Object.entries(incoming)) {
    const localAgent = local[taskId];
    if (!localAgent) {
      merged[taskId] = serverAgent;
      continue;
    }
    const nextAgent = { ...serverAgent };
    for (const field of ['detail', 'result', 'error'] as const) {
      if (localAgent[field] && localAgent[field].length > (serverAgent[field]?.length ?? 0)) {
        nextAgent[field] = localAgent[field];
      }
    }
    merged[taskId] = nextAgent;
  }
  for (const [taskId, localAgent] of Object.entries(local)) {
    if (!(taskId in incoming) && localAgent.status === 'running') {
      merged[taskId] = localAgent;
    }
  }
  const entries = Object.entries(merged);
  return entries.length > MAX_SUBAGENTS ? Object.fromEntries(entries.slice(-MAX_SUBAGENTS)) : merged;
}

function steeringKey(step: ResearchStatusInfo): string {
  return `${step.phase}\0${step.detail ?? ''}`;
}

export function mergeResearchSnapshot(
  local: ResearchSnapshotInfo | undefined,
  incoming: ResearchSnapshotInfo | undefined,
): ResearchSnapshotInfo {
  const safeIncoming = incoming ?? {};
  if (!local) return safeIncoming;

  const merged: ResearchSnapshotInfo = { ...safeIncoming };

  const mergedSubagents = mergeResearchSubagents(local.subagents, safeIncoming.subagents);
  if (mergedSubagents !== undefined) {
    merged.subagents = mergedSubagents;
  }

  const localSteering = (local.progress ?? []).filter((step) => step.phase === 'steering');
  if (localSteering.length > 0) {
    const incomingProgress = safeIncoming.progress ?? [];
    const seen = new Set(
      incomingProgress
        .filter((step) => step.phase === 'steering')
        .map(steeringKey),
    );
    const missingSteering: ResearchStatusInfo[] = [];
    for (const step of localSteering) {
      const key = steeringKey(step);
      if (!seen.has(key)) {
        seen.add(key);
        missingSteering.push(step);
      }
    }
    if (missingSteering.length > 0) {
      merged.progress = [...incomingProgress, ...missingSteering].slice(-MAX_PROGRESS_ENTRIES);
    }
  }

  return merged;
}

export type ResearchReportFreshness = {
  requestId: number;
  streamedContentAtRequest: string | null;
  statusAtRequest: ResearchRunStatus | null;
  contentAtRequest: string | null;
};

export function newResearchReportFreshness(
  message: Pick<MessageInfo, 'content' | 'research'> | undefined,
  fallbackStatus: ResearchRunStatus | null = null,
): ResearchReportFreshness {
  return {
    requestId: ++researchReportRequestSequence,
    streamedContentAtRequest: message?.research?.streamedContent ?? null,
    statusAtRequest: message?.research?.status ?? fallbackStatus,
    contentAtRequest: message?.content ?? null,
  };
}

export function projectResearchRun(
  message: MessageInfo,
  run: ResearchRunInfo,
  streamingMessageId: string | null,
  freshness: ResearchReportFreshness,
): MessageInfo {
  if (
    message.research?.runId === run.runId
    && (
      message.research.revision > run.revision
      || (message.research.reportSyncRequestId ?? 0) > freshness.requestId
    )
  ) return message;
  const saved = run.message;
  const previousSaved = message.research?.message;
  const localTextCameFromStream = message.research?.streamedContent === message.content;
  const sameMessageStreaming = streamingMessageId === message.id;
  const currentStatus = message.research?.status ?? freshness.statusAtRequest;
  const streamUnchangedSinceRequest = freshness.streamedContentAtRequest === (message.research?.streamedContent ?? null);
  const statusUnchangedSinceRequest = freshness.statusAtRequest === currentStatus;
  const responseIsCurrent = freshness.requestId >= (message.research?.reportSyncRequestId ?? 0);
  const canSyncReport = streamUnchangedSinceRequest
    && statusUnchangedSinceRequest
    && responseIsCurrent
    && (!sameMessageStreaming || !isActiveResearch(run.status))
    && message.role === 'assistant'
    && saved?.id === message.id
    && (!previousSaved || message.content === previousSaved.content || localTextCameFromStream);
  const projectedSnapshot = message.research?.runId === run.runId
    ? mergeResearchSnapshot(message.research.snapshot, run.snapshot)
    : (run.snapshot ?? {});
  const projectedResearch: ResearchRunInfo = {
    ...run,
    snapshot: projectedSnapshot,
    status: statusUnchangedSinceRequest ? run.status : currentStatus ?? run.status,
    reportSyncStreamedContent: freshness.streamedContentAtRequest,
    reportSyncStatusAtRequest: freshness.statusAtRequest,
    reportSyncRequestId: freshness.requestId,
    ...(message.research?.streamedContent !== undefined
      ? { streamedContent: message.research.streamedContent }
      : {}),
  };
  return canSyncReport
    ? { ...message, content: saved.content, artifacts: saved.artifacts ?? message.artifacts, research: projectedResearch }
    : { ...message, research: projectedResearch };
}
