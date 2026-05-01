{pkgs}: {
  deps = [
    pkgs.ffmpeg
    pkgs.pkg-config
    pkgs.gobject-introspection
    pkgs.cairo
    pkgs.pango
    pkgs.freetype
    pkgs.fribidi
    pkgs.harfbuzz
    pkgs.libraqm
  ];
}
