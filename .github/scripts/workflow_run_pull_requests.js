// Copyright (c) Microsoft. All rights reserved.

// Helpers for privileged workflows started by workflow_run after a read-only pull_request trigger.
// They never trust data produced by the triggering run: PRs are resolved through the GitHub API.

/** Build a pull_request-like context for one PR. Context.repo is a getter that spread does not copy. */
function createPullRequestContext(context, pullRequest) {
  const repo = context.repo;
  return {
    eventName: 'pull_request',
    repo,
    issue: { ...repo, number: pullRequest.number },
    payload: { pull_request: pullRequest },
  };
}

/** Find all open PRs whose head matches the triggering pull_request workflow run. */
async function resolveWorkflowRunPullRequests({ github, context, core }) {
  const run = context.payload.workflow_run;
  const headOwner = run?.head_repository?.owner?.login;
  const headRepo = run?.head_repository?.full_name;
  if (run?.event !== 'pull_request' || !run.head_sha || !run.head_branch || !headOwner || !headRepo) {
    throw new Error('This script must be run from a workflow_run event for a pull_request run.');
  }

  const candidates = await github.paginate(github.rest.pulls.list, {
    ...context.repo, state: 'open', head: `${headOwner}:${run.head_branch}`, per_page: 100,
  });
  const matches = candidates.filter((pullRequest) =>
    pullRequest.head?.sha === run.head_sha
      && pullRequest.head?.repo?.full_name?.toLowerCase() === headRepo.toLowerCase());
  if (matches.length === 0) {
    // A newer push starts another trigger run, so a stale run can be skipped.
    core.notice(`Found no open PRs for head ${run.head_sha}; skipping.`);
  }
  return matches;
}

/** Fail if a PR moved after it was inspected. */
async function assertPRRevisionMatches({ github, context, pullNumber, expectedHeadSha, expectedBaseSha }) {
  if (!expectedHeadSha || !expectedBaseSha) {
    throw new Error('Missing inspected PR head or base SHA; refusing to mutate the PR.');
  }
  const { data: current } = await github.rest.pulls.get({ ...context.repo, pull_number: pullNumber });
  if (current.head?.sha !== expectedHeadSha || current.base?.sha !== expectedBaseSha) {
    throw new Error('PR head or base changed after workflow inspection; refusing to mutate the PR.');
  }
}

module.exports = { assertPRRevisionMatches, createPullRequestContext, resolveWorkflowRunPullRequests };
