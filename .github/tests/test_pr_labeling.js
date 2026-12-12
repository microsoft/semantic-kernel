// Copyright (c) Microsoft. All rights reserved.

const { describe, it } = require('node:test');
const assert = require('node:assert/strict');

const { addTitlePrefix, syncTitleFromLabels } = require('../scripts/title_prefix.js');
const { inspectWorkflowRunPullRequests } = require('../scripts/pr_label_writer.js');
const {
  assertPRRevisionMatches,
  resolveWorkflowRunPullRequests,
} = require('../scripts/workflow_run_pull_requests.js');

const repo = { owner: 'microsoft', repo: 'semantic-kernel' };
const core = { info() {}, notice() {} };

function workflowRunContext(overrides = {}) {
  return {
    repo,
    payload: {
      workflow_run: {
        event: 'pull_request',
        head_sha: 'head1',
        head_branch: 'feature',
        head_repository: { full_name: 'contributor/semantic-kernel', owner: { login: 'contributor' } },
        ...overrides,
      },
    },
  };
}

function pr(number, { headSha = 'head1', headRepo = 'contributor/semantic-kernel', baseSha = 'base1', changedFiles = 1 } = {}) {
  return {
    number,
    changed_files: changedFiles,
    head: { sha: headSha, repo: { full_name: headRepo } },
    base: { sha: baseSha },
  };
}

describe('Workflow run PR resolution', () => {
  it('matches open PRs by head repository, branch, and SHA', async () => {
    const github = {
      rest: { pulls: { list: 'list' } },
      paginate: async (method, params) => {
        assert.equal(method, 'list');
        assert.deepEqual(params, { ...repo, state: 'open', head: 'contributor:feature', per_page: 100 });
        return [pr(1), pr(2, { headSha: 'stale' }), pr(3, { headRepo: 'other/semantic-kernel' }), pr(4)];
      },
    };
    const matches = await resolveWorkflowRunPullRequests({ github, context: workflowRunContext(), core });
    assert.deepEqual(matches.map((match) => match.number), [1, 4]);
  });

  it('rejects runs that did not come from pull_request', async () => {
    await assert.rejects(
      resolveWorkflowRunPullRequests({ github: {}, context: workflowRunContext({ event: 'push' }), core }),
      /workflow_run event for a pull_request run/,
    );
  });

  it('refuses to mutate a PR whose revision changed', async () => {
    const github = { rest: { pulls: { get: async () => ({ data: pr(1, { headSha: 'head2' }) }) } } };
    await assert.rejects(
      assertPRRevisionMatches({
        github, context: { repo }, pullNumber: 1, expectedHeadSha: 'head1', expectedBaseSha: 'base1',
      }),
      /changed after workflow inspection/,
    );
  });
});

describe('PR label writer inspection', () => {
  function githubWithFiles(filesByPr) {
    return {
      rest: { pulls: { list: 'list', listFiles: 'listFiles', get: async ({ pull_number }) => ({
        data: pr(pull_number, { changedFiles: filesByPr[pull_number].length }),
      }) } },
      paginate: async (method, params) => (method === 'list'
        ? Object.keys(filesByPr).map((number) => pr(Number(number)))
        : filesByPr[params.pull_number]),
    };
  }

  it('returns inspected revisions and skips PRs that change workflows', async () => {
    const github = githubWithFiles({
      1: [{ filename: 'python/semantic_kernel/kernel.py' }],
      2: [{ filename: '.github/workflows/label-pr.yml' }],
      3: [{ filename: 'docs/a.md', previous_filename: '.github/workflows/old.yml' }],
    });
    assert.deepEqual(
      await inspectWorkflowRunPullRequests({ github, context: workflowRunContext(), core }),
      [{ pr_number: 1, head_sha: 'head1', base_sha: 'base1' }],
    );
  });

  it('fails when the file list is incomplete', async () => {
    const github = githubWithFiles({ 1: [{ filename: 'a.py' }] });
    github.paginate = async (method) => (method === 'list' ? [pr(1)] : []);
    await assert.rejects(
      inspectWorkflowRunPullRequests({ github, context: workflowRunContext(), core }),
      /incomplete file list/,
    );
  });
});

describe('Title prefixes', () => {
  it('adds, normalizes, and keeps prefixes', () => {
    assert.equal(addTitlePrefix('Fix bug', 'Python'), 'Python: Fix bug');
    assert.equal(addTitlePrefix('python: Fix bug', 'Python'), 'Python: Fix bug');
    assert.equal(addTitlePrefix('Python: Fix bug', 'Python'), 'Python: Fix bug');
    assert.equal(addTitlePrefix('Xnet fix', '.Net'), '.Net: Xnet fix');
  });

  it('updates a PR title from its current labels', async () => {
    const updates = [];
    let title = 'Fix bug';
    const github = {
      rest: {
        pulls: {
          get: async () => ({ data: { title, labels: [{ name: 'python' }, { name: '.NET' }] } }),
          update: async (params) => {
            updates.push(params);
            title = params.title;
          },
        },
      },
    };
    const result = await syncTitleFromLabels({ github, context: { repo }, core, kind: 'pull_request', number: 7 });
    assert.equal(result.newTitle, '.Net: Python: Fix bug');
    const repeatedResult = await syncTitleFromLabels({
      github, context: { repo }, core, kind: 'pull_request', number: 7,
    });
    assert.equal(repeatedResult.updated, false);
    assert.equal(repeatedResult.newTitle, '.Net: Python: Fix bug');
    assert.deepEqual(updates, [{ ...repo, pull_number: 7, title: '.Net: Python: Fix bug' }]);
  });

  it('does not write when the issue title already matches', async () => {
    const github = {
      rest: {
        issues: {
          get: async () => ({ data: { title: 'Java: Fix bug', labels: ['java', 'bug'] } }),
          update: async () => assert.fail('Should not update the title'),
        },
      },
    };
    const result = await syncTitleFromLabels({ github, context: { repo }, core, kind: 'issue', number: 7 });
    assert.equal(result.updated, false);
  });
});
