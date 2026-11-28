import 'package:flutter/material.dart';
import '../../../core/theme/sd_chat_palette_extension.dart';
import '../../../core/theme/sd_chat_tokens.dart';
import '../../../shared/widgets/sd_chat_logo_widget.dart';

class TypingIndicator extends StatefulWidget {
  const TypingIndicator({super.key});

  @override
  State<TypingIndicator> createState() => _TypingIndicatorState();
}

class _TypingIndicatorState extends State<TypingIndicator>
    with SingleTickerProviderStateMixin {
  late AnimationController _controller;

  @override
  void initState() {
    super.initState();
    _controller = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 1200),
    )..repeat();
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final colors = context.sdColors;
    final reduceMotion = context.sdReduceMotion;

    return Semantics(
      label: 'SD CHAT AI est en train de réfléchir',
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: SDSpacing.sm, horizontal: SDSpacing.lg),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Container(
              padding: const EdgeInsets.all(5),
              decoration: BoxDecoration(
                color: colors.surfaceHighlight,
                shape: BoxShape.circle,
                border: Border.all(color: colors.borderMedium, width: 0.8),
              ),
              child: const SDChatLogo(
                size: 15,
                withGlow: false,
              ),
            ),
            const SizedBox(width: SDSpacing.md),
            AnimatedBuilder(
              animation: _controller,
              builder: (context, child) {
                return Row(
                  children: List.generate(3, (index) {
                    final opacity = reduceMotion
                        ? 0.75
                        : 0.3 + 0.7 * (1.0 - (((_controller.value + index * 0.2) % 1.0) - 0.5).abs() * 2);

                    return Container(
                      margin: const EdgeInsets.symmetric(horizontal: 2.5),
                      width: 7,
                      height: 7,
                      decoration: BoxDecoration(
                        color: colors.accent.withValues(alpha: opacity.clamp(0.2, 1.0)),
                        shape: BoxShape.circle,
                      ),
                    );
                  }),
                );
              },
            ),
            const SizedBox(width: SDSpacing.sm),
            Text(
              'Réflexion...',
              style: TextStyle(
                fontSize: 12,
                color: colors.textMuted,
                fontStyle: FontStyle.italic,
              ),
            ),
          ],
        ),
      ),
    );
  }
}
