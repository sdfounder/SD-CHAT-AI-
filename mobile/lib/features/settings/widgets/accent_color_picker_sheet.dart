import 'package:flutter/material.dart';
import '../../../core/i18n/settings_strings.dart';
import '../../../core/services/settings_service.dart';
import '../../../core/theme/sd_chat_palette_extension.dart';
import '../../../core/theme/sd_chat_tokens.dart';
import '../../../shared/widgets/sd_sheet_header.dart';

class AccentColorPickerSheet extends StatelessWidget {
  const AccentColorPickerSheet({super.key});

  @override
  Widget build(BuildContext context) {
    final colors = context.sdColors;
    final reduceMotion = context.sdReduceMotion;
    final settings = SettingsService.instance;
    final currentLang = settings.languageCode;
    final currentKey = settings.accentColorKey;

    return Container(
      padding: const EdgeInsets.fromLTRB(
        SDSpacing.xl,
        SDSpacing.md,
        SDSpacing.xl,
        SDSpacing.xl,
      ),
      decoration: BoxDecoration(
        color: colors.surface,
        borderRadius: const BorderRadius.vertical(top: Radius.circular(SDRadius.xl)),
      ),
      child: SafeArea(
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              SDSheetHeader(
                title: SettingsStrings.t('customization_title', currentLang),
                subtitle: SettingsStrings.t('customization_subtitle', currentLang),
                icon: Icons.color_lens_rounded,
              ),
              const SizedBox(height: SDSpacing.xl),
              GridView.builder(
                shrinkWrap: true,
                physics: const NeverScrollableScrollPhysics(),
                itemCount: SettingsService.accentColors.length,
                gridDelegate: const SliverGridDelegateWithFixedCrossAxisCount(
                  crossAxisCount: 3,
                  crossAxisSpacing: SDSpacing.md,
                  mainAxisSpacing: SDSpacing.md,
                  childAspectRatio: 1.05,
                ),
                itemBuilder: (context, index) {
                  final item = SettingsService.accentColors[index];
                  final String name = item['name'] as String;
                  final String key = item['key'] as String;
                  final Color color = item['color'] as Color;
                  final bool isSelected = key == currentKey;
                  final displayLabel = key == 'yellow' ? 'Aura Amber' : name;

                  return Semantics(
                    button: true,
                    selected: isSelected,
                    label: 'Couleur d\'accentuation $displayLabel',
                    child: InkWell(
                      onTap: () {
                        settings.setAccentColor(key);
                        Navigator.pop(context);
                      },
                      borderRadius: BorderRadius.circular(SDRadius.md),
                      child: AnimatedContainer(
                        duration: reduceMotion ? Duration.zero : SDMotion.fast,
                        curve: SDMotion.curve,
                        padding: const EdgeInsets.symmetric(
                          horizontal: SDSpacing.xs,
                          vertical: SDSpacing.sm,
                        ),
                        decoration: BoxDecoration(
                          color: isSelected
                              ? color.withValues(alpha: 0.16)
                              : colors.surfaceSecondary,
                          borderRadius: BorderRadius.circular(SDRadius.md),
                          border: Border.all(
                            color: isSelected ? color : colors.border,
                            width: isSelected ? 2 : 0.8,
                          ),
                        ),
                        child: Column(
                          mainAxisAlignment: MainAxisAlignment.center,
                          children: [
                            Container(
                              width: 32,
                              height: 32,
                              decoration: BoxDecoration(
                                color: color,
                                shape: BoxShape.circle,
                                boxShadow: [
                                  BoxShadow(
                                    color: color.withValues(alpha: 0.35),
                                    blurRadius: 8,
                                    offset: const Offset(0, 2),
                                  ),
                                ],
                              ),
                              child: isSelected
                                  ? const Icon(Icons.check, color: Colors.white, size: 18)
                                  : null,
                            ),
                            const SizedBox(height: SDSpacing.sm),
                            Text(
                              displayLabel,
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: TextStyle(
                                fontSize: 12,
                                fontWeight: isSelected ? FontWeight.w700 : FontWeight.w500,
                                color: isSelected ? colors.textPrimary : colors.textSecondary,
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
                  );
                },
              ),
            ],
          ),
        ),
      ),
    );
  }
}
