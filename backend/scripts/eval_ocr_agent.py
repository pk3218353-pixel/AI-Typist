"""Benchmark script: compare baseline Tesseract OCR vs. 5-step Gemini OCR Agent.

Evaluates Character Error Rate (CER) and Word Error Rate (WER) on a folder of
Hindi and English document images paired with ground-truth `.txt` files, and
writes both `results.csv` and `report.md`.

Example:
    python scripts/eval_ocr_agent.py --dataset tests/eval_pages --out eval_output
    python scripts/eval_ocr_agent.py --dataset tests/eval_pages --baseline-only
"""
import argparse
import asyncio
import csv
import mimetypes
import re
import statistics
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.services.agent.ocr_agent import MAX_AGENT_STEPS, run_ocr_agent  # noqa: E402
from app.services.ocr.tesseract_ocr import TesseractOCR  # noqa: E402

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip())


def _levenshtein(seq_a, seq_b) -> int:
    if seq_a == seq_b:
        return 0
    if not seq_a:
        return len(seq_b)
    if not seq_b:
        return len(seq_a)
    prev = list(range(len(seq_b) + 1))
    for i, a in enumerate(seq_a, start=1):
        curr = [i]
        for j, b in enumerate(seq_b, start=1):
            cost = 0 if a == b else 1
            curr.append(min(curr[-1] + 1, prev[j] + 1, prev[j - 1] + cost))
        prev = curr
    return prev[-1]


def compute_cer(reference: str, hypothesis: str) -> float:
    ref = _normalize(reference)
    hyp = _normalize(hypothesis)
    if not ref:
        return 0.0 if not hyp else 1.0
    return min(1.0, _levenshtein(ref, hyp) / len(ref))


def compute_wer(reference: str, hypothesis: str) -> float:
    ref_words = _normalize(reference).split()
    hyp_words = _normalize(hypothesis).split()
    if not ref_words:
        return 0.0 if not hyp_words else 1.0
    return min(1.0, _levenshtein(ref_words, hyp_words) / len(ref_words))


def detect_script_bucket(text: str) -> str:
    alpha_chars = [ch for ch in text if not ch.isspace()]
    if not alpha_chars:
        return "unknown"
    devanagari = sum(1 for ch in alpha_chars if "\u0900" <= ch <= "\u097f")
    ratio = devanagari / len(alpha_chars)
    if ratio >= 0.6:
        return "hindi"
    if ratio <= 0.1:
        return "english"
    return "mixed"


def discover_pairs(dataset_dir: Path, limit: int | None) -> list[tuple[Path, Path]]:
    pairs: list[tuple[Path, Path]] = []
    for path in sorted(dataset_dir.iterdir()):
        if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS:
            txt_path = path.with_suffix(".txt")
            if txt_path.exists():
                pairs.append((path, txt_path))
    if limit is not None:
        pairs = pairs[:limit]
    return pairs


async def evaluate(
    dataset_dir: Path,
    out_dir: Path,
    languages: str,
    max_steps: int,
    limit: int | None,
    baseline_only: bool,
) -> int:
    pairs = discover_pairs(dataset_dir, limit)
    if not pairs:
        print(f"No image + .txt ground-truth pairs found in {dataset_dir}")
        return 1

    out_dir.mkdir(parents=True, exist_ok=True)
    tesseract = TesseractOCR()
    lang_list = [l.strip() for l in languages.split(",") if l.strip()]

    rows: list[dict] = []
    for idx, (img_path, txt_path) in enumerate(pairs, start=1):
        ground_truth = txt_path.read_text(encoding="utf-8")
        image_bytes = img_path.read_bytes()
        mime_type, _ = mimetypes.guess_type(img_path.name)
        script_bucket = detect_script_bucket(ground_truth)

        baseline = tesseract.extract(image_bytes, lang_list)
        before_cer = compute_cer(ground_truth, baseline.full_text)
        before_wer = compute_wer(ground_truth, baseline.full_text)
        before_conf = (
            sum(w.confidence for w in baseline.words) / len(baseline.words)
            if baseline.words
            else 0.0
        )

        if baseline_only:
            after_cer = before_cer
            after_wer = before_wer
            after_conf = before_conf
            final_provider = baseline.provider
            steps_used = 0
            actions = ""
        else:
            agent_res = await run_ocr_agent(
                image_bytes=image_bytes,
                mime_type=mime_type or "image/png",
                initial_result=baseline,
                languages=languages,
                max_steps=max_steps,
            )
            after_cer = compute_cer(ground_truth, agent_res.full_text)
            after_wer = compute_wer(ground_truth, agent_res.full_text)
            after_conf = agent_res.final_mean_confidence
            final_provider = agent_res.final_provider
            steps_used = agent_res.steps_used
            actions = " -> ".join(s.action for s in agent_res.steps)

        row = {
            "page": img_path.name,
            "script": script_bucket,
            "before_provider": baseline.provider,
            "after_provider": final_provider,
            "before_conf": round(before_conf, 4),
            "after_conf": round(after_conf, 4),
            "before_cer": round(before_cer, 4),
            "after_cer": round(after_cer, 4),
            "cer_delta": round(after_cer - before_cer, 4),
            "before_wer": round(before_wer, 4),
            "after_wer": round(after_wer, 4),
            "wer_delta": round(after_wer - before_wer, 4),
            "steps_used": steps_used,
            "actions": actions,
        }
        rows.append(row)
        print(
            f"[{idx}/{len(pairs)}] {img_path.name} ({script_bucket}): "
            f"CER {before_cer:.2%} -> {after_cer:.2%}, "
            f"WER {before_wer:.2%} -> {after_wer:.2%} "
            f"(steps={steps_used}, engine={final_provider})"
        )

    csv_path = out_dir / "results.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    def _avg(items: list[dict], key: str) -> float:
        return statistics.mean(r[key] for r in items) if items else 0.0

    md_lines = [
        "# OCR Agent Benchmark Report",
        "",
        f"- **Dataset:** `{dataset_dir}` ({len(rows)} pages)",
        f"- **Languages:** `{languages}`",
        f"- **Mode:** {'baseline-only' if baseline_only else f'agent (max_steps={max_steps})'}",
        "",
        "## Summary (Char & Word Accuracy = 1 - Error Rate)",
        "",
        "| Bucket | Pages | Before Char Acc | After Char Acc | Before Word Acc | After Word Acc | Avg Steps |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]

    for bucket in ("all", "hindi", "english", "mixed"):
        subset = rows if bucket == "all" else [r for r in rows if r["script"] == bucket]
        if not subset:
            continue
        md_lines.append(
            f"| {bucket} | {len(subset)} | "
            f"{(1 - _avg(subset, 'before_cer')):.2%} | "
            f"{(1 - _avg(subset, 'after_cer')):.2%} | "
            f"{(1 - _avg(subset, 'before_wer')):.2%} | "
            f"{(1 - _avg(subset, 'after_wer')):.2%} | "
            f"{_avg(subset, 'steps_used'):.2f} |"
        )

    md_lines.extend(
        [
            "",
            "## Per-Page Results",
            "",
            "| Page | Script | Engine | Before CER | After CER | Before WER | After WER | Steps | Actions |",
            "|---|---|---|---:|---:|---:|---:|---:|---|",
        ]
    )
    for r in rows:
        md_lines.append(
            f"| {r['page']} | {r['script']} | {r['after_provider']} | "
            f"{r['before_cer']:.2%} | {r['after_cer']:.2%} | "
            f"{r['before_wer']:.2%} | {r['after_wer']:.2%} | "
            f"{r['steps_used']} | {r['actions'] or '-'} |"
        )

    report_path = out_dir / "report.md"
    report_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    print(f"\nSaved:\n  - {csv_path}\n  - {report_path}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Benchmark Tesseract vs. Gemini OCR Agent.")
    parser.add_argument("--dataset", required=True, help="Directory with image + .txt pairs.")
    parser.add_argument("--out", default="eval_output", help="Output directory for CSV/Markdown.")
    parser.add_argument("--languages", default="hin,eng", help="Comma-separated language codes.")
    parser.add_argument("--max-steps", type=int, default=MAX_AGENT_STEPS)
    parser.add_argument("--limit", type=int, default=None, help="Optional max number of pages.")
    parser.add_argument("--baseline-only", action="store_true", help="Skip Gemini agent calls.")
    args = parser.parse_args()

    return asyncio.run(
        evaluate(
            dataset_dir=Path(args.dataset),
            out_dir=Path(args.out),
            languages=args.languages,
            max_steps=args.max_steps,
            limit=args.limit,
            baseline_only=args.baseline_only,
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
