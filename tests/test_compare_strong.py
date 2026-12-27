"""The comparison of the two hunters: the rule, and that the mistakes can be put in one by one."""
import compare_strong as compare


def side(shed, stall, false_alarms=0):
    return {"found": shed + stall, "by_shop": {"shed": shed, "stall": stall}, "false_alarms": false_alarms}


def test_the_rule():
    normal = side(14, 4, 1)
    assert compare.decide(normal, side(16, 4, 1))
    assert not compare.decide(normal, side(15, 4, 0)), "one more is not enough"
    assert not compare.decide(normal, side(16, 4, 2)), "more false alarms"
    assert not compare.decide(normal, side(17, 3, 0)), "fewer in one shop"


def test_every_shop_can_be_written_with_each_mistake(tmp_path):
    for shop, (place, bugs) in compare.shed_bugs.SHOPS.items():
        for number in bugs:
            compare.shed_bugs.write_version(shop, [number], tmp_path / shop / str(number))
    compare.shed_bugs.write_version("shed", list(compare.shed_bugs.SHED), tmp_path / "all")
    for file in (compare.HERE / "tool_shed/buggy/app").rglob("*.py"):
        assert file.read_text() == (tmp_path / "all/app" / file.relative_to(compare.HERE / "tool_shed/buggy/app")).read_text()
    assert len(compare.RUNS) == 8


def test_the_hunters_see_no_hint():
    for place, _ in compare.shed_bugs.SHOPS.values():
        for file in [*(place / "buggy").rglob("*.py"), place / "IDEA.md"]:
            assert not any(word in file.read_text().lower() for word in ("bug", "hidden", "mistake", "todo", "fixme")), file
