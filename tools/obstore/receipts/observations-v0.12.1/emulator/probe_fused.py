"""What obstore's list stream does when it is iterated again after raising.

Usage (inside the image, by its virtual environment's interpreter):

    python -I probe_fused.py ENDPOINT BUCKET PREFIX

Lists PREFIX unsigned through the endpoint, iterating chunk by chunk; when an
iteration raises, records the exception and iterates once more, recording
whether that second step raised, returned rows, or ended the stream. Prints one
JSON document. Not the launcher: the launcher never iterates after an error.
"""

import json
import sys

import obstore
from obstore.store import S3Store

endpoint, bucket, prefix = sys.argv[1:4]
store = S3Store(
    bucket,
    region="us-east-1",
    skip_signature=True,
    virtual_hosted_style_request=False,
    endpoint=endpoint,
    client_options={"allow_http": True},
)
stream = obstore.list(store, prefix, chunk_size=50)
rows = 0
result: dict[str, object] = {}
while True:
    try:
        chunk = next(stream)
    except StopIteration:
        result["first_outcome"] = "StopIteration"
        break
    except Exception as exc:
        result["first_outcome"] = f"{type(exc).__module__}.{type(exc).__qualname__}"
        result["first_message"] = str(exc)
        result["rows_before_error"] = rows
        try:
            again = next(stream)
        except StopIteration:
            result["after_error"] = "StopIteration"
        except Exception as second:
            result["after_error"] = f"{type(second).__module__}.{type(second).__qualname__}"
        else:
            result["after_error"] = f"returned {len(again)} rows"
        break
    rows += len(chunk)
result["rows_total"] = rows
print(json.dumps(result))
