import 'package:flutter/material.dart';
import 'sd_chat_colors.dart';

/// Extension ThemeExtension portant les tokens sémantiques Clair / Sombre de SD CHAT AI.
@immutable
class SDChatPaletteExtension extends ThemeExtension<SDChatPaletteExtension> {
  final Color background;
  final Color canvas;
  final Color surface;
  final Color surfaceSecondary;
  final Color surfaceHighlight;
  final Color border;
  final Color borderMedium;
  final Color accent;
  final Color accentDim;
  final Color onAccent;
  final Color textPrimary;
  final Color textSecondary;
  final Color textMuted;
  final Color userBubble;
  final Color userBubbleBorder;
  final Color codeBackground;
  final Color codeBorder;
  final Color success;
  final Color warning;
  final Color error;

  const SDChatPaletteExtension({
    required this.background,
    required this.canvas,
    required this.surface,
    required this.surfaceSecondary,
    required this.surfaceHighlight,
    required this.border,
    required this.borderMedium,
    required this.accent,
    required this.accentDim,
    required this.onAccent,
    required this.textPrimary,
    required this.textSecondary,
    required this.textMuted,
    required this.userBubble,
    required this.userBubbleBorder,
    required this.codeBackground,
    required this.codeBorder,
    required this.success,
    required this.warning,
    required this.error,
  });

  /// Palette sombre officielle : Obsidian & Amber-Platinum.
  factory SDChatPaletteExtension.dark({Color? accentColor}) {
    final accent = accentColor ?? SDChatColors.primary;
    return SDChatPaletteExtension(
      background: SDChatColors.background,
      canvas: SDChatColors.canvas,
      surface: SDChatColors.surface,
      surfaceSecondary: SDChatColors.surfaceElevated,
      surfaceHighlight: SDChatColors.surfaceHighlight,
      border: SDChatColors.borderSubtle,
      borderMedium: SDChatColors.borderMedium,
      accent: accent,
      accentDim: accent.withValues(alpha: 0.18),
      onAccent: SDChatColors.background,
      textPrimary: SDChatColors.textPrimary,
      textSecondary: SDChatColors.textSecondary,
      textMuted: SDChatColors.textMuted,
      userBubble: SDChatColors.userBubble,
      userBubbleBorder: SDChatColors.userBubbleBorder,
      codeBackground: SDChatColors.codeBackground,
      codeBorder: SDChatColors.codeBorder,
      success: SDChatColors.success,
      warning: SDChatColors.warning,
      error: SDChatColors.error,
    );
  }

  /// Palette claire officielle : Alabaster & Warm Amber (contraste accessible WCAG AA).
  factory SDChatPaletteExtension.light({Color? accentColor}) {
    final accent = accentColor ?? const Color(0xFFB45309);
    return SDChatPaletteExtension(
      background: const Color(0xFFF8FAFC),
      canvas: const Color(0xFFF1F5F9),
      surface: const Color(0xFFFFFFFF),
      surfaceSecondary: const Color(0xFFF1F5F9),
      surfaceHighlight: const Color(0xFFE2E8F0),
      border: const Color(0xFFE2E8F0),
      borderMedium: const Color(0xFFCBD5E1),
      accent: accent,
      accentDim: accent.withValues(alpha: 0.12),
      onAccent: Colors.white,
      textPrimary: const Color(0xFF0F172A),
      textSecondary: const Color(0xFF475569),
      textMuted: const Color(0xFF64748B),
      userBubble: const Color(0xFFF1F5F9),
      userBubbleBorder: const Color(0xFFCBD5E1),
      codeBackground: const Color(0xFFF1F5F9),
      codeBorder: const Color(0xFFCBD5E1),
      success: const Color(0xFF059669),
      warning: const Color(0xFFD97706),
      error: const Color(0xFFDC2626),
    );
  }

  @override
  SDChatPaletteExtension copyWith({
    Color? background,
    Color? canvas,
    Color? surface,
    Color? surfaceSecondary,
    Color? surfaceHighlight,
    Color? border,
    Color? borderMedium,
    Color? accent,
    Color? accentDim,
    Color? onAccent,
    Color? textPrimary,
    Color? textSecondary,
    Color? textMuted,
    Color? userBubble,
    Color? userBubbleBorder,
    Color? codeBackground,
    Color? codeBorder,
    Color? success,
    Color? warning,
    Color? error,
  }) {
    return SDChatPaletteExtension(
      background: background ?? this.background,
      canvas: canvas ?? this.canvas,
      surface: surface ?? this.surface,
      surfaceSecondary: surfaceSecondary ?? this.surfaceSecondary,
      surfaceHighlight: surfaceHighlight ?? this.surfaceHighlight,
      border: border ?? this.border,
      borderMedium: borderMedium ?? this.borderMedium,
      accent: accent ?? this.accent,
      accentDim: accentDim ?? this.accentDim,
      onAccent: onAccent ?? this.onAccent,
      textPrimary: textPrimary ?? this.textPrimary,
      textSecondary: textSecondary ?? this.textSecondary,
      textMuted: textMuted ?? this.textMuted,
      userBubble: userBubble ?? this.userBubble,
      userBubbleBorder: userBubbleBorder ?? this.userBubbleBorder,
      codeBackground: codeBackground ?? this.codeBackground,
      codeBorder: codeBorder ?? this.codeBorder,
      success: success ?? this.success,
      warning: warning ?? this.warning,
      error: error ?? this.error,
    );
  }

  @override
  SDChatPaletteExtension lerp(ThemeExtension<SDChatPaletteExtension>? other, double t) {
    if (other is! SDChatPaletteExtension) return this;
    return SDChatPaletteExtension(
      background: Color.lerp(background, other.background, t)!,
      canvas: Color.lerp(canvas, other.canvas, t)!,
      surface: Color.lerp(surface, other.surface, t)!,
      surfaceSecondary: Color.lerp(surfaceSecondary, other.surfaceSecondary, t)!,
      surfaceHighlight: Color.lerp(surfaceHighlight, other.surfaceHighlight, t)!,
      border: Color.lerp(border, other.border, t)!,
      borderMedium: Color.lerp(borderMedium, other.borderMedium, t)!,
      accent: Color.lerp(accent, other.accent, t)!,
      accentDim: Color.lerp(accentDim, other.accentDim, t)!,
      onAccent: Color.lerp(onAccent, other.onAccent, t)!,
      textPrimary: Color.lerp(textPrimary, other.textPrimary, t)!,
      textSecondary: Color.lerp(textSecondary, other.textSecondary, t)!,
      textMuted: Color.lerp(textMuted, other.textMuted, t)!,
      userBubble: Color.lerp(userBubble, other.userBubble, t)!,
      userBubbleBorder: Color.lerp(userBubbleBorder, other.userBubbleBorder, t)!,
      codeBackground: Color.lerp(codeBackground, other.codeBackground, t)!,
      codeBorder: Color.lerp(codeBorder, other.codeBorder, t)!,
      success: Color.lerp(success, other.success, t)!,
      warning: Color.lerp(warning, other.warning, t)!,
      error: Color.lerp(error, other.error, t)!,
    );
  }
}

/// Raccourcis d'accès au Design System depuis BuildContext.
extension SDChatThemeContext on BuildContext {
  SDChatPaletteExtension get sdColors {
    final ext = Theme.of(this).extension<SDChatPaletteExtension>();
    if (ext != null) return ext;
    return Theme.of(this).brightness == Brightness.dark
        ? SDChatPaletteExtension.dark()
        : SDChatPaletteExtension.light();
  }

  bool get isDarkMode => Theme.of(this).brightness == Brightness.dark;
  TextTheme get sdText => Theme.of(this).textTheme;
  bool get sdReduceMotion => MediaQuery.maybeDisableAnimationsOf(this) ?? false;
}
