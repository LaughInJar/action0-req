import os
import pickle
import sys
import unittest
from collections.abc import Callable
from types import FrameType
from typing import Any
from typing import cast
from unittest import mock

from action0.req import Header
from action0.req import Headers
from action0.req import headers as headers_module
from action0.req.headers import HeaderValue


class HeadersInitTestCase(unittest.TestCase):
    """
    tests for :py:meth:`action0.req.headers.Headers.__init__`
    """

    def test_empty_init(self) -> None:
        """
        Test initialization with no headers and with None.
        """
        self.assertEqual(Headers().as_lines(), [])
        self.assertEqual(Headers(None).as_lines(), [])
        self.assertEqual(len(Headers()), 0)

    def test_mapping_init(self) -> None:
        """
        Test initialization from a mapping, with value coercion.
        """
        init: dict[str, HeaderValue] = {
            "Content-Type": "text/html",
            "Content-Length": 123,
            "X-Flag": True,
        }
        headers = Headers(init)
        self.assertEqual(
            headers.as_lines(),
            [("Content-Type", "text/html"), ("Content-Length", "123"), ("X-Flag", "true")],
        )

    def test_mapping_init_multi_value(self) -> None:
        """
        Test that a list value becomes one line per element.
        """
        headers = Headers({"Set-Cookie": ["a=1", "b=2"], "Host": "example.com"})
        self.assertEqual(
            headers.as_lines(),
            [("Set-Cookie", "a=1"), ("Set-Cookie", "b=2"), ("Host", "example.com")],
        )

    def test_tuples_init(self) -> None:
        """
        Test initialization from an iterable of tuples, order preserved.
        """
        headers = Headers([("B", "2"), ("A", "1"), ("b", "3")])
        self.assertEqual(headers.as_lines(), [("B", "2"), ("A", "1"), ("b", "3")])

    def test_raw_block_init(self) -> None:
        """
        Test initialization from a raw header block.
        """
        headers = Headers("Host: example.com\r\nAccept: */*\r\n\r\n")
        self.assertEqual(headers.as_lines(), [("Host", "example.com"), ("Accept", "*/*")])
        # plain "\n" and whitespace around the value are handled too
        headers = Headers("Host:  example.com \nX-Empty:")
        self.assertEqual(headers.as_lines(), [("Host", "example.com"), ("X-Empty", "")])

    def test_raw_block_init_invalid(self) -> None:
        """
        Test that a line without a colon (or without a name) raises.
        """
        with self.assertRaises(ValueError):
            Headers("Host example.com")
        with self.assertRaises(ValueError):
            Headers(": no name")

    def test_copy_init(self) -> None:
        """
        Test that initialization from another instance copies the lines.
        """
        original = Headers([("Set-Cookie", "a=1"), ("Set-Cookie", "b=2")])
        clone = Headers(original)
        self.assertEqual(clone, original)
        clone.add("Set-Cookie", "c=3")
        self.assertEqual(original.get_all("Set-Cookie"), ["a=1", "b=2"])

    def test_header_constants_as_names(self) -> None:
        """
        Test that Header enum members work as field names.
        """
        init: dict[str, str] = {Header.CONTENT_TYPE: "text/html"}
        headers = Headers(init)
        self.assertEqual(headers["content-type"], "text/html")


class HeadersMappingTestCase(unittest.TestCase):
    """
    tests for the :py:class:`typing.MutableMapping` interface of
    :py:class:`action0.req.headers.Headers`
    """

    def test_getitem(self) -> None:
        """
        Test the case-insensitive single-value (last line) lookup.
        """
        headers = Headers([("Set-Cookie", "a=1"), ("Host", "example.com"), ("set-cookie", "b=2")])
        self.assertEqual(headers["Set-Cookie"], "b=2")
        self.assertEqual(headers["SET-COOKIE"], "b=2")
        self.assertEqual(headers.get("set-cookie"), "b=2")
        self.assertIsNone(headers.get("X-Missing"))
        with self.assertRaises(KeyError):
            headers["X-Missing"]

    def test_getitem_no_underscore_normalization(self) -> None:
        """
        Test that an underscore does not match a dash (and vice versa).
        """
        headers = Headers({"Content-Type": "text/html", "X_Custom": "under"})
        with self.assertRaises(KeyError):
            headers["content_type"]
        self.assertEqual(headers["x_custom"], "under")
        self.assertNotIn("X-Custom", headers)

    def test_setitem(self) -> None:
        """
        Test that assignment replaces all lines at the first line's position.
        """
        headers = Headers([("Set-Cookie", "a=1"), ("Host", "example.com"), ("set-cookie", "b=2")])
        headers["SET-COOKIE"] = "c=3"
        self.assertEqual(headers.as_lines(), [("SET-COOKIE", "c=3"), ("Host", "example.com")])
        headers["Accept"] = "*/*"
        self.assertEqual(headers.as_lines()[-1], ("Accept", "*/*"))

    def test_delitem(self) -> None:
        """
        Test that deletion removes all lines of the field.
        """
        headers = Headers([("Set-Cookie", "a=1"), ("Host", "example.com"), ("set-cookie", "b=2")])
        del headers["set-cookie"]
        self.assertEqual(headers.as_lines(), [("Host", "example.com")])
        with self.assertRaises(KeyError):
            del headers["set-cookie"]

    def test_contains(self) -> None:
        """
        Test the case-insensitive membership check.
        """
        headers = Headers({"Content-Type": "text/html"})
        self.assertIn("content-type", headers)
        self.assertIn("CONTENT-TYPE", headers)
        self.assertNotIn("Accept", headers)
        self.assertNotIn(42, headers)

    def test_iter_and_len(self) -> None:
        """
        Test that iteration yields distinct names in first-line order and
        first-line casing.
        """
        headers = Headers([("SET-COOKIE", "a=1"), ("Host", "example.com"), ("set-cookie", "b=2")])
        self.assertEqual(list(headers), ["SET-COOKIE", "Host"])
        self.assertEqual(len(headers), 2)
        self.assertEqual(list(headers.items()), [("SET-COOKIE", "b=2"), ("Host", "example.com")])


class HeadersMethodsTestCase(unittest.TestCase):
    """
    tests for the explicit accessors of :py:class:`action0.req.headers.Headers`
    """

    def test_add_and_get_all(self) -> None:
        """
        Test that add() appends lines and get_all() returns them in order.
        """
        headers = Headers()
        headers.add("Set-Cookie", "a=1")
        headers.add("Host", "example.com")
        headers.add("set-cookie", ["b=2", "c=3"])
        headers.add("X-Nothing", [])
        self.assertEqual(headers.get_all("SET-COOKIE"), ["a=1", "b=2", "c=3"])
        self.assertEqual(headers.get_all("X-Missing"), [])
        self.assertNotIn("X-Nothing", headers)

    def test_get_values(self) -> None:
        """
        Test the RFC 9110 comma-splitting element view.
        """
        headers = Headers("Vary: Accept-Encoding, Accept-Language\nVary: Cookie")
        self.assertEqual(headers.get_all("Vary"), ["Accept-Encoding, Accept-Language", "Cookie"])
        self.assertEqual(
            headers.get_values("vary"), ["Accept-Encoding", "Accept-Language", "Cookie"]
        )
        # whitespace is stripped, empty elements are dropped
        self.assertEqual(Headers({"Via": "a ,, b"}).get_values("Via"), ["a", "b"])

    def test_remove(self) -> None:
        """
        Test removing whole fields and single values.
        """
        headers = Headers([("Set-Cookie", "a=1"), ("Host", "example.com"), ("set-cookie", "b=2")])
        self.assertEqual(headers.remove("set-cookie", "b=2"), ["b=2"])
        self.assertEqual(headers.remove("SET-COOKIE"), ["a=1"])
        self.assertEqual(headers.remove("X-Missing"), [])
        self.assertEqual(headers.as_lines(), [("Host", "example.com")])

    def test_set_empty_removes(self) -> None:
        """
        Test that setting an empty list of values removes the field.
        """
        headers = Headers({"Accept": "*/*"})
        headers.set("accept", [])
        self.assertEqual(headers.as_lines(), [])

    def test_update(self) -> None:
        """
        Test that update() replaces existing fields and appends new ones.
        """
        headers = Headers([("Set-Cookie", "a=1"), ("Host", "example.com"), ("set-cookie", "b=2")])
        headers.update({"set-cookie": ["x=9"], "Accept": "*/*"})
        self.assertEqual(
            headers.as_lines(),
            [("set-cookie", "x=9"), ("Host", "example.com"), ("Accept", "*/*")],
        )
        # all constructor forms work, e.g. a raw header block
        headers.update("Host: other.example")
        self.assertEqual(headers["host"], "other.example")

    def test_clear(self) -> None:
        """
        Test that clear() empties the instance and returns the old lines.
        """
        headers = Headers({"Host": "example.com"})
        self.assertEqual(headers.clear(), [("Host", "example.com")])
        self.assertEqual(len(headers), 0)

    def test_copy(self) -> None:
        """
        Test that copy() returns an independent clone.
        """
        headers = Headers({"Host": "example.com"})
        clone = headers.copy()
        clone["Host"] = "other.example"
        self.assertEqual(headers["Host"], "example.com")
        self.assertEqual(clone["Host"], "other.example")

    def test_sort(self) -> None:
        """
        Test that sort() orders by name but keeps per-field line order.
        """
        headers = Headers([("Set-Cookie", "b=2"), ("Accept", "*/*"), ("set-cookie", "a=1")])
        headers.sort()
        self.assertEqual(
            headers.as_lines(),
            [("Accept", "*/*"), ("Set-Cookie", "b=2"), ("set-cookie", "a=1")],
        )

    def test_as_str(self) -> None:
        """
        Test the wire representation.
        """
        headers = Headers([("Host", "example.com"), ("Accept", "*/*")])
        self.assertEqual(headers.as_str(), "Host: example.com\r\nAccept: */*")
        self.assertEqual(headers.as_str(separator="\n"), "Host: example.com\nAccept: */*")
        self.assertEqual(Headers().as_str(), "")

    def test_as_str_round_trip(self) -> None:
        """
        Test that parsing and re-rendering a header block is lossless.
        """
        block = "Host: example.com\r\nSET-COOKIE: a=1\r\nset-cookie: b=2"
        self.assertEqual(Headers(block).as_str(), block)

    def test_as_dict_and_singles(self) -> None:
        """
        Test the dictionary views.
        """
        headers = Headers([("SET-COOKIE", "a=1"), ("Host", "example.com"), ("set-cookie", "b=2")])
        self.assertEqual(
            headers.as_dict(), {"SET-COOKIE": ["a=1", "b=2"], "Host": ["example.com"]}
        )
        self.assertEqual(headers.singles(), {"SET-COOKIE": "b=2", "Host": "example.com"})


class HeadersEqReprTestCase(unittest.TestCase):
    """
    tests for :py:meth:`action0.req.headers.Headers.__eq__` and
    :py:meth:`action0.req.headers.Headers.__repr__`
    """

    def test_eq_ignores_name_order_and_casing(self) -> None:
        """
        Test that field order and name casing don't matter for equality.
        """
        self.assertEqual(Headers("A: 1\nB: 2"), Headers("b: 2\nA: 1"))
        self.assertEqual(Headers({"Content-Length": 5}), Headers({"CONTENT-LENGTH": "5"}))

    def test_eq_respects_value_order(self) -> None:
        """
        Test that the per-field line order matters for equality.
        """
        self.assertNotEqual(
            Headers({"Set-Cookie": ["a=1", "b=2"]}), Headers({"Set-Cookie": ["b=2", "a=1"]})
        )
        self.assertNotEqual(Headers({"A": "1"}), Headers({"A": "1", "B": "2"}))

    def test_eq_with_mapping(self) -> None:
        """
        Test that plain mappings are converted before comparing.
        """
        self.assertEqual(Headers({"Content-Length": "5"}), {"content-length": 5})
        self.assertNotEqual(Headers({"Content-Length": "5"}), {"content-length": "6"})
        self.assertNotEqual(Headers(), "Host: example.com")

    def test_repr_redacts_secrets(self) -> None:
        """
        Test that repr()/str() redact secret values while as_str() keeps them.
        """
        headers = Headers(
            [("Content-Type", "text/html"), ("AUTHORIZATION", "Bearer token"), ("Cookie", "a=1")]
        )
        self.assertEqual(
            repr(headers), "Headers(Content-Type: text/html, AUTHORIZATION: ***, Cookie: ***)"
        )
        self.assertEqual(str(headers), repr(headers))
        self.assertNotIn("Bearer token", repr(headers))
        self.assertIn("Bearer token", headers.as_str())

    def test_repr_secret_names_overridable(self) -> None:
        """
        Test that the redaction set can be extended per instance.
        """
        headers = Headers({"X-Internal-Token": "secret"})
        headers.secret_names = headers.secret_names | {"x-internal-token"}
        self.assertEqual(repr(headers), "Headers(X-Internal-Token: ***)")


class HeaderTestCase(unittest.TestCase):
    """
    tests for :py:class:`action0.req.headers.Header`
    """

    def test_members_are_strings(self) -> None:
        """
        Test that members are real strings usable wherever a str is expected.
        """
        self.assertIsInstance(Header.CONTENT_TYPE, str)
        self.assertEqual(Header.CONTENT_TYPE, "Content-Type")
        self.assertEqual(str(Header.CONTENT_TYPE), "Content-Type")
        self.assertEqual(f"{Header.CONTENT_TYPE}", "Content-Type")
        self.assertEqual("Accept".join(["<", ">"]), "<" + Header.ACCEPT + ">")

    def test_lookup_by_value(self) -> None:
        """
        Test that members can be looked up from the header name string.
        """
        self.assertIs(Header("ETag"), Header.ETAG)
        self.assertIs(Header("WWW-Authenticate"), Header.WWW_AUTHENTICATE)
        with self.assertRaises(ValueError):
            Header("No-Such-Header")

    def test_common_members(self) -> None:
        """
        Test a sample of members from each registry section.
        """
        # permanent registrations
        self.assertEqual(Header.AUTHORIZATION, "Authorization")
        self.assertEqual(Header.CONTENT_LENGTH, "Content-Length")
        self.assertEqual(Header.SET_COOKIE, "Set-Cookie")
        self.assertEqual(Header.X_FRAME_OPTIONS, "X-Frame-Options")
        # deprecated registrations
        self.assertEqual(Header.PRAGMA, "Pragma")
        self.assertEqual(Header.ACCEPT_CHARSET, "Accept-Charset")
        # provisional registrations
        self.assertEqual(Header.PERMISSIONS_POLICY, "Permissions-Policy")
        # unregistered de-facto standards
        self.assertEqual(Header.X_FORWARDED_FOR, "X-Forwarded-For")
        self.assertEqual(Header.X_REQUEST_ID, "X-Request-Id")

    def test_registry_size(self) -> None:
        """
        Test that the full IANA registry made it into the enum.
        """
        # 190 permanent + 8 deprecated + 23 provisional + 10 de-facto
        self.assertEqual(len(Header), 231)

    def test_values_unique(self) -> None:
        """
        Test that no two members share a header name (which would silently
        turn one of them into an alias).
        """
        # __members__ and not the enum itself: iterating an enum skips
        # the aliases, which are exactly what this is looking for
        members = Header.__members__
        self.assertEqual(len(members), len(Header))
        values = [member.value for member in members.values()]
        self.assertEqual(len(values), len(set(values)))


class HeadersValidationTestCase(unittest.TestCase):
    """
    tests for what :py:class:`action0.req.headers.Headers` refuses to
    take in
    """

    def test_line_breaks_in_values_are_refused(self) -> None:
        """
        Test that a value cannot smuggle in a header line of its own:
        a CR, an LF or a NUL raises, whichever way the value comes in,
        and nothing is added.
        """
        headers = Headers({"Accept": "*/*"})
        for value in ("1\r\nSet-Cookie: evil=1", "1\nX: y", "1\rX: y", "a\x00b"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    headers.add("X-A", value)
                with self.assertRaises(ValueError):
                    headers.set("X-A", value)
                with self.assertRaises(ValueError):
                    headers["X-A"] = value
                with self.assertRaises(ValueError):
                    headers.update({"X-A": value})
                with self.assertRaises(ValueError):
                    Headers({"X-A": value})
                with self.assertRaises(ValueError):
                    Headers([("X-A", ["fine", value])])
        self.assertEqual(headers.as_str(), "Accept: */*")

    def test_line_breaks_in_names_are_refused(self) -> None:
        """
        Test that a field name cannot break out of its line either.
        """
        for name in ("X-A: 1\r\nEvil", "X\nY", "X\rY", "X\x00"):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    Headers([(name, "1")])
                with self.assertRaises(ValueError):
                    Headers().set(name, "1")

    def test_error_names_the_field_and_the_character(self) -> None:
        """
        Test that the error says which field it is about and what is
        wrong with the value.
        """
        with self.assertRaisesRegex(ValueError, "'X-Trace' contains a line feed"):
            Headers().add("X-Trace", "a\nb")

    def test_names_must_be_strings(self) -> None:
        """
        Test that a name that is not a string raises a TypeError instead
        of failing later in a lookup.
        """
        with self.assertRaises(TypeError):
            Headers(cast("Any", [(1, "x")]))
        with self.assertRaises(TypeError):
            Headers().add(cast("Any", b"X-A"), "x")

    def test_bytes_values_are_refused(self) -> None:
        """
        Test that bytes are not taken for a list of values — iterating
        them gives numbers — and not for a value either.
        """
        values: list[Any] = [b"ab", bytearray(b"ab"), memoryview(b"ab")]
        for value in values:
            with self.subTest(value=type(value).__name__):
                with self.assertRaises(TypeError):
                    Headers({"X": value})
                with self.assertRaises(TypeError):
                    Headers().add("X", ["fine", value])
                with self.assertRaises(TypeError):
                    Headers("X: ab").remove("X", value)

    def test_string_items_are_refused(self) -> None:
        """
        Test that a string among the items of an iterable is not unpacked
        into a name and a value ("ab" is not the header "a: b").
        """
        with self.assertRaises(TypeError):
            Headers(cast("Any", ["ab", "cd"]))
        with self.assertRaises(TypeError):
            Headers(cast("Any", [b"ab"]))


class HeadersRawBlockTestCase(unittest.TestCase):
    """
    tests for the parsing of a raw header block
    """

    def test_only_cr_lf_and_lf_end_a_line(self) -> None:
        """
        Test that the characters str.splitlines() also takes for line
        ends are part of the value.
        """
        for char in ("\x0b", "\x0c", "\x1c", "\x1d", "\x1e", "\x85", " ", " "):
            with self.subTest(char=repr(char)):
                headers = Headers(f"X-A: a{char}b\r\nX-B: c\nX-C: d")
                self.assertEqual(
                    headers.as_lines(), [("X-A", f"a{char}b"), ("X-B", "c"), ("X-C", "d")]
                )

    def test_lone_carriage_return_is_refused(self) -> None:
        """
        Test that a CR without an LF is neither a line end nor allowed
        in a value.
        """
        with self.assertRaises(ValueError):
            Headers("A: 1\rB: 2")

    def test_whitespace_in_the_name_is_refused(self) -> None:
        """
        Test that a line is not a header line if there is whitespace
        before the colon, inside the name or ahead of it: the request
        smuggling vector of RFC 9112, a request line, a folded line.
        """
        for block in ("Name : v", "Name\t: v", "GET http://x/ HTTP/1.1", " folded: v", ": v"):
            with self.subTest(block=block):
                with self.assertRaises(ValueError):
                    Headers(f"A: 1\n{block}")

    def test_value_whitespace_is_stripped(self) -> None:
        """
        Test that the optional whitespace around a value is not part of
        it, while the name is taken as written.
        """
        self.assertEqual(Headers("A:1\nB: \t 2 \t").as_lines(), [("A", "1"), ("B", "2")])


class HeadersGetValuesTestCase(unittest.TestCase):
    """
    tests for the list splitting of
    :py:meth:`action0.req.headers.Headers.get_values`
    """

    def test_quoted_commas_are_not_separators(self) -> None:
        """
        Test that a comma inside a quoted string belongs to its element.
        """
        headers = Headers('Cache-Control: private="a,b", max-age=1\nCache-Control: no-store')
        self.assertEqual(
            headers.get_values("cache-control"), ['private="a,b"', "max-age=1", "no-store"]
        )

    def test_escaped_quote_does_not_end_the_string(self) -> None:
        """
        Test that a backslash-escaped quote inside a quoted string is
        not its end.
        """
        headers = Headers([("X-List", r'"a\",b", c')])
        self.assertEqual(headers.get_values("X-List"), [r'"a\",b"', "c"])
        headers = Headers([("X-List", r'"a\\", b')])
        self.assertEqual(headers.get_values("X-List"), [r'"a\\"', "b"])

    def test_unclosed_quote_takes_the_rest(self) -> None:
        """
        Test that a quote that is never closed does not lose anything:
        the rest of the line is one element.
        """
        self.assertEqual(Headers([("X-List", 'a, "b, c')]).get_values("X-List"), ["a", '"b, c'])

    def test_empty_elements_are_dropped(self) -> None:
        """
        Test that empty elements are still dropped.
        """
        self.assertEqual(Headers([("X-List", " a ,, b,")]).get_values("X-List"), ["a", "b"])


class HeadersCopyTestCase(unittest.TestCase):
    """
    tests for what :py:meth:`action0.req.headers.Headers.copy` keeps
    """

    def test_copy_keeps_the_subclass(self) -> None:
        """
        Test that the copy of a subclass is of that subclass, and with
        it redacts what the subclass redacts.
        """

        class _Strict(Headers):
            secret_names = Headers.secret_names | {"x-token"}

        headers = _Strict({"X-Token": "s3cr3t"})
        duplicate = headers.copy()
        self.assertIs(type(duplicate), _Strict)
        self.assertEqual(repr(duplicate), "_Strict(X-Token: ***)")

    def test_copy_keeps_the_secret_names_of_the_instance(self) -> None:
        """
        Test that a redaction set assigned to an instance travels with
        its copies.
        """
        headers = Headers({"X-Token": "s3cr3t"})
        headers.secret_names = headers.secret_names | {"x-token"}
        self.assertEqual(repr(headers.copy()), "Headers(X-Token: ***)")
        self.assertEqual(repr(headers.copy().copy()), "Headers(X-Token: ***)")

    def test_copy_does_not_need_the_constructor(self) -> None:
        """
        Test that a subclass with a constructor of its own can be
        copied, and that the lines of the copy are its own.
        """

        class _Tagged(Headers):
            def __init__(self, tag: str) -> None:
                super().__init__()
                self.tag = tag

        headers = _Tagged("t")
        headers.add("A", "1")
        duplicate = headers.copy()
        duplicate.add("B", "2")
        self.assertEqual(duplicate.tag, "t")
        self.assertEqual(headers.as_lines(), [("A", "1")])
        self.assertEqual(duplicate.as_lines(), [("A", "1"), ("B", "2")])

    def test_pickle_round_trip(self) -> None:
        """
        Test that headers survive pickling, with order and casing.
        """
        headers = Headers("B: 2\na: 1\nA: 3")
        restored = pickle.loads(pickle.dumps(headers))
        self.assertEqual(restored.as_lines(), headers.as_lines())


class HeadersMappingMixinTestCase(unittest.TestCase):
    """
    tests for the methods :py:class:`action0.req.headers.Headers`
    inherits from ``MutableMapping``, which work on the single-value view
    """

    def setUp(self) -> None:
        self.headers = Headers("A: 1\nB: 2\na: 3")

    def test_views(self) -> None:
        """
        Test keys(), values() and items(): one entry per field, with the
        last value.
        """
        self.assertEqual(list(self.headers.keys()), ["A", "B"])
        self.assertEqual(list(self.headers.values()), ["3", "2"])
        self.assertEqual(list(self.headers.items()), [("A", "3"), ("B", "2")])
        self.assertIn("b", self.headers.keys())

    def test_get(self) -> None:
        """
        Test get() with and without a default.
        """
        self.assertEqual(self.headers.get("a"), "3")
        self.assertIsNone(self.headers.get("C"))
        self.assertEqual(self.headers.get("C", "x"), "x")

    def test_pop(self) -> None:
        """
        Test that pop() returns the last value and removes the field
        with all its lines.
        """
        self.assertEqual(self.headers.pop("A"), "3")
        self.assertEqual(self.headers.as_lines(), [("B", "2")])
        self.assertEqual(self.headers.pop("A", "gone"), "gone")
        with self.assertRaises(KeyError):
            self.headers.pop("A")

    def test_popitem(self) -> None:
        """
        Test that popitem() takes the first field.
        """
        self.assertEqual(self.headers.popitem(), ("A", "3"))
        self.assertEqual(self.headers.as_lines(), [("B", "2")])

    def test_setdefault(self) -> None:
        """
        Test that setdefault() leaves an existing field alone and adds a
        missing one.
        """
        self.assertEqual(self.headers.setdefault("b", "x"), "2")
        self.assertEqual(self.headers.setdefault("C", "x"), "x")
        self.assertEqual(self.headers.get_all("C"), ["x"])

    def test_update_with_nothing(self) -> None:
        """
        Test that update() without headers changes nothing.
        """
        self.headers.update()
        self.headers.update(None)
        self.assertEqual(self.headers.as_lines(), [("A", "1"), ("B", "2"), ("a", "3")])


class HeadersEqRobustnessTestCase(unittest.TestCase):
    """
    tests for comparing :py:class:`action0.req.headers.Headers` with
    mappings that cannot be headers
    """

    def test_unconvertible_mappings_are_unequal(self) -> None:
        """
        Test that a comparison answers instead of raising.
        """
        headers = Headers({"A": "1"})
        others: list[dict[Any, Any]] = [
            {"A": None},
            {1: "x"},
            {"A": b"1"},
            {"A": "1\r\nB: 2"},
        ]
        for other in others:
            with self.subTest(other=other):
                self.assertFalse(headers == other)
                self.assertTrue(headers != other)


class HeadersNameTestCase(unittest.TestCase):
    """
    tests for the field names :py:class:`action0.req.headers.Headers`
    refuses, and for how it matches the ones it takes
    """

    def test_every_character_is_judged_as_a_character_loop_would(self) -> None:
        """
        Test the one-search name check against the rule it implements,
        spelled out per character, for every code point there is: a
        name must not contain whitespace (as ``str.isspace()`` defines
        it), a NUL or a colon.
        """
        everything = "".join(map(chr, range(sys.maxunicode + 1)))
        refused = set(headers_module._BAD_NAME.findall(everything))
        expected = {char for char in everything if char.isspace() or char in "\x00:"}
        self.assertEqual(refused, expected)
        # and the check is what stands between a name and the lines
        for char in ("\x1f", "\x85", "\u2028", "\u3000"):
            with self.subTest(char=char):
                with self.assertRaises(ValueError):
                    Headers().add(f"X{char}A", "1")
        headers = Headers()
        headers.add("X\u200bA", "1")  # a zero width space is not whitespace
        self.assertEqual(headers.as_lines(), [("X\u200bA", "1")])

    def test_a_refused_name_is_told_which_rule_it_breaks(self) -> None:
        """
        Test that the error still names the reason, whichever form the
        value has (text takes a shortcut through the checks, everything
        else the general path).
        """
        reasons = (
            ("", "must not be empty"),
            ("X A", "contains whitespace"),
            ("X\tA", "contains whitespace"),
            ("X:A", "contains a colon"),
            ("X\rA", "a carriage return"),
            ("X\nA", "a line feed"),
            ("X\x00A", "a NUL character"),
        )
        for name, reason in reasons:
            for value in ("text", 1, ["text"]):
                with self.subTest(name=name, value=value):
                    with self.assertRaisesRegex(ValueError, reason):
                        Headers().add(name, cast("Any", value))
        for value in ("a\rb", "a\nb", "a\x00b"):
            for form in (value, [value]):
                with self.subTest(form=form):
                    with self.assertRaisesRegex(ValueError, "value of the header 'X-A' contains"):
                        Headers().add("X-A", form)

    def test_text_and_other_values_end_up_as_the_same_lines(self) -> None:
        """
        Test that the shortcut for a text value and the general path
        produce the same lines — also for names and values that are
        members of a string enum.
        """
        direct = Headers()
        direct.add("Accept", "text/html")
        direct.add(Header.CONTENT_TYPE, "application/json")
        direct.add("X-Mode", Header.ACCEPT)

        listed = Headers()
        listed.add("Accept", ["text/html"])
        listed.add(Header.CONTENT_TYPE, ["application/json"])
        listed.add("X-Mode", [Header.ACCEPT])

        self.assertEqual(direct.as_lines(), listed.as_lines())
        self.assertEqual(
            direct.as_lines(),
            [("Accept", "text/html"), ("Content-Type", "application/json"), ("X-Mode", "Accept")],
        )
        self.assertEqual(direct, Headers(direct.as_lines()))

    def test_names_that_are_not_names_are_refused(self) -> None:
        """
        Test that a name which a recipient would not read as that name —
        empty, with whitespace anywhere, with a colon — raises whichever
        way it comes in, and that nothing is added.
        """
        headers = Headers({"Accept": "*/*"})
        names = (
            "",
            " Transfer-Encoding",
            "Transfer-Encoding ",
            "Transfer-Encoding\t",
            "X A",
            "X\xa0A",
            "X\x0bA",
            "Foo: bar",
            ":authority",
        )
        for name in names:
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    headers.add(name, "1")
                with self.assertRaises(ValueError):
                    headers.set(name, "1")
                with self.assertRaises(ValueError):
                    headers[name] = "1"
                with self.assertRaises(ValueError):
                    headers.update({name: "1"})
                with self.assertRaises(ValueError):
                    Headers({name: "1"})
                with self.assertRaises(ValueError):
                    Headers([(name, "1")])
        self.assertEqual(headers.as_str(), "Accept: */*")

    def test_error_says_what_is_wrong_with_the_name(self) -> None:
        """
        Test the three messages: empty, whitespace, colon.
        """
        with self.assertRaisesRegex(ValueError, "must not be empty"):
            Headers().add("", "1")
        with self.assertRaisesRegex(ValueError, "whitespace.*'Content-Length '"):
            Headers().add("Content-Length ", "0")
        with self.assertRaisesRegex(ValueError, "a colon.*'Foo:bar'"):
            Headers().add("Foo:bar", "x")

    def test_whatever_is_taken_can_be_parsed_again(self) -> None:
        """
        Test that the rendering of headers built line by line is a raw
        block the constructor accepts — the two ways in agree on what a
        name is.
        """
        headers = Headers([("X-Odd_Name!", "1"), ("Bücher", "2"), ("x.y", "3")])
        self.assertEqual(Headers(headers.as_str()).as_lines(), headers.as_lines())

    def test_only_ascii_letters_are_matched_without_case(self) -> None:
        """
        Test that a lookalike from outside ASCII — "ſ" casefolds to "s",
        the Kelvin sign to "k" — is a field of its own and not the
        ``Host`` or ``Cookie`` header.
        """
        headers = Headers([("Hoſt", "evil.example"), ("Coo\u212aie", "x"), ("HOST", "a")])
        self.assertEqual(headers["host"], "a")
        self.assertEqual(headers.get_all(Header.HOST), ["a"])
        self.assertIsNone(headers.get("cookie"))
        self.assertNotIn(Header.COOKIE, headers)
        self.assertEqual(len(headers), 3)
        self.assertEqual(
            headers.as_dict(), {"Hoſt": ["evil.example"], "Coo\u212aie": ["x"], "HOST": ["a"]}
        )
        # the ASCII letters of such a name still match without case
        self.assertEqual(headers["hOſT"], "evil.example")
        self.assertNotEqual(Headers({"Hoſt": "a"}), Headers({"Host": "a"}))
        # removing or replacing the real field leaves the lookalike alone
        headers["Host"] = "b"
        self.assertEqual(headers.remove("host"), ["b"])
        self.assertEqual(headers.as_lines(), [("Hoſt", "evil.example"), ("Coo\u212aie", "x")])

    def test_lookalike_of_a_secret_name_is_not_redacted_as_one(self) -> None:
        """
        Test that the repr redacts by the same rule the lookups use.
        """
        headers = Headers([("Cookie", "a=1"), ("COOKIE", "b=2"), ("Coo\u212aie", "visible")])
        self.assertEqual(repr(headers), "Headers(Cookie: ***, COOKIE: ***, Coo\u212aie: visible)")

    def test_sort_ignores_ascii_case(self) -> None:
        """
        Test that sorting goes by the name as the lookups compare it.
        """
        headers = Headers([("b", "1"), ("A", "2"), ("a", "3")])
        headers.sort()
        self.assertEqual(headers.as_lines(), [("A", "2"), ("a", "3"), ("b", "1")])


class HeadersValueTypesTestCase(unittest.TestCase):
    """
    tests for the values :py:class:`action0.req.headers.Headers` takes:
    the same in a list as on their own
    """

    def test_none_in_a_list_is_refused(self) -> None:
        """
        Test that a ``None`` among the values raises instead of being
        sent as the string "None" — as a ``None`` on its own does.
        """
        for values in ([None], ["a", None]):
            with self.subTest(values=values):
                with self.assertRaisesRegex(TypeError, "NoneType"):
                    Headers(cast("Any", {"X-Trace": values}))
                with self.assertRaises(TypeError):
                    Headers().add("X-Trace", cast("Any", values))
        with self.assertRaisesRegex(TypeError, "NoneType"):
            Headers(cast("Any", {"X-Trace": None}))

    def test_other_objects_are_refused(self) -> None:
        """
        Test that only what is declared a header value is taken: an
        arbitrary object is not turned into its ``str()``.
        """
        for value in (object(), 1j):
            with self.subTest(value=value):
                with self.assertRaises(TypeError):
                    Headers().add("X", cast("Any", [value]))
                with self.assertRaises(TypeError):
                    Headers().add("X", cast("Any", value))

    def test_numbers_and_bools_in_a_list(self) -> None:
        """
        Test that the values that are coerced on their own are coerced
        in a list as well.
        """
        values: list[HeaderValue] = [1, 2.5, True, "s"]
        headers = Headers({"X": values})
        self.assertEqual(headers.get_all("X"), ["1", "2.5", "true", "s"])

    def test_bytes_error_says_what_to_do(self) -> None:
        """
        Test that the error for bytes still carries its hint.
        """
        with self.assertRaisesRegex(TypeError, "got bytes: decode it first"):
            Headers(cast("Any", {"X": b"ab"}))

    def test_what_is_no_headers_at_all_is_refused(self) -> None:
        """
        Test that the constructor does not take something it cannot read
        for "no headers".
        """
        for headers in (5, 1.5, object()):
            with self.subTest(headers=headers):
                with self.assertRaisesRegex(TypeError, "headers must be"):
                    Headers(cast("Any", headers))
        self.assertEqual(len(Headers(None)), 0)


class HeadersIndexTestCase(unittest.TestCase):
    """
    tests for the lookups of :py:class:`action0.req.headers.Headers`
    staying right through every kind of change (they are answered from
    an index that is built once and dropped on a change)
    """

    def test_lookups_follow_every_change(self) -> None:
        """
        Test the mapping view after each of the methods that change the
        lines.
        """
        headers = Headers("A: 1\nB: 2")
        self.assertEqual(dict(headers), {"A": "1", "B": "2"})
        headers.add("a", "3")
        self.assertEqual((headers["A"], headers.get_all("a"), len(headers)), ("3", ["1", "3"], 2))
        headers.set("B", ["4", "5"])
        self.assertEqual(headers.get_all("b"), ["4", "5"])
        headers["C"] = "6"
        self.assertIn("c", headers)
        self.assertEqual(headers.remove("A", "1"), ["1"])
        self.assertEqual(headers.get_all("A"), ["3"])
        del headers["a"]
        self.assertNotIn("A", headers)
        headers.update({"b": "7", "D": "8"})
        self.assertEqual(headers.as_dict(), {"b": ["7"], "C": ["6"], "D": ["8"]})
        headers.sort()
        self.assertEqual(list(headers), ["b", "C", "D"])
        headers.clear()
        self.assertEqual((len(headers), list(headers), "b" in headers), (0, [], False))

    def test_results_are_the_callers_own(self) -> None:
        """
        Test that a list handed out is not the one the lookups are
        answered from.
        """
        headers = Headers("A: 1")
        headers.get_all("A").append("2")
        headers.as_dict()["A"].append("3")
        self.assertEqual(headers.get_all("a"), ["1"])
        self.assertEqual(headers.as_dict(), {"A": ["1"]})

    def test_copy_does_not_share_the_index(self) -> None:
        """
        Test that a copy taken after a lookup sees its own changes, and
        the original does not.
        """
        headers = Headers("A: 1")
        self.assertEqual(headers["a"], "1")
        duplicate = headers.copy()
        duplicate.add("A", "2")
        duplicate.add("B", "3")
        self.assertEqual(duplicate.get_all("a"), ["1", "2"])
        self.assertIn("B", duplicate)
        self.assertEqual(headers.get_all("a"), ["1"])
        self.assertNotIn("B", headers)

    def test_fields_may_change_while_iterating(self) -> None:
        """
        Test that iterating the names and removing fields along the way
        works: the iteration is over the names as they were.
        """
        headers = Headers("A: 1\nB: 2\na: 3")
        seen = []
        for name in headers:
            seen.append(name)
            del headers[name]
        self.assertEqual(seen, ["A", "B"])
        self.assertEqual(len(headers), 0)

    def test_instance_from_an_older_pickle(self) -> None:
        """
        Test that an instance whose state has nothing but the lines — as
        pickled by a version without the index — works.
        """
        headers = Headers.__new__(Headers)
        headers.__dict__.update({"_lines": [("A", "1"), ("a", "2")]})
        self.assertEqual(headers["A"], "2")
        headers.add("B", "3")
        self.assertEqual(dict(headers), {"A": "2", "B": "3"})
        restored = pickle.loads(pickle.dumps(headers))
        self.assertEqual(restored, headers)
        self.assertEqual(restored.get_all("a"), ["1", "2"])

    def test_update_replaces_in_place_and_appends(self) -> None:
        """
        Test update() as a whole: the lines of a field that exists are
        replaced at the position of its first line, in the spelling of
        the new field's first line; new fields follow at the end, in
        their order.
        """
        headers = Headers([("A", "1"), ("B", "2"), ("a", "3"), ("C", "4")])
        headers.update([("c", "5"), ("New", "6"), ("A", "7"), ("a", "8"), ("Other", "9")])
        self.assertEqual(
            headers.as_lines(),
            [("A", "7"), ("A", "8"), ("B", "2"), ("c", "5"), ("New", "6"), ("Other", "9")],
        )

    def test_update_with_itself(self) -> None:
        """
        Test that updating headers with themselves keeps every value.
        """
        headers = Headers([("A", "1"), ("B", "2"), ("a", "3")])
        headers.update(headers)
        self.assertEqual(headers.as_lines(), [("A", "1"), ("A", "3"), ("B", "2")])

    def test_many_lines_are_handled_in_linear_time(self) -> None:
        """
        Test that the mapping view of a large number of fields does not
        fold every name for every lookup: the names are folded once per
        build of the index.
        """
        headers = Headers([(f"X-Field-{number}", "v") for number in range(300)])
        calls = 0
        real = headers_module._fold

        def counting(name: str) -> str:
            nonlocal calls
            calls += 1
            return real(name)

        with mock.patch.object(headers_module, "_fold", counting):
            self.assertEqual(len(dict(headers)), 300)
            self.assertEqual(len(headers.items()), 300)
        # 300 to build the index, 300 for the lookups of dict()
        self.assertLessEqual(calls, 1000)


_PACKAGE = os.path.dirname(os.path.abspath(headers_module.__file__)) + os.sep
"""Where the package under test lives (this test module has a path that
looks much the same)."""


def calls_inside_the_package(run: Callable[[], object]) -> int:
    """
    Count the Python function calls ``run`` makes inside ``action0.req``.

    :param run: what to count (called once beforehand, to warm up)
    :return: the number of calls
    """
    calls = 0

    def profiler(frame: FrameType, event: str, arg: Any) -> None:
        nonlocal calls
        # list, dict and set comprehensions are functions of their own up
        # to Python 3.11 and inlined after: left out, for equal counts
        if (
            event == "call"
            and frame.f_code.co_filename.startswith(_PACKAGE)
            and not frame.f_code.co_name.endswith("comp>")
        ):
            calls += 1

    run()
    previous = sys.getprofile()
    sys.setprofile(profiler)
    try:
        run()
    finally:
        sys.setprofile(previous)
    return calls


class HeadersCostTestCase(unittest.TestCase):
    """
    tests that taking in header lines stays cheap: a limit on the Python
    function calls it makes.

    An API client builds :py:class:`~action0.req.headers.Headers` from
    the lines of every response. When each character of each name went
    through a Python loop that took 114 calls for six lines and was the
    most expensive step of a request outside the network. Time cannot be
    limited in a test (it fails on a busy machine); the number of calls
    is the same everywhere. A change that needs more is a decision to
    take with a measurement in hand — then raise the limit here.
    """

    LINES = [
        ("Server", "openresty/1.31.9.1"),
        ("Date", "Tue, 01 Dec 2026 15:32:15 GMT"),
        ("Content-Type", "application/json"),
        ("Transfer-Encoding", "chunked"),
        ("Connection", "keep-alive"),
        ("Content-Encoding", "gzip"),
    ]

    def test_the_counting_counts(self) -> None:
        """
        Test that the counter sees the package at all.
        """
        self.assertEqual(calls_inside_the_package(lambda: Headers()), 1)

    def test_a_text_line_costs_two_calls(self) -> None:
        """
        Test the lines of a response: the constructor, and ``add()`` and
        the check for each line.
        """
        lines = self.LINES
        self.assertLessEqual(calls_inside_the_package(lambda: Headers(lines)), 1 + 2 * len(lines))

    def test_adding_a_line(self) -> None:
        """
        Test a single ``add()`` of a text value.
        """
        headers = Headers()
        self.assertLessEqual(
            calls_inside_the_package(lambda: headers.add("Accept", "application/json")), 2
        )
