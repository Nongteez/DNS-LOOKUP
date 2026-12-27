"""The working copy: exact bytes, changes of single lines, and what may be saved."""

import sys

import pytest

from dns_inspector.core.hosts_document import HostsDocument, decode
from dns_inspector.core.hosts_parser import parse_hosts
from dns_inspector.models.hosts import EntryStatus

FILE = b"# Title\r\n192.0.2.1   a.example.com  # note\r\n#\t192.0.2.2 b.example.com\r\n"


def document(data=FILE):
    doc = HostsDocument()
    doc.load(decode(data))
    return doc


@pytest.mark.parametrize(
    "data",
    [
        FILE,
        b"",
        b"192.0.2.1 a.example.com",
        b"a\nb\n",
        b"one\r\ntwo\nthree\r\n\r\n",
        b"\xef\xbb\xbf192.0.2.1 a.example.com\r\n",
        b"192.0.2.1 a.example.com # \xe9\x81\xff\r\n",
        "192.0.2.1 a.example.com # ทดสอบ\n".encode(),
        "192.0.2.1 a.example.com #\u00a0x\n".encode(),
    ],
)
def test_unchanged_text_gives_the_same_bytes(data):
    doc = document(data)
    assert doc.encode() == data and not doc.is_changed


def row(address="", hostnames="", comment=""):
    return {"address": address, "hostnames": hostnames, "comment": comment}


def lines(doc):
    return doc.text.split("\n")


def test_only_the_changed_line_differs():
    data = b"192.0.2.1 a # 1\r\ntwo # 2\n192.0.2.3 c # 3\r\nfour # 4\n"
    doc = document(data)
    doc.set_cells({3: {"comment": "new"}})
    assert doc.encode() == data.replace(b"# 3", b"# new")
    doc.load(decode(data))
    doc.remove({2})
    assert doc.encode() == data.replace(b"two # 2\n", b"")


def test_repeated_lines_can_be_removed():
    doc = document(b"x\r\nx\r\nx\r\n")
    doc.remove({2})
    assert doc.encode() == b"x\r\nx\r\n"
    doc.remove({1, 2})
    assert doc.encode() == b""


@pytest.mark.parametrize("data", [b"", b"# a\r\n", b"# a"])
def test_an_added_row_is_a_line_of_its_own(data):
    doc = document(data)
    (number,) = doc.set_cells({}, [row("192.0.2.9", "new.example.com")])
    assert doc.entry(number).status is EntryStatus.ACTIVE
    assert parse_hosts(doc.text).entries[-1].line == number
    assert doc.encode().endswith(b"new.example.com" + doc.base.newline.encode())


def test_disable_and_enable():
    doc = document()
    doc.set_cells({2: {"enabled": False}, 3: {"enabled": True}})
    states = [e.status for e in parse_hosts(doc.text).entries]
    assert states == [EntryStatus.COMMENTED, EntryStatus.ACTIVE]
    assert lines(doc)[2] == "192.0.2.2 b.example.com"
    doc.set_cells({2: {"enabled": True}})
    assert lines(doc)[1] == "192.0.2.1   a.example.com  # note"  # spacing is kept


def test_one_cell_changes_only_its_own_part():
    doc = document()
    doc.set_cells({2: {"address": "192.0.2.7"}})
    assert lines(doc)[1] == "192.0.2.7   a.example.com  # note"
    doc.set_cells({2: {"hostnames": "a.example.com, b.example.com"}})
    assert lines(doc)[1] == "192.0.2.7   a.example.com b.example.com  # note"
    doc.set_cells({2: {"comment": ""}})
    assert lines(doc)[1] == "192.0.2.7   a.example.com b.example.com"


def test_values_of_an_unfinished_row_stay_in_their_cells():
    doc = document(b"")
    first, second = doc.set_cells({}, [row("192.0.2.5"), row(hostnames="b.example.com")])
    assert doc.entry(first).cells.address == "192.0.2.5"
    assert doc.entry(second).cells.hostnames == "b.example.com"
    assert not doc.entry(second).cells.address
    assert [number for number, _ in doc.problems()] == [first, second]
    doc.set_cells({first: {"hostnames": "a.example.com"}, second: {"address": "192.0.2.6"}})
    assert doc.problems() == [] and not doc.drafts
    assert set(parse_hosts(doc.text).mappings) == {"a.example.com", "b.example.com"}


def test_empty_rows_are_never_saved():
    doc = document()
    doc.set_cells({}, [{}, row("192.0.2.9", "z.example.com"), {}])
    assert doc.problems() == []
    assert doc.encode() == FILE + b"192.0.2.9\tz.example.com\r\n"
    doc.load(decode(FILE))
    doc.set_cells({}, [{}])
    assert not doc.is_changed and doc.encode() == FILE


def test_history_covers_both_views():
    doc = document()
    start = doc.text
    doc.set_cells({2: {"address": "192.0.2.7"}, 3: {"address": "192.0.2.8"}}, [{}, {}])
    table = doc.text
    doc.type_text(table + "#")
    doc.type_text(table + "# typed")  # goes on, so it is the same step
    doc.undo()
    assert doc.text == table and len(doc.drafts) == 2
    doc.undo()
    assert doc.text == start and not doc.can_undo and not doc.is_changed
    doc.redo()
    doc.redo()
    assert doc.text == table + "# typed" and not doc.can_redo


def test_typing_elsewhere_keeps_unfinished_rows():
    doc = document()
    (number,) = doc.set_cells({}, [row(hostnames="b.example.com")])
    doc.type_text("# one more\n" + doc.text)
    assert doc.entry(number + 1).cells.hostnames == "b.example.com"
    assert not doc.entry(number + 1).cells.address


def test_a_value_cannot_start_a_second_line():
    doc = document(b"")
    doc.set_cells({}, [row("192.0.2.1", "a.example.com", "x\n192.0.2.6 evil.example.com")])
    assert set(parse_hosts(doc.text).mappings) == {"a.example.com"}


def test_only_new_problems_prevent_saving():
    doc = document(b"old nonsense\r\n192.0.2.1 a.example.com\r\n")
    doc.set_cells({}, [row("192.0.2.2", "b.example.com")])
    assert doc.problems() == []
    doc.type_text(doc.text + "nonsense here\n192.0.2.3 c\x07.example.com\n")
    assert [number for number, _ in doc.problems()] == [4, 5]


def test_characters_that_the_file_cannot_hold():
    doc = document(b"# \xe9\r\n")
    doc.type_text(doc.text + "# ทดสอบ")
    assert "encoding" in doc.problems()[0][1]


@pytest.mark.parametrize("data", [b"a\rb\n", b"a\0b\n", "a\u2028b\n".encode()])
def test_files_that_an_editor_would_change_cannot_be_edited(data):
    doc = document(data)
    assert not doc.can_edit and "external editor" in doc.base.obstacle


def test_a_new_file_uses_the_line_ending_of_the_system():
    assert decode(b"").newline == ("\r\n" if sys.platform == "win32" else "\n")
