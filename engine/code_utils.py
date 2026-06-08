"""Code extraction and cleanup from LLM outputs."""

from __future__ import annotations

import re


def is_stub_output(code: str) -> bool:
    """True when model output is a placeholder, not real code."""
    text = code.strip()
    if not text:
        return True
    if "HAI stub output" in text:
        return True
    if text.startswith("# HAI stub"):
        return True
    return False


def strip_markdown_fences(text: str) -> str:
    """Remove markdown code fences from model output."""
    text = text.strip()
    match = re.search(r"```(?:python|swift|javascript|typescript|js|ts)?\s*\n(.*?)```", text, re.DOTALL)
    if match:
        return match.group(1).strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        return "\n".join(lines).strip()
    return text


# Tokens / markers that indicate model ran past end of file
_STOP_MARKERS = (
    "<|fim_",
    "<|im_start|>",
    "<|endoftext|>",
    "## Buggy",
    "## Error:",
)


def extract_full_file_code(text: str) -> str:
    """Extract a complete source file from model output (imports + main block)."""
    text = strip_markdown_fences(text)

    lines = text.splitlines()
    code_lines: list[str] = []
    paren_depth = 0

    for line in lines:
        stripped = line.strip()

        # Hard stop on special tokens or leaked training format
        if any(marker in line for marker in _STOP_MARKERS):
            break
        if stripped.startswith(("Note:", "Explanation:", "Here's how", "This program", "The above")):
            break

        code_lines.append(line)
        paren_depth += line.count("(") - line.count(")")
        paren_depth += line.count("[") - line.count("]")

        # Stop after main guard completes (blank line after main() call)
        if (
            len(code_lines) >= 3
            and code_lines[-1].strip() == ""
            and any("__name__" in ln for ln in code_lines)
            and code_lines[-2].strip().endswith(")")
        ):
            break

    result = "\n".join(code_lines).strip()

    # Drop trailing blank lines
    while result.endswith("\n\n"):
        result = result.rstrip() + "\n"

    return result if result else strip_markdown_fences(text)


def extract_full_swift_code(text: str) -> str:
    """Extract Swift source from model output."""
    text = strip_markdown_fences(text)
    lines = text.splitlines()
    code_lines: list[str] = []
    for line in lines:
        if any(marker in line for marker in _STOP_MARKERS):
            break
        stripped = line.strip()
        if stripped.startswith(("Note:", "Explanation:", "Here's", "This app")):
            break
        code_lines.append(line)
        if stripped == "}" and len(code_lines) > 20:
            # Heuristic: stop after closing preview block
            tail = "\n".join(code_lines[-6:])
            if "#Preview" in tail and tail.count("{") == tail.count("}"):
                break
    result = "\n".join(code_lines).strip()
    return result if result else strip_markdown_fences(text)


def extract_function_code(text: str, hint: str = "") -> str:
    """Extract the primary function from generated text."""
    text = strip_markdown_fences(text)

    # Drop any trailing explanation after a blank line following code
    lines = text.splitlines()
    code_lines: list[str] = []
    for line in lines:
        if not code_lines and not line.strip():
            continue
        if code_lines and not line.strip() and len(code_lines) > 2:
            break
        if code_lines and line.strip().startswith(("Note:", "Explanation:", "Here's", "The fix")):
            break
        code_lines.append(line)

    text = "\n".join(code_lines).strip()

    # Prefer def/class starting block
    match = re.search(r"(^(?:async\s+)?def\s+\w+.*|^class\s+\w+.*)", text, re.MULTILINE | re.DOTALL)
    if match:
        return match.group(0).strip()

    if hint and hint in text:
        return text

    return text


def ensure_valid_python_indent(code: str) -> str:
    """Fix common model mistake: dedent entire function to column 0."""
    lines = code.splitlines()
    if not lines:
        return code
    indents = [len(line) - len(line.lstrip()) for line in lines if line.strip()]
    if not indents:
        return code
    min_indent = min(indents)
    if min_indent > 0:
        return "\n".join(line[min_indent:] if len(line) >= min_indent else line for line in lines)
    return code
