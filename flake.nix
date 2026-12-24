{
  description = "oszi-remote: GW Instek oscilloscope development and regression tests";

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
        config.allowUnfree = true; # Native VS Code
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

            python -m unittest discover -s tests -v

            python -c "import debugpy"
            black --version
            isort --version
            code --version
          ''
        ];
      };

    };
}
