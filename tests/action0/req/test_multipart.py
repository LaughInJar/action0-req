import asyncio
import email
import email.policy
import tempfile
import unittest
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from typing import cast

from action0.req import BodyProducer
from action0.req import FileBody
from action0.req import IterableBody
from action0.req import MultipartBody
from action0.req import Part
from action0.req import Request


def parsed(body: MultipartBody) -> "list[tuple[str | None, str | None, str | None, bytes]]":
    """
    The parts of an encoded body as an independent parser reads them —
    the standard library's MIME parser.

    :param body: the multipart body
    :return: per part its field name, filename, content type (``None``
             if the part announces none) and content
    """
    message = email.message_from_bytes(
        b"Content-Type: " + body.content_type.encode() + b"\r\n\r\n" + body.as_bytes(),
        policy=email.policy.HTTP,
    )
    assert message.is_multipart()
    parts = []
    for part in message.iter_parts():
        disposition = part["Content-Disposition"]
        parts.append(
            (
                disposition.params.get("name"),
                disposition.params.get("filename"),
                part["Content-Type"] and part.get_content_type(),
                cast("bytes", part.get_payload(decode=True)),
            )
        )
    return parts


class PartTestCase(unittest.TestCase):
    """
    tests for :py:class:`action0.req.multipart.Part`
    """

    def test_plain_part(self) -> None:
        """
        Test a part that is only content: no filename, no content type.
        """
        part = Part("text")
        self.assertEqual(part.content, "text")
        self.assertIsNone(part.filename)
        self.assertIsNone(part.content_type)
        self.assertEqual(len(part.headers), 0)
        self.assertEqual(repr(part), "Part()")

    def test_content_type_is_guessed_from_the_filename(self) -> None:
        """
        Test that a filename brings a content type along: guessed from
        its ending, ``application/octet-stream`` if that says nothing —
        and that a given one wins.
        """
        self.assertEqual(Part(b"x", filename="report.pdf").content_type, "application/pdf")
        self.assertEqual(Part(b"x", filename="data.json").content_type, "application/json")
        self.assertEqual(
            Part(b"x", filename="blob.unknown-ending").content_type, "application/octet-stream"
        )
        self.assertEqual(Part(b"x", filename="noending").content_type, "application/octet-stream")
        self.assertEqual(
            Part(b"x", filename="report.pdf", content_type="text/plain").content_type,
            "text/plain",
        )
        # without a filename only what is given
        self.assertEqual(
            Part("{}", content_type="application/json").content_type, "application/json"
        )

    def test_the_content_stays_out_of_the_repr(self) -> None:
        """
        Test the repr: the filename and the type, never the content.
        """
        part = Part(b"secret bytes", filename="key.pem", content_type="application/x-pem-file")
        self.assertEqual(
            repr(part), "Part(filename='key.pem', content_type='application/x-pem-file')"
        )
        self.assertNotIn("secret", repr(part))

    def test_file_part(self) -> None:
        """
        Test a part for a file on disk: the content is a producer over
        the file, the filename the last component of the path unless
        another is given.
        """
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "2026 Q3.pdf"
            path.write_bytes(b"%PDF-1.7 content")

            part = Part.file(path)
            self.assertIsInstance(part.content, FileBody)
            self.assertEqual(part.filename, "2026 Q3.pdf")
            self.assertEqual(part.content_type, "application/pdf")

            renamed = Part.file(str(path), filename="report.bin", content_type="x/y")
            self.assertEqual((renamed.filename, renamed.content_type), ("report.bin", "x/y"))

    def test_what_is_not_content_is_refused(self) -> None:
        """
        Test the content types a part does not take.
        """
        for bad in (None, 5, bytearray(b"x"), memoryview(b"x"), ["x"], {"a": 1}):
            with self.subTest(content=bad):
                with self.assertRaisesRegex(TypeError, "must be a str, bytes or a BodyProducer"):
                    Part(cast("Any", bad))

    def test_headers_of_its_own(self) -> None:
        """
        Test further part headers — and that the two the body writes
        itself, and anything that would start a new line, are refused.
        """
        part = Part("x", headers={"Content-ID": "<1>", "X-Note": ["a", "b"]})
        self.assertEqual(
            part.headers.as_lines(), [("Content-ID", "<1>"), ("X-Note", "a"), ("X-Note", "b")]
        )

        for name in ("Content-Disposition", "content-type", "CONTENT-TYPE"):
            with self.subTest(name=name):
                with self.assertRaisesRegex(ValueError, "is written by the body"):
                    Part("x", headers={name: "text/plain"})
        with self.assertRaises(ValueError):
            Part("x", headers={"X-A": "1\r\nX-B: 2"})
        with self.assertRaises(ValueError):
            Part("x", content_type="text/plain\r\nX-Injected: 1")


class MultipartBodyTestCase(unittest.TestCase):
    """
    tests for :py:class:`action0.req.multipart.MultipartBody`
    """

    def test_text_fields_byte_for_byte(self) -> None:
        """
        Test the encoding itself: boundary lines, the disposition
        header, the blank line, CRLF everywhere, the closing line.
        """
        body = MultipartBody({"title": "Quarterly report", "note": ""}, boundary="b")
        self.assertEqual(
            body.as_bytes(),
            b"--b\r\n"
            b'Content-Disposition: form-data; name="title"\r\n'
            b"\r\n"
            b"Quarterly report\r\n"
            b"--b\r\n"
            b'Content-Disposition: form-data; name="note"\r\n'
            b"\r\n"
            b"\r\n"
            b"--b--\r\n",
        )

    def test_no_fields(self) -> None:
        """
        Test an empty form: just the closing line.
        """
        body = MultipartBody({}, boundary="b")
        self.assertEqual(body.as_bytes(), b"--b--\r\n")
        self.assertEqual(body.content_length(), 7)

    def test_an_independent_parser_reads_it(self) -> None:
        """
        Test the body against the standard library's MIME parser: every
        kind of part comes out as it went in.
        """
        body = MultipartBody(
            [
                ("title", "Jahresbericht für Köln"),
                ("count", 3),
                ("draft", False),
                ("ratio", 0.5),
                ("raw", b"\x00\x01\xff"),
                ("file", Part(b"%PDF-1.7", filename="bericht.pdf")),
                ("meta", Part('{"a": 1}', content_type="application/json")),
            ]
        )
        self.assertEqual(
            parsed(body),
            [
                ("title", None, None, "Jahresbericht für Köln".encode()),
                ("count", None, None, b"3"),
                ("draft", None, None, b"false"),
                ("ratio", None, None, b"0.5"),
                ("raw", None, None, b"\x00\x01\xff"),
                ("file", "bericht.pdf", "application/pdf", b"%PDF-1.7"),
                ("meta", None, "application/json", b'{"a": 1}'),
            ],
        )

    def test_a_field_can_occur_several_times(self) -> None:
        """
        Test lists and tuples as values — one part each, under the same
        name, in order — and the same from repeated pairs.
        """
        listed = MultipartBody({"tag": ["a", "b"], "n": (1, 2)}, boundary="b")
        paired = MultipartBody([("tag", "a"), ("tag", "b"), ("n", 1), ("n", 2)], boundary="b")
        self.assertEqual(listed.as_bytes(), paired.as_bytes())
        self.assertEqual([name for name, _, _, _ in parsed(listed)], ["tag", "tag", "n", "n"])
        # an empty list is no part at all
        self.assertEqual(MultipartBody({"tag": []}, boundary="b").as_bytes(), b"--b--\r\n")

    def test_names_and_filenames_cannot_break_out(self) -> None:
        """
        Test the characters that would end the quoted value or the
        line: percent-encoded, as browsers do it. Everything else —
        non-ASCII text, a backslash, a semicolon — is sent as it is.
        """
        body = MultipartBody(
            [('a"b\r\nc', Part(b"x", filename='x"y\nz.txt')), ("größe;x\\y", "1")], boundary="b"
        )
        encoded = body.as_bytes()
        self.assertIn(b'name="a%22b%0D%0Ac"; filename="x%22y%0Az.txt"', encoded)
        self.assertIn('name="größe;x\\y"'.encode(), encoded)
        # nothing a name contributes starts a line of its own
        self.assertEqual(encoded.count(b"\r\nContent-Disposition:"), 2)

    def test_part_headers_are_written(self) -> None:
        """
        Test the order of a part's header lines: disposition, type, then
        its own.
        """
        body = MultipartBody(
            {"file": Part(b"x", filename="a.txt", headers={"X-Checksum": "abc"})}, boundary="b"
        )
        self.assertEqual(
            body.as_bytes(),
            b"--b\r\n"
            b'Content-Disposition: form-data; name="file"; filename="a.txt"\r\n'
            b"Content-Type: text/plain\r\n"
            b"X-Checksum: abc\r\n"
            b"\r\n"
            b"x\r\n"
            b"--b--\r\n",
        )

    def test_boundary(self) -> None:
        """
        Test the boundary: random and different for every body unless
        given, written into the content type — in quotes where its
        characters need them.
        """
        first, second = MultipartBody({}), MultipartBody({})
        self.assertRegex(first.boundary, r"\A[0-9a-f]{32}\Z")
        self.assertNotEqual(first.boundary, second.boundary)
        self.assertEqual(first.content_type, f"multipart/form-data; boundary={first.boundary}")

        self.assertEqual(
            MultipartBody({}, boundary="simple-1_2.3").content_type,
            "multipart/form-data; boundary=simple-1_2.3",
        )
        self.assertEqual(
            MultipartBody({}, boundary="with space:and/more").content_type,
            'multipart/form-data; boundary="with space:and/more"',
        )
        self.assertEqual(MultipartBody({}, boundary="x" * 70).boundary, "x" * 70)

    def test_what_is_not_a_boundary_is_refused(self) -> None:
        """
        Test the limits of :rfc:`2046`: 1 to 70 characters from a fixed
        set, no space at the end — and nothing that could end the line.
        """
        for bad in ("", "x" * 71, "trailing ", "new\r\nline", 'quo"te', "semi;colon", "ümlaut"):
            with self.subTest(boundary=bad):
                with self.assertRaisesRegex(ValueError, "not a multipart boundary"):
                    MultipartBody({}, boundary=bad)

    def test_length_is_the_length_of_the_encoded_body(self) -> None:
        """
        Test ``content_length()`` for bodies whose parts all know their
        length — text beyond ASCII and a file included.
        """
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "data.bin"
            path.write_bytes(b"\x00" * 5000)
            body = MultipartBody(
                {"title": "Größe", "raw": b"abc", "file": Part.file(path), "tags": ["a", "b"]}
            )
            self.assertEqual(body.content_length(), len(body.as_bytes()))

    def test_length_is_unknown_with_a_part_that_does_not_know_its_own(self) -> None:
        """
        Test a part streaming from a generator: the body cannot say how
        long it will be.
        """

        def pieces() -> Iterator[bytes]:
            yield b"abc"

        body = MultipartBody({"title": "x", "stream": IterableBody(pieces())})
        self.assertIsNone(body.content_length())

    def test_a_producer_part_is_streamed(self) -> None:
        """
        Test that the content of a producer is passed on chunk by chunk
        as the body is read — not collected first.
        """
        produced: list[bytes] = []

        def pieces() -> Iterator[bytes]:
            for piece in (b"first", b"second"):
                produced.append(piece)
                yield piece

        body = MultipartBody({"stream": IterableBody(pieces())}, boundary="b")
        chunks = body.chunks()
        self.assertTrue(next(chunks).startswith(b"--b\r\n"))
        self.assertEqual(produced, [])
        self.assertEqual(next(chunks), b"first")
        self.assertEqual(produced, [b"first"])
        self.assertEqual(list(chunks), [b"second", b"\r\n", b"--b--\r\n"])

    def test_a_file_is_read_from_disk_every_time(self) -> None:
        """
        Test a file part: streamed from disk, and — a file given by its
        path being reopened for every read — the body can be read again,
        as a retry does.
        """
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "notes.txt"
            path.write_bytes(b"line one\nline two\n")
            body = MultipartBody({"file": Part.file(path)}, boundary="b")
            expected = (
                b"--b\r\n"
                b'Content-Disposition: form-data; name="file"; filename="notes.txt"\r\n'
                b"Content-Type: text/plain\r\n"
                b"\r\n"
                b"line one\nline two\n\r\n"
                b"--b--\r\n"
            )
            self.assertEqual(body.as_bytes(), expected)
            self.assertEqual(b"".join(body.chunks()), expected)

    def test_async_chunks_are_the_same_bytes(self) -> None:
        """
        Test ``achunks()`` against ``chunks()``, with every kind of
        content.
        """
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "data.bin"
            path.write_bytes(b"\x01" * 3000)
            body = MultipartBody(
                {"title": "Größe", "raw": b"abc", "file": Part.file(path)}, boundary="b"
            )

            async def collect() -> bytes:
                return b"".join([chunk async for chunk in body.achunks()])

            self.assertEqual(asyncio.run(collect()), body.as_bytes())

    def test_parts_are_exposed_as_parts(self) -> None:
        """
        Test the ``parts`` property: name and part in sending order,
        plain values wrapped.
        """
        given = Part(b"x", filename="a.bin")
        body = MultipartBody([("title", "x"), ("n", 3), ("file", given)])
        names = [name for name, _ in body.parts]
        self.assertEqual(names, ["title", "n", "file"])
        self.assertTrue(all(isinstance(part, Part) for _, part in body.parts))
        self.assertEqual(body.parts[1][1].content, "3")
        self.assertIs(body.parts[2][1], given)

    def test_is_a_body_producer(self) -> None:
        """
        Test that the body satisfies the protocol and travels on a
        request like any other producer.
        """
        body = MultipartBody({"a": "1"}, boundary="b")
        self.assertIsInstance(body, BodyProducer)
        request = Request(
            "https://api.example.com/upload",
            "POST",
            headers={"Content-Type": body.content_type},
            body=body,
        )
        self.assertIs(request.body_producer(), body)
        self.assertEqual(request.body_bytes(), body.as_bytes())

    def test_close_closes_the_parts_that_hold_something(self) -> None:
        """
        Test ``close()``: passed on to producers that have one, harmless
        for everything else.
        """
        closed: list[str] = []

        class Holding(IterableBody):
            def close(self) -> None:
                closed.append("closed")
                super().close()

        body = MultipartBody({"a": "text", "b": b"bytes", "c": Holding([b"x"])})
        body.close()
        self.assertEqual(closed, ["closed"])

    def test_the_content_stays_out_of_the_repr(self) -> None:
        """
        Test the repr: the field names only.
        """
        body = MultipartBody([("title", "secret"), ("file", Part(b"secret", filename="a"))])
        self.assertEqual(repr(body), "MultipartBody(['title', 'file'])")

    def test_what_is_not_a_form_is_refused(self) -> None:
        """
        Test the inputs that are neither a mapping nor pairs, names
        that are not strings and values a field cannot hold.
        """
        for bad_fields in ("a=1", b"a=1", 5, None):
            with self.subTest(fields=bad_fields):
                with self.assertRaisesRegex(TypeError, "must be a mapping or an iterable"):
                    MultipartBody(cast("Any", bad_fields))
        for bad_item in ("ab", b"ab", ("a",), ("a", "b", "c"), ["a", "b"]):
            with self.subTest(item=bad_item):
                with self.assertRaisesRegex(TypeError, r"expected \(name, value\) pairs"):
                    MultipartBody(cast("Any", [bad_item]))
        with self.assertRaisesRegex(TypeError, "a field name must be a str"):
            MultipartBody(cast("Any", [(1, "x")]))
        for bad_value in (None, {"a": 1}, bytearray(b"x"), object()):
            with self.subTest(value=bad_value):
                with self.assertRaisesRegex(TypeError, "a field value must be"):
                    MultipartBody({"a": cast("Any", bad_value)})
        with self.assertRaisesRegex(TypeError, "a field value must be"):
            MultipartBody({"a": ["fine", cast("Any", None)]})
