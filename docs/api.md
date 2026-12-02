# API reference

The public constants and classes are importable from the package root:

```python
from action0.req import Header, Headers, Method, Request, Response, Status
from action0.req import BodyProducer, BytesBody, FileBody, IterableBody, AsyncIterableBody
from action0.req import SpooledBody, save_body, asave_body
from action0.req import BodyTypes, HeaderTypes, HeaderValue  # the type aliases
```

## Headers and Header

```{eval-rst}
.. automodule:: action0.req.headers
   :members:
   :undoc-members:
   :special-members: __eq__, __getitem__, __setitem__, __delitem__, __iter__, __len__, __contains__, __repr__
```

## Request and Method

```{eval-rst}
.. automodule:: action0.req.request
   :members:
   :undoc-members:
   :special-members: __eq__, __repr__
```

## Response

```{eval-rst}
.. automodule:: action0.req.response
   :members:
   :undoc-members:
   :special-members: __eq__, __repr__
```

## Body producers

```{eval-rst}
.. automodule:: action0.req.body
   :members:
   :undoc-members:
```

## Multipart bodies

```{eval-rst}
.. automodule:: action0.req.multipart
   :members:
```

## Status

```{eval-rst}
.. automodule:: action0.req.status
   :members:
   :undoc-members:
```
