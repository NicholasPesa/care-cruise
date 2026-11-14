import json
from pathlib import Path

from django.core.management.base import BaseCommand

from cruise import reports


class Command(BaseCommand):
    help = "Execute the six business analyses against the connected database and write real results to docs/ and sql/analyses/."

    def handle(self, *args, **options):
        root = Path(__file__).resolve().parents[3]
        (root / "sql" / "analyses").mkdir(exist_ok=True)
        (root / "docs").mkdir(exist_ok=True)
        md = ["# Six SQL business analyses — actual execution results", "",
              "Executed with `manage.py run_analyses` against NTN_CARE_PART2 (synthetic demonstration data).", ""]
        payload = {}
        for key in reports.REPORTS:
            r = reports.run(key)
            (root / "sql" / "analyses" / f"{key}.sql").write_text(f"-- {key.upper()}: {r['title']}\n-- Construct: {r['construct']}\n-- Business question: {r['question']}\n{r['sql']};\n")
            md += [f"## {key.upper()} — {r['title']}", "", f"**Construct:** {r['construct']}", "", f"**Business question:** {r['question']}", "",
                   "```sql", r["sql"], "```", "", f"**Result ({len(r['rows'])} rows):**", "",
                   "| " + " | ".join(r["columns"]) + " |", "|" + "---|" * len(r["columns"])]
            md += ["| " + " | ".join("NULL" if v is None else str(v) for v in row) + " |" for row in r["rows"]]
            md.append("")
            payload[key] = {"title": r["title"], "columns": r["columns"], "rows": [[None if v is None else str(v) for v in row] for row in r["rows"]]}
            self.stdout.write(f"{key}: {len(r['rows'])} rows")
        (root / "docs" / "analysis_results.md").write_text("\n".join(md))
        (root / "docs" / "analysis_results.json").write_text(json.dumps(payload, indent=1))
        self.stdout.write(self.style.SUCCESS("Wrote docs/analysis_results.md, docs/analysis_results.json and sql/analyses/q1-q6.sql"))
