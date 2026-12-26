"""Prevent new-product imports from mixing a previous part's listing with current input."""
import re
import unicodedata

PART_TYPES = {"part", "电动工具零件"}
_DASHES = str.maketrans("‐‑‒–—−", "------")


def _normalized(text):
    return unicodedata.normalize("NFKC", str(text or "")).translate(_DASHES).upper()


def primary_part_number(payload):
    """The first declared number is the actual main part, not an inferred alias."""
    raw = str(payload.get("part_number") or payload.get("model") or "").strip()
    return re.split(r"\s*(?:[/&,;，；、\n]|\band\b|\bи\b|与|和)\s*", raw, maxsplit=1, flags=re.I)[0].strip()


def has_part_number(text, number):
    number = _normalized(number).strip()
    if not number:
        return False
    # Allow the official Bosch spaced notation or a contiguous numeric code.
    # Do not match a substring of a longer identifier or a different suffix.
    code = re.sub(r"\s+", "", number)
    if not code:
        return False
    if len(code) == 10 and re.fullmatch(r"[A-Z0-9]+", code):
        # Bosch uses numeric and mixed 10-character catalog numbers, often
        # printed in groups of 1/3/3/3. Accept official spaces and compact form.
        pattern = r"\s*".join(re.escape(c) for c in (code[0], code[1:4], code[4:7], code[7:]))
    else:
        pattern = r"\s*".join(re.escape(piece) for piece in re.split(r"\s+", number))
        if "-" in number:
            pattern = r"\s*-\s*".join(re.escape(piece.strip()) for piece in number.split("-"))
    return bool(re.search(r"(?<![A-Z0-9])" + pattern + r"(?![A-Z0-9]|-[A-Z0-9])", _normalized(text)))


def validate_product_identity(result, payload, mode="generate"):
    """Require the current explicitly supplied part number in public fields before
    any automatic policy injection. Leave historical free-text optimization intact.

    Multiple input numbers can be alternative numbers; the first is the main
    sales number. Real aliases remain allowed, but cannot replace that number.
    """
    kind = str(payload.get("product_type") or "").strip()
    if mode == "generate":
        if kind not in PART_TYPES:
            return result
    elif not payload.get("part_number"):
        return result
    main = primary_part_number(payload)
    if not main:
        # Existing workflows allow descriptions with no supplied part number;
        # there is no explicit identity to compare in that case.
        return result
    for location, reported in (
        ("返回的主零件号", result.get("part_number")),
        ("事实核验主零件号", (result.get("fact_packet") or {}).get("part_number") if isinstance(result.get("fact_packet"), dict) else None),
    ):
        if reported and _normalized(primary_part_number({"part_number": reported})).replace(" ", "") != _normalized(main).replace(" ", ""):
            raise ValueError(f"{location}与当前零件号 {main} 不一致，请检查实际销售编号；本次未保存。")
    required = {
        "part1_title_ru": "Part1 俄文标题",
        "part2_title_zh": "Part2 中文标题",
        "part3_description_ru": "Part3 俄文描述",
        "part4_description_zh": "Part4 中文描述",
        "part7_packaging_ru": "Part7 俄文包装清单",
        "part8_packaging_zh": "Part8 中文包装清单",
    }
    for i, entry in enumerate(result.get("listings", []), 1):
        for field, label in required.items():
            if not has_part_number(entry.get(field), main):
                raise ValueError(f"第{i}个配置的{label}没有当前实际销售主零件号 {main}，可能粘贴了其他商品的文案。本次未保存；请检查当前表单及ChatGPT JSON。")
    if result.get("master_title") and not has_part_number(result["master_title"], main):
        raise ValueError(f"主标题与当前零件号 {main} 不一致，本次未保存。")
    return result
