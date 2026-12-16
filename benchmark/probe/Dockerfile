# syntax=docker/dockerfile:1
# The replay probe's image: the pinned toolbox, by digest and unchanged, plus
# the probe binary. It is a separate image so that the toolbox recipe, and
# with it every tool and platform slice and every case identity, does not
# move. Build it with `python -m benchmark.replay_probe_job build-image`,
# which passes a digest-pinned TOOLBOX_IMAGE and labels the result.
ARG TOOLBOX_IMAGE

# golang:1.27.4-bookworm, the toolchain go.mod names.
FROM golang@sha256:ce59b41415e2524ae99926fe1f37ce48ba8c194dcbd2a56a65436cdcefa2bd34 AS build
WORKDIR /src
COPY go.mod main.go plan.go ./
RUN CGO_ENABLED=0 GOTOOLCHAIN=local go build -trimpath -ldflags=-buildid= -o /out/replay-probe .

FROM ${TOOLBOX_IMAGE}
COPY --from=build /out/replay-probe /usr/local/bin/replay-probe
# The worker is the toolbox's own, at the toolbox's revision: refuse a toolbox
# that predates it.
RUN ["/usr/bin/python3", "-c", "import benchmark.replay_probe_job"]
ENTRYPOINT ["/usr/bin/python3", "-m", "benchmark.replay_probe_job"]
CMD []
