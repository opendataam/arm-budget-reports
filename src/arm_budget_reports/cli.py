import argparse
import json
import logging


def main() -> None:
    parser = argparse.ArgumentParser(prog="arm-budget-reports")
    parser.add_argument("--verbose", action="store_true")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("catalog")
    commands.add_parser("fetch")
    commands.add_parser("extract")
    commands.add_parser("build")
    translate = commands.add_parser("translate")
    translate.add_argument("--offline", action="store_true")
    translate.add_argument("--local", action="store_true")
    translate.add_argument("--lmstudio", action="store_true")
    translate.add_argument("--redo", action="append", default=[], metavar="METHOD",
                           help="translate again the core fields produced by METHOD, e.g. nllb200_ct2_int8_hy_en")
    translate.add_argument("--min-observations", type=int, metavar="N",
                           help="also translate labels outside the core dictionary used by at least N observations")
    translate.add_argument("--redo-all-labels", action="store_true",
                           help="apply --redo to every label of the database, not only the core and --min-observations labels")
    commands.add_parser("prune-translations", help="drop translation-memory rows the database does not use")
    refresh = commands.add_parser("refresh-translations")
    refresh.add_argument("--allow-incomplete", action="store_true", help="publish even if some core labels lack a translation")
    commands.add_parser("qc")
    commands.add_parser("docs")
    commands.add_parser("snapshot")
    commands.add_parser("decompress")
    args = parser.parse_args()
    if args.command == "translate" and args.local and args.lmstudio:
        parser.error("--local and --lmstudio are mutually exclusive")
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO, format="%(levelname)s %(message)s")
    if args.command == "catalog":
        from .catalog import crawl
        result = crawl()
    elif args.command == "fetch":
        from .fetch import download_all
        result = download_all()
    elif args.command == "extract":
        from .archives import extract_all
        result = extract_all()
    elif args.command == "build":
        from .build import build
        build()
        result = {"database": "data/arm_budget_reports.duckdb"}
    elif args.command == "translate":
        from .translations import translate
        result = translate(offline=args.offline, local=args.local, lmstudio=args.lmstudio, redo=args.redo,
                           min_observations=args.min_observations, redo_all_labels=args.redo_all_labels)
    elif args.command == "prune-translations":
        from .translations import prune_labels
        result = prune_labels()
    elif args.command == "refresh-translations":
        from .refresh import refresh_translations
        result = refresh_translations(allow_incomplete=args.allow_incomplete)
    elif args.command == "qc":
        from .build import print_qc
        print_qc()
        result = {"qc": "complete"}
    elif args.command == "docs":
        from .docs import generate
        result = generate()
    elif args.command == "snapshot":
        from .snapshot import export
        result = export()
    else:
        from .snapshot import decompress
        decompress()
        result = {"database": "data/arm_budget_reports.duckdb"}
    print(json.dumps(result, ensure_ascii=False, indent=2))
