"""Narrow, offline prompts for checking the meaning of quantitative prose."""
from __future__ import annotations

import re
import unicodedata
from decimal import Decimal


# Match an explicit definition or recommendation, never mere co-occurrence.
_GAP = (r"(?:(?:相距|相差)(?:多少|多远|多大)|(?:差距|差额|差值|距离)(?:有多大|是多少|为多少|大小)"
        r"|(?:现有|当前|期末|调整后|干预后)的?(?:差距|差额|差值|距离))")
_CHANGE = r"(?:(?:绝对差|差距|差额|差值|距离|两者之差)的?)?(?:变化量|改变量|变化率|缩减量|缩小量|增长率)"
_EN_CHANGE = r"(?:the |a )?(?:(?:absolute|relative|percentage) )?change in (?:the |their )?(?:gap|difference|distance)"
_EN_GAP = (r"(?:how (?:far apart(?: (?:the \w+ |they )are)?|large the gap|wide the gap)"
           r"|the (?:size|width) of the gap|the (?:current|final|remaining) gap)")
_MIXED = re.compile(
    rf"{_GAP}(?:百万吨|吨|元|人|次|公里|米|分)?[, ]*(?:则|就)?(?:应该|应当|应|需要|需|可以|可)?"
    rf"(?:直接)?(?:比较|看|使用|采用|计算|依据|用|取|等于|即为){_CHANGE}(?:来衡量|来判断)?(?=[,。;.!?]|$)"
    rf"|{_CHANGE}(?:可以|可|用来|用于|来|能|就能)?(?:直接)?(?:衡量|表示|判断|反映|说明|回答)"
    rf"[^,。;.!?]{{0,12}}?{_GAP}"
    rf"|\b{_EN_GAP}(?: is)?[,]? (?:use|compare|look at|is measured by|is equal to|equals) {_EN_CHANGE}\b"
    rf"|\b{_EN_CHANGE} (?:to measure|measures|indicates|shows|tells us) {_EN_GAP}\b"
)
_NEGATED = re.compile(
    r"(?:不(?!同)|并非|未|勿|而非|避免|错误|误用|无法|"
    r"\b(?:not|never|cannot|avoid|instead of|rather than|incorrectly|wrongly)\b)"
)
_NUM = r"\d{1,9}(?:\.\d{1,6})?"
_UNITS = re.compile(
    r"(?:变化率|增长率|下降率)(?:约)?(?:为|是|等于)|"
    r"\b(?:growth rate|rate of change) (?:is|was|equals) "
)
_PHYSICAL = re.compile(
    rf"\s*[+-]?{_NUM}\s*(?:万吨|吨|公斤|千克|千米|公里|元|(?:kg|metric tons?|tonnes?|kilometers?|dollars?)\b)"
    r"(?!\s*(?:/|每|·|per\b))"
)
_RATES = re.compile(
    rf"(?:从|由|\bfrom )\s*({_NUM})\s*%\s*(?:(?:上升|增加|增长|降|下降|减少|提高)?(?:至|到)|to)"
    rf"\s*({_NUM})\s*%\s*,\s*(?:上升|增加|提高|增长|下降|降低|减少|up|down)(?:了)?\s*({_NUM})\s*%"
)


def warning(sentence: str) -> str:
    """Return one editing hint, or an empty string. No match does not establish support."""
    text = unicodedata.normalize("NFKC", sentence).lower().replace("−", "-").replace("**", "")
    text = re.sub(r"(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])", "", text)
    for clause in re.split(r"[;。!?\n]", text):
        if _NEGATED.search(clause):
            continue
        if _MIXED.search(clause) and not re.search(r"(?:增量|变化量|变化率|增长率)(?:之间)?相差", clause):
            return "请核对这里问的是相差多少，还是差距改变了多少。前者看同一口径下两值之差，后者要再比较两次差值。"
        if any(_PHYSICAL.match(clause, label.end()) for label in _UNITS.finditer(clause)):
            return "请核对变化率后的单位。若报告的是增加或减少的数量，请写明变化量和原单位。"
        for pair in _RATES.finditer(clause):
            before, after, stated = map(Decimal, pair.groups())
            # Only flag a literal substitution with a distinguishable rounded result.
            if before and abs(after - before) == stated:
                relative = 100 * stated / before
                if round(relative, -stated.as_tuple().exponent) != stated:
                    return (f"两项比例相差 {stated} 个百分点。若表示相对变化，请用差值除以原比例 {before}%。")
    return ""
