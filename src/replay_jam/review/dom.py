# Adapted from POPJAM session replay. Copyright 2026 POPJAM. MIT.
"""A mirror of the recorded page's DOM, kept in step with the rrweb events.

The recorder sends one full snapshot (a serialized node tree with numeric ids)
and then mutations against those ids. Keeping the tree lets the text track say
what was clicked ("button \"Save brand profile\"") rather than "node 173", and
lets the harness ask questions whose answers the snapshot knows (§5.4 DOM probes).

Text is whatever the recorder kept: input values arrive masked, and text is
masked too when ``maskAllText`` is on.
"""

from dataclasses import dataclass, field
from typing import Any, cast

DOCUMENT = 0
ELEMENT = 2
TEXT = 3

_ACTIONABLE_TAGS = frozenset({"button", "a", "summary", "option"})
_ACTIONABLE_ROLES = frozenset({"button", "link", "tab", "menuitem", "option", "switch", "checkbox", "radio"})
_ACTIONABLE_INPUTS = frozenset({"submit", "button", "checkbox", "radio", "reset", "image", "file"})
_FIELD_TAGS = frozenset({"input", "textarea", "select"})
_IMPLIED_ROLES = {
    "button": "button",
    "a": "link",
    "select": "combobox",
    "textarea": "textbox",
    "summary": "button",
    "nav": "navigation",
    "main": "main",
    "form": "form",
    "img": "img",
    "h1": "heading",
    "h2": "heading",
    "h3": "heading",
    "dialog": "dialog",
}
_INPUT_ROLES = {
    "checkbox": "checkbox",
    "radio": "radio",
    "submit": "button",
    "button": "button",
    "range": "slider",
}
_SKIP_TEXT = frozenset({"style", "script", "noscript", "head", "title", "meta", "link"})


@dataclass
class Node:
    id: int
    type: int
    tag: str = ""
    attrs: dict[str, str] = field(default_factory=dict[str, str])
    text: str = ""
    parent: int | None = None
    children: list[int] = field(default_factory=list[int])


@dataclass(frozen=True)
class ElementInfo:
    """What the text track and the tools say about one element."""

    node_id: int
    tag: str
    role: str | None
    name: str
    path: str
    actionable: bool
    is_field: bool
    disabled: bool
    attrs: dict[str, str]

    def label(self) -> str:
        kind = self.role or self.tag
        return f'{kind} "{self.name}"' if self.name else kind


class DomMirror:
    def __init__(self) -> None:
        self.nodes: dict[int, Node] = {}
        self.root: int | None = None

    # ── building ─────────────────────────────────────────────────────────

    def apply_snapshot(self, tree: dict[str, Any]) -> None:
        self.nodes = {}
        self.root = self._add(tree, None, None)

    def _add(self, raw: dict[str, Any], parent: int | None, next_id: int | None) -> int | None:
        node_id = raw.get("id")
        if not isinstance(node_id, int):
            return None
        ancestor = parent
        seen: set[int] = set()
        while ancestor is not None:
            if ancestor == node_id or ancestor in seen or len(seen) > 100:
                raise ValueError("Invalid DOM mutation ancestry.")
            seen.add(ancestor)
            ancestor_node = self.nodes.get(ancestor)
            ancestor = ancestor_node.parent if ancestor_node else None
        if node_id in self.nodes:
            self._remove(node_id)
        if len(self.nodes) >= 30_000:
            raise ValueError("Replay DOM exceeds the node limit.")
        attrs_raw = raw.get("attributes")
        attrs = (
            {
                str(key): str(value)
                for key, value in cast("dict[str, Any]", attrs_raw).items()
                if key != "_cssText"
            }
            if isinstance(attrs_raw, dict)
            else {}
        )
        node = Node(
            id=node_id,
            type=int(raw.get("type", -1)),
            tag=str(raw.get("tagName", "")).lower(),
            attrs=attrs,
            text=str(raw.get("textContent", "")) if raw.get("type") == TEXT else "",
            parent=parent,
        )
        self.nodes[node_id] = node
        if (
            parent is not None
            and (holder := self.nodes.get(parent)) is not None
            and node_id not in holder.children
        ):
            if next_id is not None and next_id in holder.children:
                holder.children.insert(holder.children.index(next_id), node_id)
            else:
                holder.children.append(node_id)
        children = raw.get("childNodes")
        if isinstance(children, list):
            for child in cast("list[Any]", children):
                if isinstance(child, dict):
                    self._add(cast("dict[str, Any]", child), node_id, None)
        return node_id

    def _remove(self, node_id: int) -> None:
        pending = [node_id]
        while pending:
            current = pending.pop()
            node = self.nodes.pop(current, None)
            if node is None:
                continue
            if node.parent is not None and (holder := self.nodes.get(node.parent)) is not None:
                holder.children = [child for child in holder.children if child != current]
            pending.extend(node.children)

    def apply_mutation(self, data: dict[str, Any]) -> int:
        """Apply one mutation event; returns how many changes it carried."""
        changes = 0
        for removed in cast("list[dict[str, Any]]", data.get("removes") or []):
            if isinstance(removed.get("id"), int):
                self._remove(removed["id"])
                changes += 1
        # The recorder may list a child before its parent; keep going until nothing more attaches.
        pending = [
            add for add in cast("list[dict[str, Any]]", data.get("adds") or []) if isinstance(add, dict)
        ]
        while pending:
            waiting: list[dict[str, Any]] = []
            for add in pending:
                parent = add.get("parentId")
                raw = add.get("node")
                if not isinstance(raw, dict) or not isinstance(parent, int):
                    continue
                if parent not in self.nodes:
                    waiting.append(add)
                    continue
                next_id = add.get("nextId")
                self._add(cast("dict[str, Any]", raw), parent, next_id if isinstance(next_id, int) else None)
                changes += 1
            if len(waiting) == len(pending):
                break
            pending = waiting
        for changed in cast("list[dict[str, Any]]", data.get("texts") or []):
            node = self.nodes.get(changed.get("id", -1))
            if node is not None:
                node.text = str(changed.get("value") or "")
                changes += 1
        for changed in cast("list[dict[str, Any]]", data.get("attributes") or []):
            node = self.nodes.get(changed.get("id", -1))
            attrs = changed.get("attributes")
            if node is None or not isinstance(attrs, dict):
                continue
            for key, value in cast("dict[str, Any]", attrs).items():
                if value is None:
                    node.attrs.pop(str(key), None)
                elif not isinstance(value, dict):
                    node.attrs[str(key)] = str(value)
            changes += 1
        return changes

    # ── reading ──────────────────────────────────────────────────────────

    def text_of(self, node_id: int, limit: int = 80) -> str:
        """Visible text under a node, whitespace collapsed."""
        parts: list[str] = []
        size = 0
        stack = [node_id]
        visited: set[int] = set()
        while stack and size <= limit:
            current = stack.pop()
            if current in visited:
                continue
            visited.add(current)
            node = self.nodes.get(current)
            if node is None or node.tag in _SKIP_TEXT:
                continue
            if node.type == TEXT:
                piece = " ".join(node.text.split())
                if piece:
                    parts.append(piece)
                    size += len(piece) + 1
            stack.extend(reversed(node.children))
        text = " ".join(parts)
        return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"

    def _label_for(self, node: Node) -> str:
        """The text of the <label for=…> that names a form field."""
        field_id = node.attrs.get("id")
        if not field_id:
            return ""
        for other in self.nodes.values():
            if other.tag == "label" and other.attrs.get("for") == field_id:
                return self.text_of(other.id, 60)
        return ""

    def _is_actionable(self, node: Node) -> bool:
        if node.tag in _ACTIONABLE_TAGS or node.attrs.get("role") in _ACTIONABLE_ROLES:
            return True
        return node.tag == "input" and node.attrs.get("type", "text") in _ACTIONABLE_INPUTS

    def target(self, node_id: int) -> int:
        """The element a click on ``node_id`` was aimed at: the nearest actionable or field ancestor."""
        current = self.nodes.get(node_id)
        hops = 0
        while current is not None and hops < 6:
            if current.type == ELEMENT and (self._is_actionable(current) or current.tag in _FIELD_TAGS):
                return current.id
            current = self.nodes.get(current.parent) if current.parent is not None else None
            hops += 1
        start = self.nodes.get(node_id)
        if start is not None and start.type == TEXT and start.parent is not None:
            return start.parent
        return node_id

    def path(self, node_id: int, depth: int = 4) -> str:
        parts: list[str] = []
        current = self.nodes.get(node_id)
        visited: set[int] = set()
        while current is not None and len(parts) < depth:
            if current.id in visited:
                break
            visited.add(current.id)
            if current.type == ELEMENT and current.tag not in {"html", "body"}:
                part = current.tag
                if element_id := current.attrs.get("id"):
                    part += f"#{element_id}"
                elif test_id := current.attrs.get("data-testid"):
                    part += f'[data-testid="{test_id}"]'
                parts.append(part)
            current = self.nodes.get(current.parent) if current.parent is not None else None
        return " > ".join(reversed(parts))

    def describe(self, node_id: int) -> ElementInfo | None:
        node = self.nodes.get(node_id)
        if node is None:
            return None
        if node.type == TEXT and node.parent is not None:
            return self.describe(node.parent)
        if node.type != ELEMENT:
            return None
        attrs = node.attrs
        role = attrs.get("role") or (
            _INPUT_ROLES.get(attrs.get("type", "text"), "textbox")
            if node.tag == "input"
            else _IMPLIED_ROLES.get(node.tag)
        )
        is_field = node.tag in _FIELD_TAGS and not self._is_actionable(node)
        name = attrs.get("aria-label") or ""
        if not name and node.tag in _FIELD_TAGS:
            # Never the value: it is masked, and it is the user's.
            name = self._label_for(node) or attrs.get("placeholder", "") or attrs.get("name", "")
        if not name:
            name = self.text_of(node.id) or attrs.get("alt", "") or attrs.get("title", "")
        keep = (
            "id",
            "type",
            "href",
            "name",
            "aria-disabled",
            "disabled",
            "aria-current",
            "aria-selected",
            "data-testid",
        )
        return ElementInfo(
            node_id=node.id,
            tag=node.tag,
            role=role,
            name=" ".join(name.split())[:80],
            path=self.path(node.id),
            actionable=self._is_actionable(node),
            is_field=is_field,
            disabled="disabled" in attrs or attrs.get("aria-disabled") == "true",
            attrs={key: attrs[key][:200] for key in keep if key in attrs},
        )

    def find(self, tag: str) -> list[int]:
        return [node.id for node in self.nodes.values() if node.type == ELEMENT and node.tag == tag]

    def heading_node(self) -> tuple[int, str] | None:
        """The page's first top-level heading, the usual answer to "which page is this"."""
        for tag in ("h1", "h2"):
            for node_id in sorted(self.find(tag)):
                if text := self.text_of(node_id, 80):
                    return node_id, text
        return None

    def heading(self) -> str:
        found = self.heading_node()
        return found[1] if found else ""

    def selected_nav_node(self) -> tuple[int, str] | None:
        """The navigation item marked current or selected, if the page marks one."""
        for node in self.nodes.values():
            if (
                node.type == ELEMENT
                and (
                    node.attrs.get("aria-current") in {"page", "true"}
                    or node.attrs.get("aria-selected") == "true"
                )
                and (text := self.text_of(node.id, 60))
            ):
                return node.id, text
        return None

    def selected_nav(self) -> str:
        found = self.selected_nav_node()
        return found[1] if found else ""

    def count(self, tag: str) -> int:
        return len(self.find(tag))
