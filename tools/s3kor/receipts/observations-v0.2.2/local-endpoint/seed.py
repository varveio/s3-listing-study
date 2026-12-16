import hashlib

import boto3

s3 = boto3.client(
    "s3",
    endpoint_url="http://127.0.0.1:5055",
    region_name="us-east-1",
    aws_access_key_id="testing",
    aws_secret_access_key="testing",
)
B = "s3kor-obs"
s3.create_bucket(Bucket=B)
keys = (
    [f"p/{i:05d}.txt" for i in range(2400)]
    + [f"p/with space {i:03d}" for i in range(50)]
    + [f"p/ünï-{i:03d}" for i in range(50)]
    + [f"other/{i}" for i in range(7)]
)
for k in keys:
    s3.put_object(Bucket=B, Key=k, Body=b"x")
under = sorted(k for k in keys if k.startswith("p/"))
print(len(keys), len(under), hashlib.sha256(("\n".join(under) + "\n").encode()).hexdigest())
