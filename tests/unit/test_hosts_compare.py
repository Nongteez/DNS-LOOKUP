from time import perf_counter

from dns_inspector.core.hosts_compare import Change, compare_texts

OLD = "# Title\n192.0.2.1 a.example.com\n192.0.2.2 b.example.com # x\n# 192.0.2.3 c.example.com\n"


def changes(old, new):
    return [(d.change, d.old_number, d.new_number) for d in compare_texts(old, new)
            if d.change is not Change.SAME]  # fmt: skip


def test_same_text():
    assert changes(OLD, OLD) == [] and len(compare_texts(OLD, OLD)) == 4


def test_added_and_removed():
    assert changes(OLD, OLD + "192.0.2.9 z.example.com\n") == [(Change.ADDED, 0, 5)]
    assert changes(OLD, OLD.replace("192.0.2.1 a.example.com\n", "")) == [(Change.REMOVED, 2, 0)]


def test_enabled_and_disabled():
    new = OLD.replace("# 192.0.2.3", "192.0.2.3").replace("192.0.2.1", "# 192.0.2.1")
    assert changes(OLD, new) == [(Change.DISABLED, 2, 2), (Change.ENABLED, 4, 4)]


def test_changed_values_are_named():
    def details(old, new):
        return [d.details for d in compare_texts(OLD, OLD.replace(old, new)) if d.details]

    assert details("192.0.2.1", "192.0.2.8") == ["Address: 192.0.2.1 → 192.0.2.8"]
    assert details("b.example.com", "n.example.com") == ["Hostnames: b.example.com → n.example.com"]
    assert details("# x", "") == ["Comment: x → none"]


def test_every_line_of_both_versions_is_shown():
    new = "192.0.2.2 b.example.com\n# other\n192.0.2.1 a.example.com q.example.com\n"
    found = compare_texts(OLD, new)
    assert [d.old_number for d in found if d.old_number] == [1, 2, 3, 4]
    assert [d.new_number for d in found if d.new_number] == [1, 2, 3]


def test_a_change_in_a_long_file_is_found_quickly():
    old = "".join(f"0.0.0.0 h{n}.example.com\n" for n in range(50_000))
    start = perf_counter()
    assert changes(old, old.replace("h25000.", "x.")) == [(Change.MODIFIED, 25_001, 25_001)]
    assert perf_counter() - start < 5
