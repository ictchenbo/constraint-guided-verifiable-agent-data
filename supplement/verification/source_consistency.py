"""将采集记录逐条绑定到原始 HTML 的同一记录容器。

验证器不读取参考答案。它只使用采集器配置描述的选择器，从每个记录容器
提取来源值，并与输出中的同名字段比较。这样可以发现字段值仍然存在于页面，
但被错配到另一条记录的情况。
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import re
from typing import Any, Iterable
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag


@dataclass
class FieldEvidence:
    """单条记录、单个字段的可审计证据。"""

    record_index: int
    field: str
    observed: str
    source_value: str
    source_selector: str
    matched: bool
    reason: str = ""


@dataclass
class SourceConsistencyReport:
    """来源一致性验证结果。"""

    passed: bool
    records_checked: int
    source_records: int
    fields_checked: int
    matched_fields: int
    mismatch_count: int
    missing_source_count: int
    alignment_ok: bool
    evidence: list[FieldEvidence] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """转换为 JSON 可序列化对象。"""

        result = asdict(self)
        result["evidence"] = [asdict(item) for item in self.evidence]
        return result


def _clean(value: Any) -> str:
    """统一文本和属性空白，避免格式差异造成假阴性。"""

    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        value = " ".join(str(part) for part in value)
    text = " ".join(str(value).split())
    # BeautifulSoup 与浏览器文本节点在内联标签边界可能产生标点前空格，
    # 统一这一类表现差异，但保留词间空格以避免改变实际内容。
    return re.sub(r"\s+([,.;:!?%])", r"\1", text)


def _split_mapping(mapping: str) -> tuple[str, str]:
    """支持 CSS 选择器和末尾的 ``@attribute`` 写法。"""

    if "@" not in mapping:
        return mapping, "text"
    selector, attribute = mapping.rsplit("@", 1)
    return selector or ":scope", attribute


def _find(node: Tag, selector: str) -> list[Tag]:
    """在节点内部查找元素，并兼容选择器本身命中当前节点。"""

    if selector in ("", ":scope"):
        return [node]
    matches = list(node.select(selector))
    if node.name and node in matches:
        return [node] + [item for item in matches if item is not node]
    return matches


def _extract(node: Tag, mapping: str, base_url: str) -> str:
    """从一个记录容器读取字段值。"""

    selector, attribute = _split_mapping(mapping)
    elements = _find(node, selector)
    if not elements:
        return ""
    element = elements[0]
    if attribute in ("href", "src"):
        return urljoin(base_url, element.get(attribute, ""))
    if attribute != "text":
        return _clean(element.get(attribute, ""))
    return _clean(element.get_text(" ", strip=True))


def _container_nodes(soup: BeautifulSoup, selectors: dict[str, str], kind: str) -> list[Tag]:
    """根据运行时选择器定位与输出记录一一对应的容器。"""

    if kind == "detail":
        return [soup]
    item_selector = selectors.get("item_selector")
    if item_selector:
        return list(soup.select(item_selector))
    result_selector = selectors.get("result_selector") or selectors.get("link_selector")
    if not result_selector:
        return []
    nodes: list[Tag] = []
    seen: set[int] = set()
    for link in soup.select(result_selector):
        # DuckDuckGo 结果的标题与摘要位于同一个 tr，优先使用该行。
        parent = link.find_parent("tr") or link.parent
        if not isinstance(parent, Tag) or id(parent) in seen:
            continue
        seen.add(id(parent))
        nodes.append(parent)
    return nodes


def _value_mapping(field: str, selectors: dict[str, str], mappings: dict[str, str]) -> str:
    """取得字段来源选择器，搜索采集器字段由 selectors 描述。"""

    if field in mappings:
        return mappings[field]
    aliases = {
        "title": selectors.get("title_selector", ""),
        "url": selectors.get("link_selector", "") + "@href",
        "snippet": selectors.get("snippet_selector", ""),
    }
    return aliases.get(field, "")


def _record_scope(node: Tag, selectors: dict[str, str]) -> Tag:
    """将列表项和其元数据兄弟节点合并到可查询的范围。"""

    sibling_selector = selectors.get("metadata_sibling_selector")
    # 搜索结果的摘要通常在标题行的下一个 tr 中，搜索配置没有单独的
    # metadata_sibling_selector，因此这里按页面结构补充该行。
    if not sibling_selector and node.name == "tr" and node.select_one(".result-snippet") is None:
        sibling_selector = "tr"
    if not sibling_selector:
        return node
    sibling = node.find_next_sibling(sibling_selector)
    if not sibling:
        return node
    # 不修改原始树，复制后将元数据节点附加到副本中。
    wrapper = BeautifulSoup(str(node), "lxml").find(node.name)
    if wrapper is None:
        return node
    wrapper.append(BeautifulSoup(str(sibling), "lxml"))
    return wrapper


def verify_source_consistency(
    records: Iterable[dict[str, Any]],
    html: str,
    config: dict[str, Any],
    required_fields: Iterable[str] | None = None,
) -> SourceConsistencyReport:
    """验证输出记录与其同序号来源容器的字段一致性。

    ``config`` 使用框架的 ``collector_type`` 与 ``runtime_params`` 结构。
    默认检查记录中出现的字段，传入 ``required_fields`` 后只检查指定字段。
    """

    rows = list(records)
    params = config.get("runtime_params", config)
    selectors = params.get("selectors", {}) or {}
    mappings = params.get("field_mappings", {}) or {}
    kind = str(config.get("collector_type", "list"))
    if kind.endswith("."):
        kind = kind.rsplit(".", 1)[-1]
    fields = list(required_fields) if required_fields is not None else sorted(
        {key for row in rows for key in row}
    )
    soup = BeautifulSoup(html, "lxml")
    source_nodes = _container_nodes(soup, selectors, kind)
    # 页面可能包含超过预算的候选项，采集器只输出前 N 条。验证器按输出顺序
    # 对齐同样的前 N 个来源容器，额外页面项不构成记录错位。
    if len(source_nodes) >= len(rows) and kind != "detail":
        source_nodes = source_nodes[:len(rows)]
    base_url = params.get("entry_url", "")
    evidence: list[FieldEvidence] = []
    errors: list[str] = []
    missing_source = 0
    mismatches = 0
    matched = 0

    for index, row in enumerate(rows):
        if index >= len(source_nodes):
            errors.append(f"record_{index}: missing source container")
            missing_source += len(fields)
            continue
        scope = _record_scope(source_nodes[index], selectors)
        for field in fields:
            mapping = _value_mapping(field, selectors, mappings)
            observed = _clean(row.get(field, ""))
            if field == "position" and observed == str(index + 1):
                evidence.append(FieldEvidence(index, field, observed, observed, "derived:index",
                                              True))
                matched += 1
                continue
            if not mapping:
                missing_source += 1
                evidence.append(FieldEvidence(index, field, observed, "", "", False,
                                              "missing field mapping"))
                continue
            source_value = _extract(scope, mapping, base_url)
            ok = observed == source_value
            if ok:
                matched += 1
            else:
                mismatches += 1
            evidence.append(FieldEvidence(index, field, observed, source_value, mapping, ok,
                                          "" if ok else "value differs from same-record source"))

    alignment_ok = len(rows) == len(source_nodes)
    if not alignment_ok:
        errors.append(f"record/source count mismatch: {len(rows)} != {len(source_nodes)}")
    checked = len(rows) * len(fields)
    passed = alignment_ok and checked > 0 and not mismatches and not missing_source
    return SourceConsistencyReport(
        passed=passed,
        records_checked=len(rows),
        source_records=len(source_nodes),
        fields_checked=checked,
        matched_fields=matched,
        mismatch_count=mismatches,
        missing_source_count=missing_source,
        alignment_ok=alignment_ok,
        evidence=evidence,
        errors=errors,
    )
