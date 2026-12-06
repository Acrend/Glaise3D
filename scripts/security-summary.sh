#!/bin/sh
# Prints a short Markdown summary of the reports written by `task security` in data/security/.
set -eu
dir=data/security
count() { grep -o "$2" "$1" 2>/dev/null | wc -l | tr -d ' '; }
echo "## Security reports"
echo
echo "| Check | Findings |"
echo "| --- | --- |"
echo "| Secrets in the git history (gitleaks) | $(count "$dir/gitleaks.json" '"RuleID"') |"
echo "| Vulnerabilities and settings (trivy) | $(count "$dir/audit.sarif" '"ruleId"') |"
echo "| Components in the bill of materials | $(count "$dir/sbom.cdx.json" '"bom-ref"') |"
echo
echo "The full reports are in the \`security-reports\` artefact of this run."
