# Campaign receipt drafts: the timed NARA stage's measurement blocks and default-width addendum

- Suite: `timed-nara-2026-12`
- Groups: one per launch (`b<block>-<tool>` for a measurement, `dw<n>-swath` and `dwc-swath` for the addendum); 22 groups, 22 attempts

Each group was exported by `python -m benchmark.receipt` and its grading extract by
`receipts/fourcast-go-screen-20261216/grading_extract.py`, both at harness revision `32f129b6a631a860083e33174a3c591611ccb692`, from the
operator's copies of each `result.json`. Because every launch is its own group, the groups of each block are
bundled: `<dir>/receipt.json` holds each group's receipt, in launch order, and `<dir>/grading.json` each group's
grading extract, unchanged. The only change to a receipt is the public projection: the study estate's identifiers
in `attempts[].request` were replaced by the placeholders the first rung's receipt uses
([`../fourcast-go-screen-20261216/README.md`](../fourcast-go-screen-20261216/README.md#public-projection));
nothing else changed. Toolbox `<study-registry>/benchmark-toolbox@sha256:ce58b56efbe153aea916f2d224df20580bfd89f12cb8247e412103f9e443f192` (in each frozen request).

> Draft only: this is a factual export of recorded state and bound evidence. It does not promote a claim or turn diagnostics into measurements.

## [`block-1/`](block-1/receipt.json)

Block 1 (seed 2026121701), measurement plan.

| attempt | tool | mode | purpose | provider | evidence | subject exit | worker exit | rows | wall s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| swath.af9f61eb2eda.s1 | swath | list-tsv | measurement | SUCCEEDED | BOUND | 0 | 0 | 13540310 | 77.995246 |
| daft.2517619b61a1.s1 | daft | glob-jsonl | measurement | SUCCEEDED | BOUND | 0 | 0 | 13540306 | 614.017506 |
| s7cmd.7c090b86e151.s1 | s7cmd | recursive-tsv-nosort | measurement | SUCCEEDED | BOUND | 0 | 0 | 13540310 | 346.528302 |
| s3p.99961d31e0a9.s1 | s3p | ls-raw | measurement | SUCCEEDED | BOUND | 0 | 0 | 13540310 | 276.224969 |
| ps3.57d25bb903a3.s1 | ps3 | list | measurement | SUCCEEDED | BOUND | 0 | 0 | 13540310 | 636.692821 |
| datachain.49c913ada219.s1 | datachain | list-storage-tsv | measurement | SUCCEEDED | BOUND | 0 | 0 | 13540306 | 60.439438 |

| group | `receipt.json` entry as generated (sha256) | as committed | `grading.json` entry |
| --- | --- | --- | --- |
| `b1-swath` | `c40b9e715a567046b6b1c0d589516ef6854d05c56b15fcf133c807871b96f09b` | `ad4d9f8eff1dc8d42173cca3edb5392126bd72d308b5cbd91126bf07ef2da862` | `6f232b9ec8e34eb11dd922df0b48cfd11144b646b6750184d10bb5bb4e3e3d87` |
| `b1-daft` | `8a1964b399e075482783ee78cd6e974dbf99e087daded245ee2b26ac677bded5` | `236c92e9ce2c530b6aa13daff0579e2f98ad3fee2a6926ed379a0bc0dc4069cf` | `ca3fdd5b2dff215fcd6b319c465938db99af3fd9ed77f144149ea51a96650559` |
| `b1-s7cmd` | `5f5aabc511c832fd708987bd5b4bb555dde8186e4da5a15176459ce451a30ba6` | `cb04c27cee3600b946beb6345d505a52770bac68b418809d9655796418def1ec` | `c2e2b7cb8b16ba43ded5724736fa2c6ac4d87b845ab759fabf447f264342d532` |
| `b1-s3p` | `b327c3167b0da6327a9d8deb9c8886520ff1ed09def08923d36635d30686d29c` | `1f259f14e4024a02fe3050a3c1fe7c49a4c599c8480eb01412a29f01683ba875` | `be07a27cb4d05a5b935c9cd33123ab6cd728a783291da0e9967f3547dd5f8561` |
| `b1-ps3` | `69e87ddfdd5ec0894dcbd04fff3eca56328e98b5f4872fcd6c1e37daa29dbf8a` | `ffc7f229ac8900d559bc1dc79e9d5cf29fcf734a0d7aa0e2ab2d1cd6fd081df0` | `596e96048031f75630cecc9c39abcf1c9d11372b408972a917ab573643dd095a` |
| `b1-datachain` | `5730b61da38846dcac5276e84a56cff4690fe259ca1c3cb7f28b538e6a73abaf` | `d09fbeff5f1436859dff884fe91d69f2658c975923a4f2f09c748f14c0a5ddff` | `d022d23d8b438338eba3297dd0730ea0dda3cd0a1d9388a649f43c9b4b18514d` |

The bundles as committed:

| file | sha256 |
| --- | --- |
| [`block-1/receipt.json`](block-1/receipt.json) | `ad3f7f7b25437a0eee80da9961869c54dd56eee70265b7534762fb6462e9f650` |
| [`block-1/grading.json`](block-1/grading.json) | `02abe9b884579db097cc07c069f687f13d8e29365651522d0215319308d3c6bf` |

## [`block-2/`](block-2/receipt.json)

Block 2 (seed 2026121702), measurement plan, `--repeat`.

| attempt | tool | mode | purpose | provider | evidence | subject exit | worker exit | rows | wall s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| s7cmd.7c090b86e151.s2 | s7cmd | recursive-tsv-nosort | measurement | SUCCEEDED | BOUND | 0 | 0 | 13540310 | 346.557291 |
| ps3.57d25bb903a3.s2 | ps3 | list | measurement | SUCCEEDED | BOUND | 0 | 0 | 13540310 | 590.852201 |
| datachain.49c913ada219.s2 | datachain | list-storage-tsv | measurement | SUCCEEDED | BOUND | 0 | 0 | 13540306 | 54.831798 |
| swath.af9f61eb2eda.s2 | swath | list-tsv | measurement | SUCCEEDED | BOUND | 0 | 0 | 13540310 | 78.3329 |
| s3p.99961d31e0a9.s2 | s3p | ls-raw | measurement | SUCCEEDED | BOUND | 0 | 0 | 13540310 | 311.838564 |
| daft.2517619b61a1.s2 | daft | glob-jsonl | measurement | SUCCEEDED | BOUND | 0 | 0 | 13540306 | 612.222056 |

| group | `receipt.json` entry as generated (sha256) | as committed | `grading.json` entry |
| --- | --- | --- | --- |
| `b2-s7cmd` | `f2a58d0c53bdac616d8ef4bbed620e85bada4cf14ed27abc4261c50a4ddb4347` | `65fd2cf090b1972fdd38e2825b89d68edd3159fb174a50b2fb5249f8e1f2650f` | `83e9ebf949a4dbebb222e48925fe26e5d2ca64eea668e318b18d0e176199d1bd` |
| `b2-ps3` | `1e90940485423d5f8031232565d0b2f8c8f866df59e0f1652fcc0e4c94f729ef` | `c0a14513aad3387cf4422fd3628f5f5b48226f9de346ab4aebf306d8c4bb98bc` | `6a9b033a0892ccd5d37f3ed06e698244a16df629848cb41001a0dc9ac7340377` |
| `b2-datachain` | `0e72b05b3369939846920f88c76fbdce96230cb012b20c9fcfc145e57a221b08` | `95f16bdb08115eacf52fca4d311f464dee1c70993d534c5b5242c0a668624fc3` | `acabf659a2aba720e07dbc877c273bbf4a93622d59a70b69d6b189c7b6daade1` |
| `b2-swath` | `ed16f72d7e6170ad5cc375c1736b083522fb2222788e350de5b57c4fd1f0788d` | `1d2d353dd34270dd84366467df91aa2df867d7545b8976254e7c08a620dc1515` | `aac0850b80489a3f88dd5ed9e2b539f7e067d8df4a7570c6afc608a4d74e9373` |
| `b2-s3p` | `faef9c50323bc1131d2244fa578c8a857af8612a21347c672e2ab1af0ef5cb4c` | `d4c34b62fabf395028f9fbeb437a578c63965e09bd211aa7fef36399cec5bc66` | `a9e99cdc2b889354eb6e87003d55548f64147045ce934c683a724c7713cc4618` |
| `b2-daft` | `0d2ec52d8ef682d574d49643c3c533fad0e98753b735a169bff10cf8746efd8f` | `d61b5baf5fcf3c0f8b45ca4bbf7d5f3d33f47ead692c894e2715bf51d61c9c2d` | `1805a3fbdb3ebc7fd9822f9732d550dd122b17069f3046bc1df4f69d332ad5da` |

The bundles as committed:

| file | sha256 |
| --- | --- |
| [`block-2/receipt.json`](block-2/receipt.json) | `1c188e9f5de245cfce8a503ff3d73dfa9f113a36eea5bd55ae6b38966b02cd46` |
| [`block-2/grading.json`](block-2/grading.json) | `605ece264ceadc284afb229f3dfbade357a239b475cc908214883e34df174ce9` |

## [`block-3/`](block-3/receipt.json)

Block 3 (seed 2026121703), measurement plan, `--repeat`.

| attempt | tool | mode | purpose | provider | evidence | subject exit | worker exit | rows | wall s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ps3.57d25bb903a3.s3 | ps3 | list | measurement | SUCCEEDED | BOUND | 0 | 0 | 13540310 | 657.523509 |
| datachain.49c913ada219.s3 | datachain | list-storage-tsv | measurement | SUCCEEDED | BOUND | 0 | 0 | 13540306 | 59.630262 |
| s7cmd.7c090b86e151.s3 | s7cmd | recursive-tsv-nosort | measurement | SUCCEEDED | BOUND | 0 | 0 | 13540310 | 346.858691 |
| daft.2517619b61a1.s3 | daft | glob-jsonl | measurement | SUCCEEDED | BOUND | 0 | 0 | 13540306 | 613.20146 |
| s3p.99961d31e0a9.s3 | s3p | ls-raw | measurement | SUCCEEDED | BOUND | 0 | 0 | 13540310 | 308.23875 |
| swath.af9f61eb2eda.s3 | swath | list-tsv | measurement | SUCCEEDED | BOUND | 0 | 0 | 13540310 | 78.153866 |

| group | `receipt.json` entry as generated (sha256) | as committed | `grading.json` entry |
| --- | --- | --- | --- |
| `b3-ps3` | `edbfea4b4c5237bd7ba4b903004f8f4fcdda34356928a455d4e2fd55d32daaef` | `a09a83be6d79d16e6741c0a15745128e059bf6c7480adf49bd46b1a60560b16f` | `081ae05175e06627fe8e9ed5077a0a53698ef232c4d7c0c16344fd09b5ab3a08` |
| `b3-datachain` | `f4503fb4783a012f9cc96c277152138ffcc5a40e866cd22137ff75b4fd31c997` | `608062226baccc5780106cdc50da313fbf58b1f3cdab05c6e4749faee7fd2d97` | `feac539a71730ba8d8279dbb6e8681a755120cb37375888d276f40629155ff11` |
| `b3-s7cmd` | `7ade33d22ff2cd062fabe496495c62bdd72b8c58777c1f76d3f02217038f0d60` | `09b792ba171072784c1492f3c0c1117d37935ee70abea90b04c49b3b0d1dc5fb` | `4b038844abbeea7609c78c6c8a3551046d36f264b8eb0857f317615d3209eb32` |
| `b3-daft` | `b9e5d397435d840f3922cae3e65afef6c1a798380ada6340e277aeb248193835` | `7a7deb6e7802570163ad500b4a3be298f3c993494a770a13a1f59a3504ee5a58` | `1bf7faed815821d03fc97dfcb897ea85e9b4ae968c8c6e7542b33195adf7ba0b` |
| `b3-s3p` | `ff77599547547b5f64fa33149f54825102b2948fa4f00f0c5cc9a57d4e5e3df3` | `0711969ed9ed2d1d473915ca1e170acff8d2b893d0bd523bde42b42741b8028e` | `89d3cb98a3f06954429461c7e3a6f017345a793808b23198e1c8749482cbb7c7` |
| `b3-swath` | `fc8c8ee497758cea685dbb7c2c10b6f556c754c1815d023fd9c0fa10a779943b` | `416819ef318d831ac233c781df96f6193559d29045a7f8179464a3e0830cef37` | `9a0d902ebf372e75ab1c33b04669252bcbc2f50b78dbe7a1b542d1ea8110d296` |

The bundles as committed:

| file | sha256 |
| --- | --- |
| [`block-3/receipt.json`](block-3/receipt.json) | `369304dabe6a34dfe9e2a1355cf320b0fbb903615e1f074420f3aee69ef9a3ff` |
| [`block-3/grading.json`](block-3/grading.json) | `dcdda7c1d9eea63ee18d4b79a0be503dfbe91adb301c82b2833859ddef702467` |

## [`default-width/`](default-width/receipt.json)

The default-width addendum: `default-width-candidate/` after each block (`--repeat` from the second), `default-width-control/` after the third.

| attempt | tool | mode | purpose | provider | evidence | subject exit | worker exit | rows | wall s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| swath.824f0d8c3ba3.s1 | swath | list-tsv | diagnostic | SUCCEEDED | BOUND | 0 | 0 | 13540310 | 26.988971 |
| swath.824f0d8c3ba3.s2 | swath | list-tsv | diagnostic | SUCCEEDED | BOUND | 0 | 0 | 13540310 | 26.521081 |
| swath.824f0d8c3ba3.s3 | swath | list-tsv | diagnostic | SUCCEEDED | BOUND | 0 | 0 | 13540310 | 26.785582 |
| swath.6f1734f3b26d.s1 | swath | list-tsv | diagnostic | SUCCEEDED | BOUND | 0 | 0 | 13540310 | 26.977763 |

| group | `receipt.json` entry as generated (sha256) | as committed | `grading.json` entry |
| --- | --- | --- | --- |
| `dw1-swath` | `8cfab2d611fa477a9260c67dd173e3e71e165904dae81f815ca4207dacb10fdd` | `b491a6385628d15fa2c71d804d7ca9ace8d03db32058c2a38e93dff3d794b4f5` | `51a806eb0bc1da31a92185a16e3f6a773496b8aeeeb4bb35cca5352ff3afc6ba` |
| `dw2-swath` | `779b195f24068b4f35bc54c28feb2bfaa1837a8590af66b5bc5fb40b9420b29a` | `53f8fedee96d473f0ab341ad7417012e3d74bf3f03aadf05f5e016511aa11050` | `9d49fb5e46fdd5efed0fc07ee6446cec2c3dcf44bb411b573cef3a6d06055a68` |
| `dw3-swath` | `3f8a2a83c486369c5fad129df501477f5375e3d42dc5fee4c092981aed746d58` | `8a3a99210817c7989ca7ec8b9c0fae79160972b7a41c8fb5b396989d99975e64` | `2dcb813c586761180d9147875ccc258fd47046b567c7be828f7d5798a5ae9fd5` |
| `dwc-swath` | `ae5244c81fd9e37d270176d2a3ac69de077b57d892ef85afd0e33537bc376d96` | `0f338ce97a29079c28e076ce00e3ad713fd94f91077a36a352f1676c3c221fdf` | `2d382ab0c4858514847640532d09f057ed526080977b38a0d9b597a052734cf7` |

The bundles as committed:

| file | sha256 |
| --- | --- |
| [`default-width/receipt.json`](default-width/receipt.json) | `e6f845700c07a52b792b6b8710d5b74f96b02ba7587d288e9d9edc402ad60f19` |
| [`default-width/grading.json`](default-width/grading.json) | `1ee8fba715b6887f4e2784d54b1025e39198a529ba4f48cd9abf23a6274c4dc3` |

## Subject CPU seconds

[`cpu-seconds.json`](cpu-seconds.json) holds each of the 22 attempts' `execution.user_cpu_seconds` and
`execution.system_cpu_seconds`, copied unchanged from its `result.json`, with that file's `result_sha256`, which
the attempt's grading entry also records. The result records themselves are not committed.

| file | sha256 |
| --- | --- |
| [`cpu-seconds.json`](cpu-seconds.json) | `daba9676903792ee668fa14801f390ba61884e880533855cbc8764f0fa06b9df` |

What the stage decided from these is in [`RECORD.md`](RECORD.md).
