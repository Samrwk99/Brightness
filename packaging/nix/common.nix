# Shared by shell.nix and package.nix: look up the package names listed in
# deps.json (generated from deps.py by scripts/gen_nix_deps.py).
# A name "a|b|c" means the first of these that exists in this nixpkgs
# (nixpkgs has renamed its X11 packages over time).
{ pkgs }:
let
  lib = pkgs.lib;
  get = spec:
    let
      alts = lib.splitString "|" spec;
      found = builtins.filter (p: lib.hasAttrByPath (lib.splitString "." p) pkgs) alts;
    in
      if found == [ ] then throw "brightness-controller: nixpkgs has none of ${spec}"
      else lib.getAttrFromPath (lib.splitString "." (builtins.head found)) pkgs;
  names = builtins.fromJSON (builtins.readFile ./deps.json);
in {
  inherit get;
  build = map get names.build;
  libs = map get names.libs ++ [ pkgs.stdenv.cc.cc.lib ];
  runtime = map get names.runtime;
}
