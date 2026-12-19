Check one saved UNECE presentation line for its recommendation, value, code, and optional descriptor.

[![Checks](https://github.com/bde-labs/unece-rr-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/unece-rr-check/actions/workflows/checks.yml)

Python 3.9+ · Zero dependencies · MIT

## Quickstart

```sh
uvx --from git+https://github.com/bde-labs/unece-rr-check unece-rr-check samples/clean.txt
pipx install git+https://github.com/bde-labs/unece-rr-check
python3 -B -m unece_rr_check samples/clean.txt
```

The sample prints:

```text
unece 99 0.5 ZX9 "north bin"
```

## What it checks

The checker validates the presentation shape, mnemonic, tokens, quantity grammar, and optional descriptor escapes. It prints a canonical line or an error verdict.

## Scope and non-goals

Input is one saved RDATA presentation line. The checker does not query DNS, download or validate code lists, process ISO records, or encode wire data.

## Contributing

Issues, fixtures, and pull requests are welcome. Run `bash check` before submitting changes.
