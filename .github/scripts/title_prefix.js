// Copyright (c) Microsoft. All rights reserved.

const PREFIX_LABELS = Object.freeze({
  python: 'Python',
  java: 'Java',
  '.NET': '.Net',
});

function escapeRegExp(value) {
  return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function addTitlePrefix(title, prefix) {
  const knownPrefixes = Object.values(PREFIX_LABELS);
  const prefixPattern = knownPrefixes.map(escapeRegExp).join('|');
  const leadingPrefix = new RegExp(`^(${prefixPattern}):\\s*`, 'i');
  const prefixes = [];
  let remainder = title;

  while (true) {
    const match = remainder.match(leadingPrefix);
    if (!match) {
      break;
    }
    prefixes.push(knownPrefixes.find((knownPrefix) =>
      knownPrefix.toLowerCase() === match[1].toLowerCase()));
    remainder = remainder.slice(match[0].length);
  }

  if (prefixes.some((existingPrefix) => existingPrefix.toLowerCase() === prefix.toLowerCase())) {
    return `${prefixes.join(': ')}: ${remainder}`;
  }

  return `${prefix}: ${title}`;
}

/** Add title prefixes for all prefix labels currently on an issue or PR. */
async function syncTitleFromLabels({ github, context, core, kind, number }) {
  const params = { ...context.repo };
  let item;
  if (kind === 'issue') {
    ({ data: item } = await github.rest.issues.get({ ...params, issue_number: number }));
  } else if (kind === 'pull_request') {
    ({ data: item } = await github.rest.pulls.get({ ...params, pull_number: number }));
  } else {
    throw new Error(`Unrecognized item kind: ${kind}`);
  }

  const labels = item.labels.map((label) => (typeof label === 'string' ? label : label.name));
  let newTitle = item.title;
  for (const [label, prefix] of Object.entries(PREFIX_LABELS)) {
    if (labels.includes(label)) {
      newTitle = addTitlePrefix(newTitle, prefix);
    }
  }

  if (newTitle === item.title) {
    core.info('Title already matches current labels.');
    return { updated: false, newTitle };
  }

  if (kind === 'issue') {
    await github.rest.issues.update({ ...params, issue_number: number, title: newTitle });
  } else {
    await github.rest.pulls.update({ ...params, pull_number: number, title: newTitle });
  }
  core.info(`Updated title to "${newTitle}".`);
  return { updated: true, newTitle };
}

module.exports = { PREFIX_LABELS, addTitlePrefix, syncTitleFromLabels };
