import 'dart:convert';
import 'package:flutter/material.dart';
import '../../core/theme/sd_chat_palette_extension.dart';

/// Avatar circulaire résilient supportant HTTP/HTTPS, Data URI Base64 et fallback propre.
class SDAvatar extends StatelessWidget {
  final String? avatarUrl;
  final double radius;
  final double? iconSize;
  final Color? backgroundColor;
  final Color? iconColor;

  const SDAvatar({
    super.key,
    required this.avatarUrl,
    this.radius = 28,
    this.iconSize,
    this.backgroundColor,
    this.iconColor,
  });

  @override
  Widget build(BuildContext context) {
    final colors = context.sdColors;
    final size = radius * 2;
    final bg = backgroundColor ?? colors.surfaceHighlight;
    final fg = iconColor ?? colors.accent;
    final fallback = Icon(
      Icons.person_rounded,
      size: iconSize ?? radius,
      color: fg,
    );

    Widget content = fallback;
    final trimmed = avatarUrl?.trim() ?? '';

    if (trimmed.isNotEmpty) {
      if (trimmed.startsWith('data:image/')) {
        final commaIdx = trimmed.indexOf(',');
        if (commaIdx != -1 && commaIdx + 1 < trimmed.length) {
          final header = trimmed.substring(0, commaIdx).toLowerCase();
          if (header.contains(';base64')) {
            try {
              final bytes = base64Decode(trimmed.substring(commaIdx + 1).trim());
              if (bytes.isNotEmpty) {
                content = Image.memory(
                  bytes,
                  width: size,
                  height: size,
                  fit: BoxFit.cover,
                  errorBuilder: (_, _, _) => fallback,
                );
              }
            } catch (_) {
              content = fallback;
            }
          }
        }
      } else {
        final uri = Uri.tryParse(trimmed);
        if (uri != null &&
            (uri.scheme == 'http' || uri.scheme == 'https') &&
            uri.host.isNotEmpty) {
          content = Image.network(
            trimmed,
            width: size,
            height: size,
            fit: BoxFit.cover,
            errorBuilder: (_, _, _) => fallback,
          );
        }
      }
    }

    return Container(
      width: size,
      height: size,
      decoration: BoxDecoration(
        color: bg,
        shape: BoxShape.circle,
      ),
      child: ClipOval(
        child: Center(child: content),
      ),
    );
  }
}
