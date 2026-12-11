# Nix package around the built app (install.sh: nix-env -f ... -i). Nix
# patches the program for the store's libraries (autoPatchelfHook) and wraps
# it so it finds xrandr, the keyboard data and the X11/GL libraries.
{ pkgs ? import <nixpkgs> { }, stage, version }:
let
  lib = pkgs.lib;
  deps = import ./common.nix { inherit pkgs; };
  xrandr = deps.get "xrandr|xorg.xrandr";
  xkb = deps.get "xkeyboard-config|xkeyboard_config|xorg.xkeyboardconfig";
  libxcb = deps.get "libxcb|xorg.libxcb";
  name = "brightness-controller-x11";
in
pkgs.stdenv.mkDerivation {
  pname = name;
  inherit version;
  src = builtins.path { path = stage; name = "${name}-stage"; };
  nativeBuildInputs = [ pkgs.autoPatchelfHook pkgs.makeWrapper ];
  buildInputs = deps.runtime ++ [ pkgs.stdenv.cc.cc.lib ];
  dontConfigure = true;
  dontBuild = true;
  dontStrip = true;
  installPhase = ''
    runHook preInstall
    mkdir -p $out
    cp -a usr/. $out/
    rm $out/bin/brightness-controller
    makeWrapper $out/lib/${name}/brightness-controller $out/bin/brightness-controller \
      --prefix PATH : ${lib.makeBinPath [ xrandr ]} \
      --prefix LD_LIBRARY_PATH : ${lib.makeLibraryPath [ libxcb pkgs.libglvnd ]} \
      --set-default QT_XKB_CONFIG_ROOT ${xkb}/share/X11/xkb
    runHook postInstall
  '';
  meta = {
    description = "Brightness and colour control for X11 monitors";
    homepage = "https://github.com/Samrwk99";
    license = lib.licenses.gpl3Plus;
    platforms = lib.platforms.linux;
    mainProgram = "brightness-controller";
  };
}
