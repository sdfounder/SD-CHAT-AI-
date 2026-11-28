import 'package:flutter/material.dart';
import '../../../core/i18n/settings_strings.dart';
import '../../../core/services/settings_service.dart';
import '../../../core/theme/sd_chat_palette_extension.dart';
import '../../../core/theme/sd_chat_tokens.dart';
import '../../../shared/widgets/sd_button.dart';
import '../../../shared/widgets/sd_card.dart';
import '../../../shared/widgets/sd_sheet_header.dart';

class FontSizeSliderSheet extends StatefulWidget {
  const FontSizeSliderSheet({super.key});

  @override
  State<FontSizeSliderSheet> createState() => _FontSizeSliderSheetState();
}

class _FontSizeSliderSheetState extends State<FontSizeSliderSheet> {
  late double _currentScale;

  @override
  void initState() {
    super.initState();
    _currentScale = SettingsService.instance.fontScale;
  }

  String _getScaleLabel(double scale, String lang) {
    if (scale <= 0.90) return SettingsStrings.t('font_small', lang);
    if (scale <= 1.05) return SettingsStrings.t('font_normal', lang);
    if (scale <= 1.20) return SettingsStrings.t('font_large', lang);
    return SettingsStrings.t('font_huge', lang);
  }

  @override
  Widget build(BuildContext context) {
    final colors = context.sdColors;
    final settings = SettingsService.instance;
    final currentLang = settings.languageCode;
    final scaleLabel = _getScaleLabel(_currentScale, currentLang);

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
                title: SettingsStrings.t('font_size_title', currentLang),
                subtitle: SettingsStrings.t('font_size_subtitle', currentLang),
                icon: Icons.format_size_rounded,
              ),
              const SizedBox(height: SDSpacing.sm),
              Align(
                alignment: Alignment.centerRight,
                child: Container(
                  padding: const EdgeInsets.symmetric(
                    horizontal: SDSpacing.sm + 2,
                    vertical: SDSpacing.xs,
                  ),
                  decoration: BoxDecoration(
                    color: colors.accentDim,
                    borderRadius: BorderRadius.circular(SDRadius.sm),
                  ),
                  child: Text(
                    scaleLabel,
                    style: TextStyle(
                      color: colors.accent,
                      fontSize: 12,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                ),
              ),
              const SizedBox(height: SDSpacing.lg),

              // Aperçu dynamique du texte
              SDCard(
                variant: SDCardVariant.elevated,
                padding: const EdgeInsets.all(SDSpacing.lg),
                borderRadius: SDRadius.md,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        Container(
                          width: 8,
                          height: 8,
                          decoration: BoxDecoration(
                            color: colors.accent,
                            shape: BoxShape.circle,
                          ),
                        ),
                        const SizedBox(width: SDSpacing.sm),
                        Text(
                          'Aperçu SD CHAT AI',
                          style: TextStyle(
                            fontSize: 11 * _currentScale,
                            fontWeight: FontWeight.w600,
                            color: colors.textMuted,
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: SDSpacing.sm + 2),
                    Text(
                      SettingsStrings.t('font_size_sample', currentLang),
                      style: TextStyle(
                        fontSize: 14 * _currentScale,
                        color: colors.textPrimary,
                        height: 1.5,
                      ),
                    ),
                  ],
                ),
              ),
              const SizedBox(height: SDSpacing.lg),

              // Slider accessible
              Row(
                children: [
                  Text('A', style: TextStyle(fontSize: 12, color: colors.textMuted)),
                  Expanded(
                    child: Semantics(
                      slider: true,
                      label: 'Taille du texte : $scaleLabel',
                      child: Slider(
                        value: _currentScale,
                        min: 0.85,
                        max: 1.30,
                        divisions: 3,
                        activeColor: colors.accent,
                        inactiveColor: colors.borderMedium,
                        onChanged: (val) {
                          setState(() {
                            _currentScale = val;
                          });
                          settings.setFontScale(val);
                        },
                      ),
                    ),
                  ),
                  Text(
                    'A',
                    style: TextStyle(
                      fontSize: 20,
                      color: colors.textPrimary,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ],
              ),
              const SizedBox(height: SDSpacing.md),
              SDButton(
                label: SettingsStrings.t('close', currentLang),
                fullWidth: true,
                onPressed: () => Navigator.pop(context),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
