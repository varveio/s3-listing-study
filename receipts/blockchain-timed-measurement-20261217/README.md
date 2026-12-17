# Campaign receipt drafts: the timed blockchain stage's measurement block 1

- Suite: `timed-blockchain-2026-12`
- Groups: one per launch (`b1-swath`, `b1-datachain`); 2 groups, 2 attempts

Each group was exported by `python -m benchmark.receipt` and its grading extract by
`receipts/fourcast-go-screen-20261216/grading_extract.py`, both at harness revision `ebdf64b62a901a5b062c4e3488da8488bf8a7200`, from the
operator's copies of each `result.json`. The block's two groups are bundled: `block-1/receipt.json` holds each
group's receipt, in launch order, and `block-1/grading.json` each group's grading extract, unchanged. The only
change to a receipt is the public projection: the study estate's identifiers in `attempts[].request` were replaced
by the placeholders the first rung's receipt uses
([`../fourcast-go-screen-20261216/README.md`](../fourcast-go-screen-20261216/README.md#public-projection));
nothing else changed. Toolbox `<study-registry>/benchmark-toolbox@sha256:2ad1bf8e43f8db31f3df1870624a011cb6383fe926a538aaedef0cd3ad056d3e` (in each frozen request).

> Draft only: this is a factual export of recorded state and bound evidence. It does not promote a claim or turn diagnostics into measurements.

## [`block-1/`](block-1/receipt.json)

Block 1 (seed 2026121701), measurement plan.

| attempt | tool | mode | purpose | provider | evidence | subject exit | worker exit | rows | wall s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| swath.0e3c76073a6c.s1 | swath | list-tsv | measurement | SUCCEEDED | BOUND | 0 | 0 | 143008674 | 248.884097 |
| datachain.0b8ab8d7ebf6.s1 | datachain | list-storage-tsv | measurement | SUCCEEDED | BOUND | 0 | 0 | 143008665 | 648.144011 |

| group | `receipt.json` entry as generated (sha256) | as committed | `grading.json` entry |
| --- | --- | --- | --- |
| `b1-swath` | `2cb448d96dc46ad912885fe86f933e509684af2afd8797741685c52558c80c96` | `e0b8c7d21f5936230fc2d52029c9c124fe0a08f062df6e59424216716858582a` | `de288a2ae9f4caec3465a9b0b67a25b7ece158c35ee17c60a7be59cedb7c43bd` |
| `b1-datachain` | `5b640088a72ca8b6e22cdd145a025118a8c700fb4f91a8fab8605dc9bfbca49e` | `57e487da9bcea542c18d5959fe2e68b9ec7dadd532c45ac32333b55267c65d21` | `f3b426354af48e3d176ff85d6874f475d58331355ac054cef4b12a66b5ff50c4` |

The bundles as committed:

| file | sha256 |
| --- | --- |
| [`block-1/receipt.json`](block-1/receipt.json) | `dee3dcbe90769b7d0f43f698e8986785442118b640efa9b0be08916bdc4bfe2f` |
| [`block-1/grading.json`](block-1/grading.json) | `d81c9d57500afcd0f81e00bea0b910f36c52b4d6e531140b5811f500ae303b90` |

[`cpu-seconds.json`](cpu-seconds.json) holds each attempt's subject CPU seconds (user plus system), copied unchanged
from its `result.json` and bound to its `result_sha256`. What the stage reads from these files is in
[`RECORD.md`](RECORD.md).
