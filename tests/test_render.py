from __future__ import annotations

from imap_map.render import render_map, safe_text


def folder(
    name,
    *,
    delimiter="/",
    selectable=True,
    subscribed=False,
    roles=(),
    status=None,
    status_error=None,
    attributes=(),
):
    return {
        "name": name,
        "delimiter": delimiter,
        "attributes": list(attributes),
        "selectable": selectable,
        "subscribed": subscribed,
        "roles": [{"name": role, "source": source} for role, source in roles],
        "status": status,
        "status_error": status_error,
    }


def test_renders_a_hierarchy_with_roles_counts_errors_and_containers():
    document = {
        "generated_at": "2026-12-19T10:30:00Z",
        "server": {"host": "imap.example.test"},
        "delimiter": "/",
        "folders": [
            folder(
                "INBOX",
                subscribed=True,
                roles=[("inbox", "inbox")],
                status={"messages": 42, "unseen": 3},
            ),
            folder("INBOX/Work", status={"messages": 1, "unseen": 0}),
            folder("INBOX/Work/2026", status={"messages": 0, "unseen": 0}),
            folder(
                "[Gmail]",
                selectable=False,
                attributes=["\\Noselect"],
            ),
            folder(
                "[Gmail]/All Mail",
                subscribed=True,
                roles=[("all", "attribute")],
                status={"messages": 14822, "unseen": 3},
            ),
            folder(
                "[Gmail]/Drafts",
                roles=[("drafts", "inferred")],
                status_error="IMAPClientError: mailbox is busy",
            ),
            folder("Archive", roles=[("archive", "inferred")], status={}),
            folder("Projects/2026/Q1", status={"messages": 5, "unseen": 1}),
        ],
        "warnings": [],
    }

    assert render_map(document) == (
        "IMAP map: imap.example.test\n"
        "generated 2026-12-19T10:30:00Z | delimiter '/'\n"
        "8 folders (7 selectable, 1 non-selectable)\n"
        "\n"
        "├── INBOX  [inbox]  [subscribed]  42 messages, 3 unseen\n"
        "│   └── Work  1 message, 0 unseen\n"
        "│       └── 2026  0 messages, 0 unseen\n"
        "├── [Gmail]  (container)\n"
        "│   ├── All Mail  [all]  [subscribed]  14,822 messages, 3 unseen\n"
        "│   └── Drafts  [drafts?]  status error: IMAPClientError: mailbox is busy\n"
        "├── Archive  [archive?]  status unavailable\n"
        "└── Projects\n"
        "    └── 2026\n"
        "        └── Q1  5 messages, 1 unseen\n"
    )


def test_flat_namespace_does_not_split_names_or_invent_containers():
    document = {
        "delimiter": None,
        "server": {"host": "flat.example.test"},
        "folders": [
            folder("A/B", delimiter=None, status=None),
            folder("A", delimiter=None, status=None),
            folder("Inbox", delimiter=None, roles=[("inbox", "inbox")], status=None),
        ],
    }

    rendered = render_map(document)

    assert "no hierarchy delimiter" in rendered
    assert "├── Inbox  [inbox]\n" in rendered
    assert "├── A\n" in rendered
    assert "└── A/B\n" in rendered
    # Flat "A/B" is a root entry, not a child rendered beneath "A".
    assert "│   " not in rendered
    assert "    └──" not in rendered


def test_distinct_names_with_the_same_display_path_are_both_shown():
    document = {
        "delimiter": "/",
        "folders": [
            folder("A/", delimiter="/", status=None),
            folder("A", delimiter="/", status=None),
        ],
    }

    rendered = render_map(document)

    assert rendered.count("A\n") == 2
    assert "2 folders (2 selectable, 0 non-selectable)" in rendered


def test_non_existent_and_generic_non_selectable_folders_have_distinct_labels():
    document = {
        "delimiter": "/",
        "folders": [
            folder("Gone", selectable=False, attributes=["\\NonExistent"]),
            folder("Hidden", selectable=False, attributes=["\\NoSelect"]),
            folder("Odd", selectable=False, attributes=["\\HasChildren"]),
        ],
    }

    rendered = render_map(document)

    assert "Gone  (non-existent)" in rendered
    assert "Hidden  (container)" in rendered
    assert "Odd  (non-selectable)" in rendered


def test_control_and_bidi_characters_in_server_data_are_escaped():
    document = {
        "generated_at": "2026-12-19T10:30:00Z",
        "server": {"host": "host\nname"},
        "delimiter": "/",
        "folders": [
            folder("Bad\nName\x1b[31m\u202e", delimiter=None, status=None),
            folder("Warn", delimiter=None, status_error="bad\rthing"),
        ],
        "warnings": ["line one\nline two"],
    }

    rendered = render_map(document)

    assert "\x1b" not in rendered
    assert "\u202e" not in rendered
    assert "Bad\\nName\\u001b[31m\\u202e" in rendered
    assert "host\\nname" in rendered
    assert "status error: bad\\rthing" in rendered
    assert "- line one\\nline two" in rendered


def test_warning_and_empty_document_are_rendered():
    rendered = render_map(
        {
            "delimiter": None,
            "server": {},
            "folders": [],
            "warnings": ["Could not list subscribed folders: timeout"],
        }
    )

    assert rendered.startswith("IMAP map: unknown host\n")
    assert "(no folders returned)" in rendered
    assert "Warnings:\n- Could not list subscribed folders: timeout\n" in rendered


def test_safe_text_keeps_printable_unicode():
    assert safe_text("Café/日本語") == "Café/日本語"
    assert safe_text("a\tb\u200bc") == "a\\tb\\u200bc"
