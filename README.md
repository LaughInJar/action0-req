# Action0-Req

[![CI](https://github.com/LaughInJar/action0-req/actions/workflows/ci.yml/badge.svg)](https://github.com/LaughInJar/action0-req/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/action0-req)](https://pypi.org/project/action0-req/)

Typed Python representations of HTTP requests and responses with
convenient creation, duplication and manipulation. The companion of
[action0-url](https://github.com/LaughInJar/action0-url), which provides
the URL representation.

Requires Python 3.11 or newer.

Full documentation including the API reference:
<https://laughinjar.github.io/action0-req/>

**Status:** the core API is complete — the header name, status code and
method constants, the `Headers` mapping, `Request` and `Response`, and
sync/async body streaming via `BodyProducer` (`BytesBody`, `FileBody`,
`IterableBody`, `AsyncIterableBody`, `SpooledBody`). Changes per release
are listed in the [changelog](https://laughinjar.github.io/action0-req/changelog.html).


## Installation

```shell
pip install action0-req  # or uv add action0-req
```

## Usage

`Header`, `Status` and `Method` are `StrEnum`/`IntEnum` constants for the
IANA-registered header field names and status codes and for the request
methods of RFC 9110 (plus `PATCH` and `QUERY`) — every member *is* its
string or integer value:

```python
from action0.req import Header, Method, Status

print(Header.CONTENT_TYPE)  # Content-Type
print(Method.POST)  # POST
print(Status.NOT_FOUND)  # 404
print(Status.NOT_FOUND.phrase)  # Not Found
print(Status.NOT_FOUND.is_client_error)  # True
```

`Headers` is an ordered, case-insensitive, multi-value aware mapping of
header fields that preserves the representation (order and casing)
exactly:

```python
from action0.req import Headers

headers = Headers({"Content-Type": "text/html"})
headers.add("Set-Cookie", "a=1")
headers.add("set-cookie", "b=2")
print(headers["CONTENT-TYPE"])  # text/html
print(headers.get_all("Set-Cookie"))  # ['a=1', 'b=2']
print(headers.as_str(separator="\n"))  # "\r\n" by default
# Content-Type: text/html
# Set-Cookie: a=1
# set-cookie: b=2

# repr()/str() redact secrets, only as_str() renders them
print(Headers({"Authorization": "Bearer tok"}))  # Headers(Authorization: ***)
```

A name or value containing a line break is refused with a `ValueError`,
so a value from user input cannot smuggle in a header of its own — and
so is a name that is empty or contains whitespace or a colon. Names are
matched by their ASCII letters only, as on the wire: a lookalike such as
`Hoſt` is not the `Host` header.

`Request` combines a method, a `Url` (from action0-url), `Headers`, a
`meta` dict for application metadata (never on the wire) and a body
(`bytes`, `str` or a streaming `BodyProducer` — retrievable in any of
the three forms, synchronously or with `abody_bytes()` / `abody_str()`):

```python
from action0.req import Request

req = Request("https://api.example.com/items", query={"page": 2})
req.headers["Accept"] = "application/json"
print(req.as_str(separator="\n"))  # "\r\n" by default
# GET /items?page=2 HTTP/1.1
# Host: api.example.com
# Accept: application/json

post = req.copy(method="POST", body='{"a": 1}')
print(post.body_bytes())  # b'{"a": 1}'
print(post)  # Request(POST https://api.example.com/items?page=2)

# the URL is kept as it is written, up to the request line
signed = Request("https://api.example.com/a%2Fb?sig=x%2By&flag")
print(signed.as_str(separator="\n"))
# GET /a%2Fb?sig=x%2By&flag HTTP/1.1
# Host: api.example.com
print(signed)  # repr() redacts secret query parameters and the password
# Request(GET https://api.example.com/a%2Fb?sig=***&flag)

# the target forms a URL cannot express are set explicitly
print(Request("https://example.com", "OPTIONS", target="*").as_str(separator="\n"))
# OPTIONS * HTTP/1.1
# Host: example.com

# and from_str() parses what as_str() renders
parsed = Request.from_str("GET /items?page=2 HTTP/1.1\nHost: api.example.com", scheme="https")
print(parsed.url)  # https://api.example.com/items?page=2

# a string or a mapping assigned to url/headers is converted
parsed.headers = {"accept": "application/json"}
print(parsed.headers["Accept"])  # application/json
```

A method, target or HTTP version that would not stay one word of the
request line, and a `Host` header that is more than a host and a port,
are refused with a `ValueError`.

`Response` mirrors it for the server side — status (with reason phrase
fallback and category properties), headers, body:

```python
from action0.req import Response, Status

resp = Response(Status.NOT_FOUND, headers={"Content-Type": "text/plain"}, body="not here")
print(resp.phrase, resp.is_client_error)  # Not Found True
print(resp.as_str(separator="\n"))  # "\r\n" by default
# HTTP/1.1 404 Not Found
# Content-Type: text/plain
print(Response.from_str("HTTP/1.1 204 No Content\nETag: abc").headers["ETag"])  # abc
```

A response body can also be read as a seekable file object and copied
into a file, and a response releases what its body holds (a connection,
a temporary file) when closed. A streamed body can be read once — a
second read raises instead of coming back empty —, and `body_file()`
(`abody_file()` in asynchronous code) is what keeps it readable:

```python
import gzip

from action0.req import IterableBody, Response

compressed = gzip.compress(b"a large report")
with Response(200, body=IterableBody([compressed[:8], compressed[8:]])) as resp:
    # a streamed body is spooled: in memory up to 1 MiB, in a temporary file beyond
    print(gzip.GzipFile(fileobj=resp.body_file()).read())  # b'a large report'
    written = resp.save_body("report.gz")  # a path or an open binary file
    print(written == len(compressed))  # True
    print(resp.body_bytes() == compressed)  # True
```

A form with files is a `MultipartBody`; a file part is streamed from
disk when the body is sent:

```python
from action0.req import MultipartBody, Part, Request

body = MultipartBody({"title": "Quarterly report", "file": Part.file("reports/2026-q3.pdf")})
request = Request(
    "https://api.example.com/documents",
    "POST",
    headers={"Content-Type": body.content_type},  # multipart/form-data; boundary=...
    body=body,
)
```

## Development

The project is managed with [uv](https://docs.astral.sh/uv/); `uv run`
creates and syncs the virtual environment automatically:

```shell
uv run pytest        # run the tests (incl. the docstring examples as doctests)
uv run ruff check    # lint
uv run ruff format   # format
uv run mypy          # type-check (also: uv run pyright, uv run ty check)

# build the docs (Sphinx; deployed to GitHub Pages on push to main)
uv run --group docs sphinx-build -W --keep-going -b html docs docs/_build/html
```

### Releasing

The version lives only in `src/action0/req/__init__.py` (`__version__`).
To release: bump it, merge to `main`, then tag the release commit and push
the tag — the release workflow re-runs all checks, verifies the tag
matches `__version__`, builds sdist + wheel and publishes to PyPI via
trusted publishing:

```shell
git tag vX.Y.Z
git push origin vX.Y.Z
```

## AI-assisted development

In the spirit of transparency: most of this project's code, tests and
documentation are written by [Claude Code](https://claude.com/claude-code),
Anthropic's coding agent — under human direction and review. The designs
are specified, discussed and iterated by a human, and every change is
reviewed before it lands in `main` or in a release. AI-authored commits
carry a `Co-Authored-By: Claude ...` trailer.

## About action0

This is just the namespace I like to use for my personal projects.
I quite like namespaces.
