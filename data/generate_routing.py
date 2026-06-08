"""Routing dataset generator for HAI-Router training.

Uses Anthropic API to generate diverse examples per task class.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path

from loguru import logger

OUTPUT_PATH = Path(__file__).parent / "routing_train.jsonl"
MODEL = "claude-haiku-3-5-20251001"

LABELS = ["fix", "build", "refactor", "review", "docwrite", "explain"]

PROMPTS: dict[str, str] = {
    "fix": (
        "Generate a realistic developer message asking to fix a bug or error in code. "
        "Vary the wording, programming languages mentioned, and bug types. "
        "Output ONLY the user message, one per line, no numbering."
    ),
    "build": (
        "Generate a realistic developer message asking to create or implement new code. "
        "Include requests for functions, modules, APIs, features. "
        "Output ONLY the user message, one per line, no numbering."
    ),
    "refactor": (
        "Generate a realistic developer message asking to refactor or restructure code. "
        "Include rename, extract, simplify, clean up requests. "
        "Output ONLY the user message, one per line, no numbering."
    ),
    "review": (
        "Generate a realistic developer message asking for code review, security audit, "
        "or quality check. Output ONLY the user message, one per line, no numbering."
    ),
    "docwrite": (
        "Generate a realistic developer message asking for documentation, docstrings, "
        "comments, or README content. Output ONLY the user message, one per line, no numbering."
    ),
    "explain": (
        "Generate a realistic developer message asking to explain or understand code. "
        "Output ONLY the user message, one per line, no numbering."
    ),
}


async def generate_batch(
    client: object,
    label: str,
    count: int = 20,
) -> list[dict[str, str]]:
    """Generate a batch of routing examples for one label."""
    prompt = PROMPTS[label]
    full_prompt = (
        f"{prompt}\n\nGenerate exactly {count} diverse examples.\n"
        "Each example should be 5-30 words, like a real IDE chat message."
    )

    try:
        response = await client.messages.create(  # type: ignore[attr-defined]
            model=MODEL,
            max_tokens=4096,
            messages=[{"role": "user", "content": full_prompt}],
        )
        text = response.content[0].text  # type: ignore[index]
        examples: list[dict[str, str]] = []
        for line in text.strip().splitlines():
            line = line.strip().lstrip("0123456789.-) ")
            if len(line) > 5:
                examples.append({"text": line, "label": label})
        return examples
    except Exception as exc:
        logger.error("API batch failed for {}: {}", label, exc)
        return []


def generate_fallback_examples(label: str, count: int) -> list[dict[str, str]]:
    """Generate rule-based fallback examples when API is unavailable."""
    templates: dict[str, list[str]] = {
        "fix": [
            "fix the null pointer exception in parse_config",
            "this function crashes on empty input, please fix",
            "debug the failing test in user_auth module",
            "patch the off-by-one error in the loop",
            "repair the broken API endpoint handler",
        ],
        "build": [
            "add a rate limiter to the API middleware",
            "create a new utility function for date parsing",
            "implement user authentication with JWT tokens",
            "write a caching layer for database queries",
            "generate a REST endpoint for user profiles",
        ],
        "refactor": [
            "refactor this class to use dependency injection",
            "extract the validation logic into a separate module",
            "simplify the nested conditionals in process_order",
            "rename getData to fetchUserData across the codebase",
            "restructure the error handling in the service layer",
        ],
        "review": [
            "review this PR for security vulnerabilities",
            "audit the authentication flow for OWASP issues",
            "check this code for potential memory leaks",
            "inspect the SQL queries for injection risks",
            "critique the error handling approach",
        ],
        "docwrite": [
            "add docstrings to all public methods in utils.py",
            "write a README section for the deployment process",
            "document the API endpoints with examples",
            "add inline comments explaining the algorithm",
            "generate module-level documentation for the package",
        ],
        "explain": [
            "explain how the caching mechanism works",
            "what does the calculate_tax function do?",
            "help me understand this recursive algorithm",
            "describe the data flow in the event handler",
            "clarify the purpose of this middleware",
        ],
    }
    base = templates.get(label, ["example request"])
    examples: list[dict[str, str]] = []
    for i in range(count):
        text = base[i % len(base)]
        if i >= len(base):
            text = f"{text} (variant {i})"
        examples.append({"text": text, "label": label})
    return examples


async def generate_routing_dataset(
    output_path: Path = OUTPUT_PATH,
    examples_per_class: int = 10_000,
    batch_size: int = 20,
    use_api: bool = True,
) -> None:
    """Generate routing training dataset."""
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    client = None

    if use_api and api_key:
        try:
            from anthropic import AsyncAnthropic

            client = AsyncAnthropic(api_key=api_key)
            logger.info("Using Anthropic API for routing data generation")
        except ImportError:
            logger.warning("anthropic package not installed — using fallback")
            use_api = False
    else:
        use_api = False
        logger.info("No API key — using fallback example generation")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    total = 0

    with output_path.open("w", encoding="utf-8") as f:
        for label in LABELS:
            generated = 0
            logger.info("Generating {} examples for label: {}", examples_per_class, label)

            while generated < examples_per_class:
                if use_api and client is not None:
                    batch = await generate_batch(client, label, batch_size)
                    if not batch:
                        batch = generate_fallback_examples(label, batch_size)
                else:
                    batch = generate_fallback_examples(label, min(batch_size, examples_per_class - generated))

                for example in batch:
                    if generated >= examples_per_class:
                        break
                    f.write(json.dumps(example, ensure_ascii=False) + "\n")
                    generated += 1
                    total += 1

                if not use_api:
                    break  # fallback generates all at once

            logger.info("  → {} examples for {}", generated, label)

    logger.info("Routing dataset complete: {} total examples → {}", total, output_path)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate HAI-Router training data")
    parser.add_argument("--output", type=Path, default=OUTPUT_PATH)
    parser.add_argument("--per-class", type=int, default=10_000)
    parser.add_argument("--batch-size", type=int, default=20)
    parser.add_argument("--no-api", action="store_true", help="Skip API, use fallback")
    args = parser.parse_args()

    asyncio.run(
        generate_routing_dataset(
            output_path=args.output,
            examples_per_class=args.per_class,
            batch_size=args.batch_size,
            use_api=not args.no_api,
        )
    )


if __name__ == "__main__":
    main()
