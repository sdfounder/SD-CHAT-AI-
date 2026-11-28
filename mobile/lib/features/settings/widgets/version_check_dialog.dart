import 'package:flutter/material.dart';
import 'package:url_launcher/url_launcher.dart';
import '../../../core/i18n/settings_strings.dart';
import '../../../core/services/settings_service.dart';
import '../../../core/theme/sd_chat_palette_extension.dart';
import '../../../core/theme/sd_chat_tokens.dart';
import '../../../shared/widgets/sd_button.dart';
import '../../../shared/widgets/sd_chat_logo_widget.dart';
import '../services/support_service.dart';

class VersionCheckDialog extends StatefulWidget {
  const VersionCheckDialog({super.key});

  @override
  State<VersionCheckDialog> createState() => _VersionCheckDialogState();
}

class _VersionCheckDialogState extends State<VersionCheckDialog> {
  bool _isLoading = true;
  bool _isUpToDate = true;
  String _currentVersion = '1.0.0';
  String _latestVersion = '1.0.0';
  String _changelog = '';
  String _storeUrl =
      'https://play.google.com/store/apps/details?id=com.sd.chat.sd_chat_ai';

  @override
  void initState() {
    super.initState();
    _check();
  }

  Future<void> _check() async {
    final res = await SupportService.instance.checkVersion();
    if (mounted) {
      setState(() {
        _isLoading = false;
        if (res != null) {
          _currentVersion = res['current_version'] as String? ?? '1.0.0';
          _latestVersion = res['latest_version'] as String? ?? '1.0.0';
          _isUpToDate = res['is_up_to_date'] as bool? ?? true;
          _changelog = res['changelog'] as String? ?? '';
          _storeUrl = res['play_store_url'] as String? ?? _storeUrl;
        }
      });
    }
  }

  Future<void> _openPlayStore() async {
    final uri = Uri.parse(_storeUrl);
    try {
      if (await canLaunchUrl(uri)) {
        await launchUrl(uri, mode: LaunchMode.externalApplication);
      }
    } catch (e) {
      debugPrint('Cannot open Play Store: $e');
    }
  }

  @override
  Widget build(BuildContext context) {
    final colors = context.sdColors;
    final lang = SettingsService.instance.languageCode;
    final statusColor = _isUpToDate ? colors.success : colors.accent;

    return AlertDialog(
      backgroundColor: colors.surface,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(SDRadius.lg + 2),
        side: BorderSide(color: colors.borderMedium, width: 0.8),
      ),
      title: Row(
        children: [
          Container(
            padding: const EdgeInsets.all(6),
            decoration: BoxDecoration(
              color: colors.surfaceSecondary,
              borderRadius: BorderRadius.circular(SDRadius.sm + 2),
              border: Border.all(
                color: colors.accent.withValues(alpha: 0.3),
                width: 0.8,
              ),
            ),
            child: const SDChatLogo(size: 22),
          ),
          const SizedBox(width: SDSpacing.md),
          Expanded(
            child: Text(
              SettingsStrings.t('updates_title', lang),
              style: TextStyle(
                fontSize: 17,
                fontWeight: FontWeight.w700,
                color: colors.textPrimary,
              ),
            ),
          ),
        ],
      ),
      content: _isLoading
          ? SizedBox(
              height: 120,
              child: Center(
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    CircularProgressIndicator(strokeWidth: 2, color: colors.accent),
                    const SizedBox(height: SDSpacing.md + 2),
                    Text(
                      'Vérification auprès des serveurs...',
                      style: TextStyle(fontSize: 13, color: colors.textSecondary),
                    ),
                  ],
                ),
              ),
            )
          : SingleChildScrollView(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Semantics(
                    liveRegion: true,
                    child: Container(
                      padding: const EdgeInsets.all(SDSpacing.md),
                      decoration: BoxDecoration(
                        color: statusColor.withValues(alpha: 0.1),
                        borderRadius: BorderRadius.circular(SDRadius.md),
                        border: Border.all(color: statusColor, width: 0.8),
                      ),
                      child: Row(
                        children: [
                          Icon(
                            _isUpToDate
                                ? Icons.check_circle_rounded
                                : Icons.info_outline_rounded,
                            color: statusColor,
                            size: 20,
                          ),
                          const SizedBox(width: SDSpacing.sm + 2),
                          Expanded(
                            child: Text(
                              _isUpToDate
                                  ? SettingsStrings.t('up_to_date_desc', lang)
                                  : 'Une mise à jour plus récente ($_latestVersion) est disponible.',
                              style: TextStyle(
                                fontSize: 13,
                                fontWeight: FontWeight.w500,
                                color: statusColor,
                              ),
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),
                  const SizedBox(height: SDSpacing.md + 2),
                  Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      Text('Version installée :',
                          style: TextStyle(color: colors.textSecondary, fontSize: 13)),
                      Text(
                        'v$_currentVersion',
                        style: TextStyle(
                          color: colors.textPrimary,
                          fontWeight: FontWeight.w600,
                          fontSize: 13,
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 6),
                  Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      Text('Package officiel :',
                          style: TextStyle(color: colors.textSecondary, fontSize: 13)),
                      Flexible(
                        child: Text(
                          'com.sd.chat.sd_chat_ai',
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(color: colors.textMuted, fontSize: 12),
                        ),
                      ),
                    ],
                  ),
                  if (_changelog.isNotEmpty) ...[
                    const SizedBox(height: SDSpacing.md),
                    Text(
                      'Nouveautés : $_changelog',
                      style: TextStyle(fontSize: 12, color: colors.textSecondary),
                    ),
                  ],
                ],
              ),
            ),
      actions: [
        SDButton(
          label: SettingsStrings.t('close', lang),
          variant: SDButtonVariant.ghost,
          size: SDButtonSize.sm,
          onPressed: () => Navigator.pop(context),
        ),
        if (!_isLoading && !_isUpToDate)
          SDButton(
            label: SettingsStrings.t('open_store', lang),
            icon: Icons.shop_rounded,
            size: SDButtonSize.sm,
            onPressed: _openPlayStore,
          ),
      ],
    );
  }
}
