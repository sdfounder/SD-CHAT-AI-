import 'package:flutter/material.dart';

/// Tokens d'espacement normalisés (grille 4 px) pour SD CHAT AI.
abstract final class SDSpacing {
  static const double xs = 4.0;
  static const double sm = 8.0;
  static const double md = 12.0;
  static const double lg = 16.0;
  static const double xl = 24.0;
  static const double xxl = 32.0;
  static const double xxxl = 48.0;
}

/// Rayons de bordure normalisés pour SD CHAT AI.
abstract final class SDRadius {
  static const double xs = 6.0;
  static const double sm = 8.0;
  static const double md = 12.0;
  static const double lg = 16.0;
  static const double xl = 22.0;
  static const double pill = 999.0;
}

/// Points de rupture responsive et dimensions structurelles.
abstract final class SDBreakpoints {
  static const double tablet = 720.0;
  static const double desktop = 1024.0;
  static const double contentMaxWidth = 780.0;
  static const double sidebarWidth = 288.0;
}

/// Durées et courbes d'animation légères et performantes.
abstract final class SDMotion {
  static const Duration fast = Duration(milliseconds: 140);
  static const Duration normal = Duration(milliseconds: 220);
  static const Duration slow = Duration(milliseconds: 320);
  static const Curve curve = Curves.easeOutCubic;
}
