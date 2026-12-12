// Copyright (c) Microsoft. All rights reserved.

// Helpers for label-pr.yml, which runs from workflow_run on the default branch.

const { resolveWorkflowRunPullRequests } = require('./workflow_run_pull_requests.js');

/**
 * Return the inspected revision of a PR, or null if the PR changes .github/workflows/.
 * Throws if the PR changes during inspection or the file list is incomplete.
 */
async function inspectPullRequest({ github, context, core, pullNumber }) {
  const params = { ...context.repo, pull_number: pullNumber };
  const { data: initial } = await github.rest.pulls.get(params);
  if (!Number.isSafeInteger(initial.changed_files) || initial.changed_files < 0
      || initial.changed_files > 3000 || !initial.head?.sha || !initial.base?.sha) {
    throw new Error('Cannot inspect the complete PR revision and file list (GitHub returns at most 3000 files).');
  }

  const files = await github.paginate(github.rest.pulls.listFiles, { ...params, per_page: 100 });
  const { data: current } = await github.rest.pulls.get(params);
  if (files.length !== initial.changed_files
      || current.changed_files !== initial.changed_files
      || current.head?.sha !== initial.head.sha
      || current.base?.sha !== initial.base.sha) {
    throw new Error('The PR changed during inspection or GitHub returned an incomplete file list. Rerun the workflow.');
  }

  const changesWorkflows = files.some(({ filename, previous_filename }) =>
    filename.startsWith('.github/workflows/') || previous_filename?.startsWith('.github/workflows/'));
  if (changesWorkflows) {
    core.notice(`Skipping labeling for PR #${pullNumber} because it changes .github/workflows/.`);
    return null;
  }
  return { pr_number: pullNumber, head_sha: initial.head.sha, base_sha: initial.base.sha };
}

/** Resolve the PRs of the triggering run and inspect each before granting a writer job its revision. */
async function inspectWorkflowRunPullRequests({ github, context, core }) {
  const pullRequests = await resolveWorkflowRunPullRequests({ github, context, core });
  const revisions = [];
  for (const pullRequest of pullRequests) {
    const revision = await inspectPullRequest({ github, context, core, pullNumber: pullRequest.number });
    if (revision && revision.head_sha !== pullRequest.head.sha) {
      // A push after resolution starts its own trigger run, so leave that revision to it.
      core.notice(`PR #${pullRequest.number} head changed during inspection; skipping.`);
    } else if (revision) {
      revisions.push(revision);
    }
  }
  return revisions;
}

module.exports = { inspectPullRequest, inspectWorkflowRunPullRequests };
