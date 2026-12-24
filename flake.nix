{
  description = "Python + Pygame + VSCode + Tabby dev environment";

  inputs = {
    nixos-config.url = "github:BerndDonner/NixOS-Config";
    nixpkgs.follows = "nixos-config/nixpkgs";
  };

  outputs =
    {
      self,
      nixpkgs,
      nixos-config,
      ...
    }:
    let
      system = "x86_64-linux";
      pkgs = import nixpkgs {
        inherit system;
        config.allowUnfree = true; # vscode-fhs braucht unfree
        overlays = [
          nixos-config.overlays.unstable
        ];
      };

      pythonDev = nixos-config.lib.mkPythonDevShell;

    in
    {
      devShells.${system}.default = pythonDev {
        inherit pkgs;
        inputs = { inherit nixos-config nixpkgs; };
        checkInputs = [ "nixos-config" ];
        flakeLockPath = ./flake.lock;
        symbol = "🐍"; # Symbol bleibt gleich
        pythonVersion = pkgs.python3;
        pythonPackages = ps: [
          ps.pyserial
          ps.matplotlib
          ps.debugpy
        ];
        pythonTools = ps: [
          ps.black
          ps.isort
        ];
        extraPackages = [ pkgs.vscode ];

        message = "🐍 Native VSCode + oszi-remote development shell ready";
      };

      apps.${system}.smoke-test = nixos-config.lib.mkSmokeTest {
        inherit pkgs;

        command = [
          "bash"
          "-ec"
          ''
            export PYTHONPATH="$PWD/src"
            export MPLBACKEND=Agg

            python oszi_remote_entry.py --help

            python - <<'PY'
            from io import BytesIO
            from scope_noise_hist.viewer import Viewer

            viewer = Viewer([-1.0, 0.0, 1.0], bins=4)
            assert viewer.mu == 0.0
            assert viewer.sigma == 1.0

            buffer = BytesIO()
            viewer.fig.savefig(buffer, format="png")
            assert buffer.getvalue().startswith(b"\x89PNG")
            print("Waveform and histogram rendering OK")
            PY

            python -c "import debugpy"
            black --version
            isort --version
            code --version
          ''
        ];
      };

    };
}
