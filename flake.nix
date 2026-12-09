{
  description = "Development Nix flake for OpenAI Codex CLI";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/e21fec321d73511849707a7585e4ea155ee4bf40";
    rust-overlay = {
      url = "github:oxalica/rust-overlay/67f1944c7c99d8dbb57fa3d83043bc0a92cbcc56";
      inputs.nixpkgs.follows = "nixpkgs";
    };
  };

  outputs = { self, nixpkgs, rust-overlay, ... }:
    let
      systems = [
        "x86_64-linux"
        "aarch64-linux"
        "x86_64-darwin"
        "aarch64-darwin"
      ];
      forAllSystems = f: nixpkgs.lib.genAttrs systems f;

      # Read the version from the workspace Cargo.toml (the single source of
      # truth used by the release workflow).
      cargoToml = builtins.fromTOML (builtins.readFile ./codex-rs/Cargo.toml);
      cargoVersion = cargoToml.workspace.package.version;

      # When building from a release commit the Cargo.toml already carries the
      # real version (e.g. "0.101.0").  On the main branch it is the placeholder
      # "0.0.0", so we fall back to a dev version derived from the flake source.
      version =
        if cargoVersion != "0.0.0"
        then cargoVersion
        else "0.0.0-dev+${self.shortRev or "dirty"}";
    in
    {
      packages = forAllSystems (system:
        let
          pkgs = import nixpkgs {
            inherit system;
            overlays = [ rust-overlay.overlays.default ];
          };
          codex-rs = pkgs.callPackage ./codex-rs {
            inherit version;
            rustPlatform = pkgs.makeRustPlatform {
              cargo = pkgs.rust-bin.stable.latest.minimal;
              rustc = pkgs.rust-bin.stable.latest.minimal;
            };
          };
        in
        {
          codex-rs = codex-rs;
          default = codex-rs;
        }
      );

      devShells = forAllSystems (system:
        let
          pkgs = import nixpkgs {
            inherit system;
            overlays = [ rust-overlay.overlays.default ];
          };
          rust = (pkgs.rust-bin.fromRustupToolchainFile ./codex-rs/rust-toolchain.toml).override {
            extensions = [ "clippy" "rustfmt" "rust-src" "rust-analyzer" ];
          };
          forkFhs = pkgs.buildFHSEnv {
            name = "codex-fork-fhs";
            # The native recipe and Rust test fixtures use standard Unix paths.
            targetPkgs = p: with p; [
              bash binutils coreutils diffutils file findutils gawk git gnugrep
              gnused gnutar gzip procps stdenv.cc.cc.lib util-linux which zlib
            ];
            runScript = "${pkgs.coreutils}/bin/env";
          };
        in
        {
          default = pkgs.mkShell {
            buildInputs = [
              rust
              pkgs.actionlint
              pkgs.bazelisk
              pkgs.cargo-mutants
              pkgs.cargo-nextest
              pkgs.dotslash
              pkgs.just
              pkgs.lefthook
              pkgs.python312
              pkgs.shellcheck
              pkgs.uv
              pkgs.pkg-config
              pkgs.openssl
              pkgs.cmake
              pkgs.llvmPackages.clang
              pkgs.llvmPackages.libclang.lib
            ] ++ pkgs.lib.optionals pkgs.stdenv.hostPlatform.isLinux [
              pkgs.alsa-lib
              pkgs.bubblewrap
              pkgs.libcap
              forkFhs
            ] ++ pkgs.lib.optionals (pkgs.stdenv.hostPlatform.isLinux || pkgs.stdenv.hostPlatform.isDarwin) [
              pkgs.gst_all_1.gstreamer
              pkgs.gst_all_1.gst-plugins-base
            ];
            LIBCLANG_PATH = "${pkgs.llvmPackages.libclang.lib}/lib";
            # Use clang for BoringSSL compilation (avoids GCC 15 warnings-as-errors)
            shellHook = ''
              export CC=clang
              export CXX=clang++
              # CI puts the Voice SDK first and uses Nix for other native libraries.
              if [ -n "$PKG_CONFIG_PATH_x86_64_unknown_linux_gnu" ]; then
                unset PKG_CONFIG_x86_64_unknown_linux_gnu
                export PKG_CONFIG_PATH_x86_64_unknown_linux_gnu="$PKG_CONFIG_PATH_x86_64_unknown_linux_gnu''${PKG_CONFIG_PATH:+:$PKG_CONFIG_PATH}"
              fi
            '';
          };
        }
      );
    };
}
