"""image.allow はゴミ画像の判定を外せるので、AI の修復は消しても足してもいけない（submit_form と同じ扱い。W006 T640 4 回目の reviewer）。"""

from collector.ai_repair import check_recipe_change

OLD = {
    "rows": "div.c",
    "image": {"selector": "div.s img@src", "allow": ["^/common/content/"]},
    "fields": {"name": {"selector": "p"}},
}


def _new(image: object) -> dict:
    return {"rows": "div.c", "image": image, "fields": {"name": {"selector": "p"}}}


def test_removing_an_existing_allow_is_stopped() -> None:
    assert "allow" in " ".join(check_recipe_change(OLD, _new({"selector": "div.s img@src"})))


def test_keeping_the_same_allow_is_fine() -> None:
    assert (
        check_recipe_change(
            OLD, _new({"selector": "div.s img@src", "allow": ["^/common/content/"]})
        )
        == []
    )


def test_adding_allow_where_there_was_none_is_stopped() -> None:
    old = {
        "rows": "div.c",
        "image": {"selector": "div.s img@src"},
        "fields": {"name": {"selector": "p"}},
    }
    why = " ".join(check_recipe_change(old, _new({"selector": "div.s img@src", "allow": [".*"]})))
    assert "allow" in why


def test_adding_allow_to_a_new_recipe_is_stopped_and_widening_an_existing_one_too() -> None:
    assert check_recipe_change(None, _new({"selector": "img@src", "allow": [".*"]}))
    assert check_recipe_change(
        OLD, _new({"selector": "div.s img@src", "allow": ["^/common/content/", ".*"]})
    )
