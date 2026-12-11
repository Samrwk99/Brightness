# Build shell for NixOS: run.sh, build.sh and install.sh enter it by
# themselves. It has the compiler and libraries to build Python 3.15.3, and
# the X11 libraries Qt's ready-made packages load (they aren't found on
# NixOS without LD_LIBRARY_PATH).
{ pkgs ? import <nixpkgs> { } }:
let
  deps = import ./common.nix { inherit pkgs; };
in
pkgs.mkShell {
  packages = deps.build ++ deps.libs;
  LD_LIBRARY_PATH = pkgs.lib.makeLibraryPath deps.libs;
  # The built program's loader: PyInstaller's ships with the usual /lib64 one,
  # which NixOS doesn't have; build.sh points it here so it can run.
  BC_INTERPRETER = pkgs.stdenv.cc.bintools.dynamicLinker;
}
