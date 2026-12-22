# keel-lint

Official standalone linter for Keel projects. It is available as `keel lint` in the Keel toolchain and as the `keel-lint` binary.

## Usage

```text
keel-lint [--strict-sigs] [--fix] [--json] [--locked | --offline | --frozen] [-p PATH]
keel-lint --version
```

`--strict-sigs` reports top-level and method functions without explicit return types. `--fix` inserts safe inferred signatures and rechecks the project before keeping changes. Exit status is `0` for clean, `1` when findings remain, and `2` for errors.

Use it through Keel with `keel lint --strict-sigs`, or install the standalone package:

```text
keel install --git https://github.com/keellang/keel-lint --tag v1.0.0
```

Packages are also published for Homebrew, Scoop, and AUR as `keel-lint`.

## Development

```text
keel test
keel build --release -o target/release/keel-lint.exe
python scripts/test_lint.py --lint target/release/keel-lint.exe
```

Local development uses the sibling `keel-lang/compiler` dependency declared in `keel.toml`.

## License

MIT + NO CLAUDE License (MITNC-1.0, `LicenseRef-MITNC-1.0`) — see [LICENSE](LICENSE).
