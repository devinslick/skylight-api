"""Record ids are validated before they become URL path segments.

yarl resolves ``..`` when a URL is built from a string, so an id like
``../chores/1`` interpolated into ``/api/frames/{fid}/lists/{id}`` turned a
delete on one list into ``DELETE /api/frames/{fid}/chores/1`` — and enough
``../`` reaches another frame. Two runtime layers refuse that (proven in
test_client.py): ``client._id`` wraps every id at a call site, and
``client._request_once`` refuses any finished path that is not ``/api/``
plus id-safe segments — the layer that cannot be bypassed by how a caller
assembled the string.

The static guard here catches the obvious forgets in ``client.py`` and is
honest about what it cannot see.
"""

import ast
from pathlib import Path

import pytest

import skylight_api.client as client_mod
from skylight_api.client import _id
from skylight_api.exceptions import SkylightAPIError

SOURCE = Path(client_mod.__file__).read_text(encoding="utf-8")
ID_NAMES = ("frame_id", "device_id", "alarm_id", "event_id", "list_id", "item_id",
            "chore_id", "reward_id", "recipe_id", "photo_id", "message_id")

TRAVERSALS = ("..", "../lists/42", "../../../frames/other/messages/1",
              "1/../..", "1?x=1", "1#frag", "a/b", "", "123\n")


def path_guard_offenders(source: str) -> list[str]:
    """Static check of how a module builds ``/api/`` paths.

    Flags: an f-string holding ``/api`` that interpolates an id-looking value
    (anything whose text contains ``_id``) not wrapped in ``_id(...)``; an
    ``/api`` literal built with ``+``, ``+=``, ``%``, ``str.join`` or
    ``.format`` — client.py uses none of these, so they are refused outright.
    It cannot see an id renamed through an alias, or a template reached
    through a variable; ``_request_once`` is what covers those.
    """
    tree = ast.parse(source)
    offenders = []
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            text = "".join(str(v.value) for v in node.values if isinstance(v, ast.Constant))
            if "/api" not in text:
                continue
            for part in node.values:
                if not isinstance(part, ast.FormattedValue):
                    continue
                wrapped = (isinstance(part.value, ast.Call)
                           and isinstance(part.value.func, ast.Name)
                           and part.value.func.id == "_id")
                expr = ast.unparse(part.value)
                if not wrapped and "_id" in expr:
                    offenders.append(f"line {part.lineno}: {{{expr}}} in {text.strip()!r}")
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mod)):
            for side in (node.left, node.right):
                if (isinstance(side, ast.Constant) and isinstance(side.value, str)
                        and "/api" in side.value):
                    offenders.append(
                        f"line {node.lineno}: {type(node.op).__name__} on an /api literal"
                    )
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "join"
                and node.args and isinstance(node.args[0], (ast.List, ast.Tuple))):
            for elt in node.args[0].elts:
                if (isinstance(elt, ast.Constant) and isinstance(elt.value, str)
                        and "/api" in elt.value):
                    offenders.append(f"line {node.lineno}: str.join on an /api literal")
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "format"
                and isinstance(node.func.value, ast.Constant)
                and isinstance(node.func.value.value, str)
                and "/api" in node.func.value.value):
            offenders.append(f"line {node.lineno}: .format() on an /api literal")
    return offenders


class IdSegmentTests:
    @pytest.mark.parametrize("value", ("1962469057", "12345-2026-11-11-1400", "abc_DEF-9", 42))
    def test_valid_ids_pass_through_unchanged(self, value: object) -> None:
        assert _id(value) == str(value)

    @pytest.mark.parametrize("value", (*TRAVERSALS, "a.b", "a b"))
    def test_anything_that_could_shape_a_path_is_refused(self, value: str) -> None:
        with pytest.raises(SkylightAPIError, match="not an identifier"):
            _id(value)

    @pytest.mark.parametrize("value", (None, True, False))
    def test_none_and_booleans_are_not_ids(self, value: object) -> None:
        # str(None) would build /api/frames/None/… and surface as an opaque 404.
        with pytest.raises(SkylightAPIError):
            _id(value)


class PathGuardTests:
    def test_client_py_builds_paths_only_through_id(self) -> None:
        assert path_guard_offenders(SOURCE) == []

    def test_every_id_name_in_the_module_is_wrapped(self) -> None:
        # Sanity check that the guard is looking at real paths: every id name
        # client.py interpolates is wrapped somewhere.
        tree = ast.parse(SOURCE)
        unparsed = ast.unparse(tree)
        wrapped = {n.id for node in ast.walk(tree)
                   if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                   and node.func.id == "_id"
                   for arg in node.args for n in ast.walk(arg) if isinstance(n, ast.Name)}
        present = {name for name in ID_NAMES
                   if f"_id({name})" in unparsed or f"{{{name}}}" in unparsed}
        assert present, "no id names found in client.py at all"
        assert present <= wrapped, sorted(present - wrapped)

    def test_the_guard_fails_on_the_mutants_it_claims_to_catch(self) -> None:
        caught = {
            "bare": 'p = f"/api/frames/{frame_id}/lists"',
            "attribute": 'p = f"/api/frames/{self._frame_id}/lists"',
            "concat": 'p = "/api/frames/" + frame_id + "/lists"',
            "augassign": 'p = "x"\np += "/api/frames/" + frame_id',
            "format": 'p = "/api/frames/{}/lists".format(frame_id)',
            "percent": 'p = "/api/frames/%s/lists" % frame_id',
            "join": 'p = "".join(["/api/frames/", frame_id, "/lists"])',
            "split_constant": 'p = "/api" + f"/frames/{frame_id}/lists"',
        }
        for label, snippet in caught.items():
            assert path_guard_offenders(snippet), f"guard passed mutant {label}"

    def test_the_guard_is_honest_about_what_it_cannot_see(self) -> None:
        # An id renamed through an alias, or a template reached through a
        # variable, is invisible to a static check; the runtime boundary
        # (test_client.TestPathSafety) is what refuses those.
        blind = {
            "alias": 'lid = list_id\np = f"/api/frames/{_id(frame_id)}/lists/{lid}"\n',
            "template_var": 't = "/api/frames/%s/lists"\np = t % frame_id\n',
        }
        for label, snippet in blind.items():
            assert path_guard_offenders(snippet) == []

    def test_well_built_paths_pass_the_guard(self) -> None:
        good = (
            'p = f"/api/frames/{_id(frame_id)}/devices/{_id(device_id)}/{action}"\n'
            'q = f"/api/frames/{_id(frame_id)}/chores/create_multiple"\n'
            'r = f"/api/frames/{_id(frame_id)}/nudges/{_id(message_id)}"\n'
            's = f"/api/frames/{_id(frame_id)}/messages/{_id(photo_id)}"\n'
        )
        assert path_guard_offenders(good) == []
