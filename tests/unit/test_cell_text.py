"""The clipboard as spreadsheets write it."""

import pytest

from dns_inspector.core.cell_text import read_cells, write_cells


@pytest.mark.parametrize(
    ("text", "cells"),
    [
        ("", []),
        ("192.0.2.1", [["192.0.2.1"]]),
        ("192.0.2.1\r\n192.0.2.2\r\n", [["192.0.2.1"], ["192.0.2.2"]]),
        ("192.0.2.1\n\n192.0.2.2", [["192.0.2.1"], [""], ["192.0.2.2"]]),
        ("192.0.2.1\ta.example.com\tnote", [["192.0.2.1", "a.example.com", "note"]]),
        ('192.0.2.1\t"a\nb"\t"say ""x"""', [["192.0.2.1", "a\nb", 'say "x"']]),
        ('192.0.2.1\t"open', [["192.0.2.1", '"open']]),
        ("192.0.2.1,a.example.com,x\n192.0.2.2,b.example.com,", None),
        ("192.0.2.1;a.example.com;x\n192.0.2.2;b.example.com;", None),
        ("192.0.2.1  a.example b.example # x", [["192.0.2.1", "a.example b.example", "x"]]),
        ("a, b\nc", [["a, b"], ["c"]]),
    ],
)  # fmt: skip
def test_rows_of_mappings(text, cells):
    expected = [["192.0.2.1", "a.example.com", "x"], ["192.0.2.2", "b.example.com", ""]]
    assert read_cells(text, mappings=True) == (expected if cells is None else cells)


def test_commas_and_spaces_belong_to_a_value_elsewhere():
    assert read_cells("a.example.com, b.example.com") == [["a.example.com, b.example.com"]]
    assert read_cells("192.0.2.1 a.example.com") == [["192.0.2.1 a.example.com"]]


def test_copied_cells_can_be_read_again():
    rows = [["192.0.2.1", "", 'a "b"'], ["", "x\ty", ""]]
    assert read_cells(write_cells(rows)) == rows
