import 'package:flutter/material.dart';
import '../../../core/theme/sd_chat_palette_extension.dart';
import '../../../core/theme/sd_chat_tokens.dart';

class OnboardingProgressIndicator extends StatelessWidget {
  final int count;
  final int currentIndex;

  const OnboardingProgressIndicator({
    super.key,
    required this.count,
    required this.currentIndex,
  });

  @override
  Widget build(BuildContext context) {
    final colors = context.sdColors;
    final reduceMotion = context.sdReduceMotion;

    return Semantics(
      label: 'Étape ${currentIndex + 1} sur $count',
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: List.generate(count, (index) {
          final bool isActive = index == currentIndex;
          return AnimatedContainer(
            duration: reduceMotion ? Duration.zero : SDMotion.normal,
            curve: SDMotion.curve,
            margin: const EdgeInsets.symmetric(horizontal: SDSpacing.xs),
            height: 6,
            width: isActive ? 28 : 7,
            decoration: BoxDecoration(
              color: isActive ? colors.accent : colors.borderMedium,
              borderRadius: BorderRadius.circular(SDRadius.xs),
              boxShadow: isActive
                  ? [
                      BoxShadow(
                        color: colors.accent.withValues(alpha: 0.4),
                        blurRadius: 8,
                        spreadRadius: 1,
                      ),
                    ]
                  : null,
            ),
          );
        }),
      ),
    );
  }
}
