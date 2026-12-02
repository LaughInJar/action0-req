"""
``multipart/form-data`` request bodies (:rfc:`7578`) — what an HTML form
with a file input sends, and what most upload endpoints expect:
:py:class:`MultipartBody`, a :py:class:`~action0.req.body.BodyProducer`
that encodes fields and files, and :py:class:`Part` for a field that is
more than its content.
"""

import mimetypes
import os
import re
import secrets
from typing import Any
from typing import AsyncIterator
from typing import Iterable
from typing import Iterator
from typing import Mapping
from typing import Union

from .body import BodyProducer
from .body import FileBody
from .body import _achunks
from .body import _producer
from .headers import Header
from .headers import Headers
from .headers import HeaderTypes
from .headers import HeaderValue
from .headers import _coerce_value
from .headers import _fold

PartContent = Union[str, bytes, BodyProducer]
"""What a part can hold: text (sent as UTF-8), bytes, or a producer that
is streamed — a :py:class:`~action0.req.body.FileBody`, say."""

FieldValue = Union[HeaderValue, bytes, BodyProducer, "Part"]
"""One value of a form field: text or a number (bools become "true" /
"false", like in headers and parameters), bytes, a producer, or a
:py:class:`Part` when the value comes with a filename, a content type or
headers of its own."""

MultipartTypes = Union[Mapping[str, Any], Iterable[tuple[str, Any]]]
"""Everything that can initialize a :py:class:`MultipartBody`: a mapping
or an iterable of name/value pairs, where a value is a
:py:data:`FieldValue` or a list or tuple of them (one part each, all
with the field's name).

The values are typed loosely on purpose: a type checker infers the
values of ``{"title": "x", "file": Part(...)}`` as plain ``object``,
and a precise type here would turn that everyday call into a type
error. What a value may be is checked when the body is built."""

# what a boundary may consist of (RFC 2046, section 5.1.1): up to 70 of
# these characters, the last one not a space
_BOUNDARY = re.compile(r"[0-9A-Za-z'()+_,\-./:=? ]{0,69}[0-9A-Za-z'()+_,\-./:=?]")

# a boundary of only these characters can be written into the
# Content-Type without quotes
_TOKEN = re.compile(r"[0-9A-Za-z'+_\-.]+")

# the part headers the body writes itself
_OWN_HEADERS = frozenset({"content-disposition", "content-type"})


def _quoted(text: str) -> str:
    """
    A field name or a filename the way it is written between the quotes
    of a ``Content-Disposition`` header: the three characters that would
    end the value or the line are percent-encoded, everything else —
    non-ASCII text included — is sent as it is (in UTF-8). That is what
    browsers do and :rfc:`7578` settled on; the ``filename*`` form of
    other headers is not to be used here.

    :param text: the name
    :return: the name, safe between double quotes
    """
    return text.replace('"', "%22").replace("\r", "%0D").replace("\n", "%0A")


class Part:
    """
    The value of a form field that is more than its content: a file
    with its name and type, or a field with headers of its own. Plain
    values — a text, a number, bytes — need no ``Part``.

    Example::

        >>> part = Part(b"%PDF-1.7 ...", filename="report.pdf")
        >>> part.filename, part.content_type
        ('report.pdf', 'application/pdf')
        >>> part
        Part(filename='report.pdf', content_type='application/pdf')
    """

    def __init__(
        self,
        content: PartContent,
        *,
        filename: Union[str, None] = None,
        content_type: Union[str, None] = None,
        headers: Union[HeaderTypes, None] = None,
    ) -> None:
        """
        :param content: the content of the part: text (sent as UTF-8),
                        bytes, or a producer, whose chunks are streamed
        :param filename: the filename to announce; it is what makes a
                         part a "file" for the receiving side
        :param content_type: the media type of the content. ``None``
                             leaves it out for a part without a
                             filename (which the recipient then takes
                             for text) and guesses it from the filename
                             otherwise (``application/octet-stream`` if
                             the ending says nothing)
        :param headers: further header lines for this part — rarely
                        needed
        :raises TypeError: if the content is none of the above
        :raises ValueError: if the headers name ``Content-Disposition``
                            or ``Content-Type``, which the body writes
                            itself (use ``content_type``); if a header
                            or the content type would break out of its
                            line
        """
        if isinstance(content, (bytearray, memoryview)) or not (
            isinstance(content, (str, bytes)) or isinstance(content, BodyProducer)
        ):
            raise TypeError(
                "the content of a part must be a str, bytes or a BodyProducer,"
                f" got {type(content).__name__}"
            )
        self.content = content
        """The content: a ``str``, ``bytes`` or a producer."""
        self.filename = filename
        """The announced filename, ``None`` for a plain field."""
        extra = Headers(headers)
        for name in extra:
            if _fold(name) in _OWN_HEADERS:
                raise ValueError(
                    f"the header {name} of a part is written by the body: use the"
                    " content_type argument (the Content-Disposition follows from the"
                    " field name and the filename)"
                )
        if content_type is None and filename is not None:
            content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        if content_type is not None:
            # through Headers: refuses what would start a new line
            Headers().add(Header.CONTENT_TYPE, content_type)
        self.content_type = content_type
        """The media type of the content; ``None`` if the part announces
        none."""
        self.headers = extra
        """The part's further header lines."""

    @classmethod
    def file(
        cls,
        path: Union[str, "os.PathLike[str]"],
        *,
        filename: Union[str, None] = None,
        content_type: Union[str, None] = None,
    ) -> "Part":
        """
        A part for a file on disk. The file is streamed when the body is
        sent — and opened anew for every read, so such a body can be
        sent again.

        Example::

            >>> Part.file("/var/reports/2026 Q3.pdf")
            Part(filename='2026 Q3.pdf', content_type='application/pdf')

        :param path: the path of the file
        :param filename: the filename to announce; ``None`` uses the
                         last component of the path
        :param content_type: the media type; ``None`` guesses it from
                             the filename
        :return: the part
        """
        if filename is None:
            filename = os.path.basename(os.fspath(path))
        return cls(FileBody(path), filename=filename, content_type=content_type)

    def __repr__(self) -> str:
        """
        :return: the part with its filename and content type — never
                 its content
        """
        shown = []
        if self.filename is not None:
            shown.append(f"filename={self.filename!r}")
        if self.content_type is not None:
            shown.append(f"content_type={self.content_type!r}")
        return f"{self.__class__.__name__}({', '.join(shown)})"


def _part(value: object) -> Part:
    """
    :param value: one value of a field
    :return: the value as a part
    :raises TypeError: if it is not something a field can hold
    """
    if isinstance(value, Part):
        return value
    if isinstance(value, (bool, int, float)):
        return Part(_coerce_value(value))
    if isinstance(value, (str, bytes)) or (
        isinstance(value, BodyProducer) and not isinstance(value, (bytearray, memoryview))
    ):
        return Part(value)
    raise TypeError(
        "a field value must be a str, a number, bytes, a BodyProducer or a Part"
        f" (or a list of them), got {type(value).__name__}"
    )


class MultipartBody:
    r"""
    A ``multipart/form-data`` body: form fields and files, each a part
    of its own. A :py:class:`~action0.req.body.BodyProducer` — the parts
    are encoded as the body is read, and a producer inside a part (a
    file) is streamed, never loaded as a whole.

    Example::

        >>> body = MultipartBody(
        ...     {"title": "Quarterly report", "tag": ["finance", 2026]},
        ...     boundary="frontier",
        ... )
        >>> body.content_type
        'multipart/form-data; boundary=frontier'
        >>> print(body.as_bytes().decode().replace("\r\n", "\n"), end="")
        --frontier
        Content-Disposition: form-data; name="title"
        <BLANKLINE>
        Quarterly report
        --frontier
        Content-Disposition: form-data; name="tag"
        <BLANKLINE>
        finance
        --frontier
        Content-Disposition: form-data; name="tag"
        <BLANKLINE>
        2026
        --frontier--

    A file is a :py:class:`Part`; the request needs the body's
    :py:attr:`content_type`, which names the boundary::

        >>> from action0.req import Request
        >>> body = MultipartBody(
        ...     [("title", "Quarterly report"), ("file", Part(b"%PDF-1.7", filename="q3.pdf"))]
        ... )
        >>> request = Request(
        ...     "https://api.example.com/documents",
        ...     "POST",
        ...     headers={"Content-Type": body.content_type},
        ...     body=body,
        ... )
        >>> body.content_length() == len(body.as_bytes())
        True

    The boundary is 32 random hex digits unless one is given. The
    content of the parts is not searched for it — which could not be
    done for a stream — so a boundary of your own must be one that does
    not occur in the content.

    Whether the body can be read more than once depends on its parts:
    text, bytes and files given by their path can, a part that streams
    from a generator cannot.
    """

    def __init__(self, fields: MultipartTypes, *, boundary: Union[str, None] = None) -> None:
        """
        :param fields: the fields, as a mapping or as an iterable of
                       name/value pairs. A value is text or a number,
                       bytes, a producer or a :py:class:`Part` — or a
                       list or tuple of those, for a field that occurs
                       several times. The order is kept.
        :param boundary: the line that separates the parts; ``None``
                         makes a random one
        :raises TypeError: if a name is not a string, a value nothing a
                           field can hold, or an item of an iterable not
                           a name/value pair
        :raises ValueError: if the boundary is not one (:rfc:`2046`: 1
                            to 70 characters from a limited set, not
                            ending with a space)
        """
        if boundary is None:
            boundary = secrets.token_hex(16)
        elif not isinstance(boundary, str) or _BOUNDARY.fullmatch(boundary) is None:
            raise ValueError(
                f"not a multipart boundary: {boundary!r} (1 to 70 characters out of"
                " letters, digits and '()+_,-./:=? — and no space at the end)"
            )
        self.boundary = boundary
        """The line separating the parts (without its leading dashes)."""

        items: Iterable[tuple[Any, Any]]
        if isinstance(fields, Mapping):
            items = fields.items()
        elif isinstance(fields, (str, bytes)) or not isinstance(fields, Iterable):
            raise TypeError(
                "the fields must be a mapping or an iterable of (name, value) pairs,"
                f" got {type(fields).__name__}"
            )
        else:
            items = fields

        parts: list[tuple[str, Part]] = []
        for item in items:
            if isinstance(item, (str, bytes)) or not isinstance(item, tuple) or len(item) != 2:
                raise TypeError(
                    f"expected (name, value) pairs as the fields, got {type(item).__name__}"
                )
            name, value_s = item
            if not isinstance(name, str):
                raise TypeError(f"a field name must be a str, got {type(name).__name__}")
            values = value_s if isinstance(value_s, (list, tuple)) else (value_s,)
            parts.extend((name, _part(value)) for value in values)
        self._parts = tuple(parts)
        # the head of every part — everything before its content — is
        # fixed: encoded once, which also gives the length for free
        self._heads = tuple(self._head(name, part) for name, part in self._parts)
        self._closing = f"--{boundary}--\r\n".encode("ascii")

    def _head(self, name: str, part: Part) -> bytes:
        """
        :param name: the field name
        :param part: the part
        :return: the boundary line and the header lines of the part, up
                 to and including the blank line before its content
        """
        disposition = f'form-data; name="{_quoted(name)}"'
        if part.filename is not None:
            disposition += f'; filename="{_quoted(part.filename)}"'
        lines = [f"--{self.boundary}", f"Content-Disposition: {disposition}"]
        if part.content_type is not None:
            lines.append(f"Content-Type: {part.content_type}")
        lines.extend(f"{header}: {value}" for header, value in part.headers.as_lines())
        return ("\r\n".join(lines) + "\r\n\r\n").encode("utf-8")

    @property
    def content_type(self) -> str:
        """The ``Content-Type`` a request with this body needs: the
        media type with the boundary as its parameter."""
        boundary = self.boundary
        if _TOKEN.fullmatch(boundary) is None:
            boundary = f'"{boundary}"'
        return f"multipart/form-data; boundary={boundary}"

    @property
    def parts(self) -> tuple[tuple[str, Part], ...]:
        """The parts in the order they are sent, each with its field
        name. Every value is a :py:class:`Part` here, also those given
        as plain values."""
        return self._parts

    def content_length(self) -> Union[int, None]:
        """
        :return: the number of bytes of the encoded body; ``None`` if a
                 part streams from a source that does not know its
                 length (the body is then sent chunked)
        """
        total = len(self._closing)
        for head, (_, part) in zip(self._heads, self._parts):
            content = part.content
            if isinstance(content, str):
                length: Union[int, None] = len(content.encode("utf-8"))
            elif isinstance(content, bytes):
                length = len(content)
            else:
                length = content.content_length()
            if length is None:
                return None
            total += len(head) + length + 2
        return total

    def chunks(self) -> Iterator[bytes]:
        """
        :return: the encoded body as an iterator of byte chunks; the
                 content of a producer part is passed on chunk by chunk
        """
        for head, (_, part) in zip(self._heads, self._parts):
            yield head
            content = part.content
            if isinstance(content, str):
                yield content.encode("utf-8")
            elif isinstance(content, bytes):
                yield content
            else:
                yield from _producer(content).chunks()
            yield b"\r\n"
        yield self._closing

    async def achunks(self) -> AsyncIterator[bytes]:
        """
        :return: the encoded body as an asynchronous iterator of byte
                 chunks; a producer part is read through its own
                 ``achunks()``, so a file does not block the event loop
        """
        for head, (_, part) in zip(self._heads, self._parts):
            yield head
            content = part.content
            if isinstance(content, str):
                yield content.encode("utf-8")
            else:
                async for chunk in _achunks(content):
                    yield chunk
            yield b"\r\n"
        yield self._closing

    def as_bytes(self) -> bytes:
        """
        :return: the whole encoded body
        """
        return b"".join(self.chunks())

    def close(self) -> None:
        """
        Close the producers among the parts that hold something to close
        (an open file).
        """
        for _, part in self._parts:
            close = getattr(part.content, "close", None)
            if callable(close):
                close()

    def __repr__(self) -> str:
        """
        :return: the body with its field names — never the content
        """
        names = ", ".join(repr(name) for name, _ in self._parts)
        return f"{self.__class__.__name__}([{names}])"
