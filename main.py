"""CLI entry point:  python main.py [--provider gemini|openai|mock] [--data-dir data] [--output-dir output]"""
import argparse
import dataclasses
import sys
from collections import Counter
from pathlib import Path

from complaint_ai.config import ConfigError, Settings
from complaint_ai.llm_client import build_llm_client
from complaint_ai.logger import setup_logging
from complaint_ai.workflow import run_batch


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="AI Customer Complaint & Case Processing System")
    parser.add_argument("--provider", choices=["gemini", "openai", "mock"], help="override LLM_PROVIDER")
    parser.add_argument("--data-dir", help="folder containing input documents")
    parser.add_argument("--output-dir", help="folder for generated outputs")
    parser.add_argument("--workers", type=int, help="documents processed concurrently")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    settings = Settings.from_env()
    overrides = {"provider": args.provider, "max_workers": args.workers}
    if args.data_dir:
        overrides["data_dir"] = Path(args.data_dir).resolve()
    if args.output_dir:
        overrides["output_dir"] = Path(args.output_dir).resolve()
    settings = dataclasses.replace(settings, **{k: v for k, v in overrides.items() if v is not None})

    logger = setup_logging(settings.log_dir)
    try:
        settings.validate()
    except ConfigError as exc:
        logger.error("Configuration error: %s", exc)
        return 1

    logger.info("Starting batch | provider=%s | workers=%d", settings.provider, settings.max_workers)
    results = run_batch(settings, build_llm_client(settings))

    counts = Counter(r.status for r in results)
    print("\n" + "=" * 60)
    print(f"{'FILE':<34}{'STATUS':<10}{'CASE STATUS':<16}")
    print("-" * 60)
    for r in results:
        print(f"{r.file_name:<34}{r.status:<10}{(r.case.case_status if r.case else '-'):<16}")
        if r.error:
            print(f"   ! {r.error[:90]}")
    print("=" * 60)
    print("Summary: " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    print(f"Outputs: {settings.output_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
