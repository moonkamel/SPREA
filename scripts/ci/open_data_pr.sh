#!/usr/bin/env bash
# Commits a data refresh on a monthly branch and asks for it to be merged.
# Usage: open_data_pr.sh <branch prefix> <title> <body file> <path>...
# Opens a pull request when the repository lets GitHub Actions do so; else
# (setting "Allow GitHub Actions to create and approve pull requests" off)
# opens an issue with the link that creates the pull request in one click.
set -euo pipefail
prefix=$1 title=$2 body=$3
shift 3
git add "$@"
git diff --cached --quiet && { echo "No change"; exit 0; }
python scripts/ci/data_changed.py "$@" || { echo "Only the date stamps changed: nothing to publish"; exit 0; }
month=$(date +%Y-%m)
branch="$prefix/$month"
base=${BASE_BRANCH:-main}
git config user.name "github-actions[bot]"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
git checkout -b "$branch"
git commit -q -m "$title"
git push --force origin "$branch"
existing=$(gh pr list --head "$branch" --state open --json number --jq '.[0].number' 2>/dev/null || true)
[ -n "$existing" ] && { echo "Pull request #$existing updated"; exit 0; }
if gh pr create --base "$base" --head "$branch" --title "$title" --body-file "$body"; then
  exit 0
fi
echo "Pull request refused for GitHub Actions: opening an issue instead"
compare="${GITHUB_SERVER_URL}/${GITHUB_REPOSITORY}/compare/${base}...${branch}?expand=1"
{
  echo "Les données de la branche \`$branch\` sont prêtes."
  echo
  echo "**[Créer la pull request]($compare)**, puis la fusionner pour mettre le site à jour."
  echo
  cat "$body"
} > issue.md
open=$(gh issue list --state open --search "\"$title\" in:title" --json number --jq '.[0].number' 2>/dev/null || true)
if [ -n "$open" ]; then
  gh issue comment "$open" --body-file issue.md
else
  gh issue create --title "$title" --body-file issue.md
fi
