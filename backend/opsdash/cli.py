"""opsdash command line: generate | validate | migrate | ingest | transform | report | run | demo."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path

from opsdash.config import BACKEND_DIR, get_settings
from opsdash.db import connect, migrate
from opsdash.generate import DEFAULT_DAYS, DEFAULT_ORDERS_PER_DAY, DEFAULT_START, generate
from opsdash.ingest import ingest_file, source_files
from opsdash.pipeline import transform
from opsdash.validate import read_source, validate


def _raw_dir(args: argparse.Namespace) -> Path:
    return Path(args.data_dir) if args.data_dir else get_settings().data_dir / "raw"


def cmd_generate(args: argparse.Namespace) -> int:
    result = generate(
        _raw_dir(args), seed=args.seed, start=args.start, days=args.days, orders_per_day=args.orders_per_day
    )
    print(
        f"wrote {len(result.files)} files, {result.rows} rows, {len(result.injected)} injected defects "
        f"-> {_raw_dir(args)}"
    )
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    """Dry run: report what would be rejected or flagged, without touching the database."""
    worst = 0
    for path in source_files(_raw_dir(args)):
        result = validate(read_source(path))
        rules = Counter(f"{i.severity}:{i.rule}" for i in result.issues)
        print(
            f"{path.name}: {result.rows_read} rows, {len(result.clean)} valid, {result.rejected_rows} rejected, "
            f"{result.warned_rows} warnings  {dict(sorted(rules.items()))}"
        )
        worst = max(worst, 1 if result.rejected_rows else 0)
    return 0


def cmd_migrate(_: argparse.Namespace) -> int:
    with connect(get_settings().database_url) as conn:
        applied = migrate(conn)
    print("applied: " + (", ".join(applied) if applied else "nothing (up to date)"))
    return 0


def cmd_reset_db(args: argparse.Namespace) -> int:
    """Drop and recreate the opsdash schemas. Refuses unless the database name ends in _test/_e2e or --force."""
    url = get_settings().database_url
    name = url.rsplit("/", 1)[-1].split("?", 1)[0]
    if not args.yes:
        print("refusing: pass --yes to confirm dropping all pipeline data", file=sys.stderr)
        return 2
    if not (name.endswith(("_test", "_e2e")) or args.force):
        print(f"refusing to reset database '{name}' (not *_test/*_e2e); use --force if you mean it", file=sys.stderr)
        return 2
    with connect(url) as conn:
        conn.execute("DROP SCHEMA IF EXISTS raw, clean, analytics, ops CASCADE")
        conn.execute("DROP TABLE IF EXISTS public.schema_migrations")
        conn.commit()
        migrate(conn)
    print(f"reset {name}")
    return 0


def cmd_ingest(args: argparse.Namespace) -> int:
    files = [Path(f) for f in args.files] if args.files else source_files(_raw_dir(args))
    if not files:
        print("no source files found; run `opsdash generate` first", file=sys.stderr)
        return 1
    failed = 0
    with connect(get_settings().database_url) as conn:
        migrate(conn)
        for path in files:
            try:
                outcome = ingest_file(conn, path)
            except Exception as error:  # already recorded as a failed run
                failed += 1
                print(f"{path.name}: FAILED ({error})", file=sys.stderr)
                continue
            print(
                f"{outcome.source_file}: {outcome.status} run={outcome.run_id} read={outcome.rows_read} "
                f"loaded={outcome.rows_loaded} rejected={outcome.rows_rejected} warned={outcome.rows_warned}"
                + (f" ({outcome.message})" if outcome.message else "")
            )
    return 1 if failed else 0


def cmd_transform(_: argparse.Namespace) -> int:
    with connect(get_settings().database_url) as conn:
        migrate(conn)
        summary = transform(conn)
    print(json.dumps(summary))
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    from opsdash.report import write_metric_dictionary, write_query_examples, write_report

    output = Path(args.output)
    with connect(get_settings().database_url) as conn:
        path = write_report(conn, output)
        queries = write_query_examples(conn, output.with_name("sql-queries.md"))
    metrics = write_metric_dictionary(output.with_name("metric-dictionary.md"))
    print(f"wrote {path}, {queries} and {metrics}")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    """generate (if no files yet) -> ingest -> transform."""
    if not source_files(_raw_dir(args)):
        cmd_generate(args)
    code = cmd_ingest(argparse.Namespace(files=None, data_dir=args.data_dir))
    cmd_transform(args)
    return code


def cmd_demo(args: argparse.Namespace) -> int:
    """One command: create sample data, load it, and serve the API + built dashboard."""
    import uvicorn

    cmd_run(args)
    uvicorn.run("opsdash.api:app", host=args.host, port=args.port)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="opsdash", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    def with_data_dir(p: argparse.ArgumentParser) -> argparse.ArgumentParser:
        p.add_argument("--data-dir", help="folder with source CSV files (default: DATA_DIR/raw)")
        return p

    def with_generation(p: argparse.ArgumentParser) -> argparse.ArgumentParser:
        p.add_argument("--seed", type=int, default=42)
        p.add_argument("--start", type=date.fromisoformat, default=DEFAULT_START)
        p.add_argument("--days", type=int, default=DEFAULT_DAYS)
        p.add_argument("--orders-per-day", type=int, default=DEFAULT_ORDERS_PER_DAY)
        return p

    with_generation(with_data_dir(sub.add_parser("generate", help="write synthetic source CSVs"))).set_defaults(
        func=cmd_generate
    )
    with_data_dir(sub.add_parser("validate", help="dry-run validation report (no database)")).set_defaults(
        func=cmd_validate
    )
    sub.add_parser("migrate", help="create or update the database schema").set_defaults(func=cmd_migrate)
    reset = sub.add_parser("reset-db", help="drop and recreate all pipeline schemas (test databases only)")
    reset.add_argument("--yes", action="store_true")
    reset.add_argument("--force", action="store_true", help="allow a database not named *_test/*_e2e")
    reset.set_defaults(func=cmd_reset_db)
    ingest = with_data_dir(sub.add_parser("ingest", help="load source files (skips files already loaded)"))
    ingest.add_argument("files", nargs="*", help="specific CSV files (default: all in the data dir)")
    ingest.set_defaults(func=cmd_ingest)
    sub.add_parser("transform", help="rebuild star schema, metrics and quality checks").set_defaults(func=cmd_transform)
    report = sub.add_parser("report", help="write the markdown analytics report")
    report.add_argument("--output", default=str(BACKEND_DIR.parent / "docs" / "sample-report.md"))
    report.set_defaults(func=cmd_report)
    with_generation(with_data_dir(sub.add_parser("run", help="generate if needed, ingest, transform"))).set_defaults(
        func=cmd_run
    )
    demo = with_generation(with_data_dir(sub.add_parser("demo", help="run the pipeline and serve the dashboard")))
    demo.add_argument("--host", default="127.0.0.1")
    demo.add_argument("--port", type=int, default=8000)
    demo.set_defaults(func=cmd_demo)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
